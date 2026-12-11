"""Факторное разложение недельной выручки и каскадная диаграмма."""

import math
from pathlib import Path

from matplotlib.figure import Figure


def decompose_revenue(previous: dict, current: dict) -> dict | None:
    """Разложить изменение выручки по цепным подстановкам."""
    if any(
        week["active_subscriptions"] == 0 or week["payment_count"] == 0
        for week in (previous, current)
    ):
        return None

    factors = []
    for week in (previous, current):
        active = week["active_subscriptions"]
        payments = week["payment_count"]
        factors.append({
            "subscriptions": active,
            "frequency": payments / active,
            "avg_payment": week["revenue"] / payments,
        })
    base, actual = factors

    values = base.copy()
    effects = {}
    for name in base:
        before = math.prod(values.values())
        values[name] = actual[name]
        effects[name] = math.prod(values.values()) - before

    change = current["revenue"] - previous["revenue"]
    if not math.isclose(sum(effects.values()), change, rel_tol=0, abs_tol=0.005):
        raise ValueError("Сумма вкладов не совпала с изменением выручки")

    return {
        "previous_revenue": previous["revenue"],
        "current_revenue": current["revenue"],
        "change": change,
        "effects": effects,
    }


def save_waterfall(result: dict, path: Path) -> Path:
    """Сохранить каскад изменений к предыдущей неделе в PNG."""
    effects = result["effects"]
    steps = [
        effects[name] / 1000
        for name in ("subscriptions", "frequency", "avg_payment")
    ]
    total = result["change"] / 1000

    previous = f"{result['previous_revenue']:,.2f}".replace(",", " ")
    current = f"{result['current_revenue']:,.2f}".replace(",", " ")
    labels = [
        f"Прошлая неделя\n{previous} ₽",
        "Активные\nподписки",
        "Платежи\nна подписку",
        "Средний\nплатёж",
        f"Текущая неделя\n{current} ₽",
    ]
    colors = ["#20866a" if step >= 0 else "#bd4752" for step in steps]
    annotations = ["", *[f"{step:+.1f}" for step in steps], f"{total:+.1f}"]

    fig = Figure(figsize=(10, 4.5), layout="constrained")
    ax = fig.subplots()
    bars = ax.bar(
        labels,
        [0, *steps, total],
        bottom=[0, 0, steps[0], steps[0] + steps[1], 0],
        color=["#64748b", *colors, "#64748b"],
    )
    ax.bar_label(bars, labels=annotations, padding=4)
    ax.axhline(0, color="#475569", linewidth=1)
    ax.set_title("Из чего сложилось изменение недельной выручки")
    ax.set_ylabel("Изменение к прошлой неделе, тыс. ₽")
    ax.set_axisbelow(True)
    ax.grid(axis="y", alpha=0.25)
    levels = [0, steps[0], steps[0] + steps[1], sum(steps), total]
    low = min(levels)
    high = max(levels)
    padding = max((high - low) * 0.18, 1)
    ax.set_ylim(low - padding, high + padding)

    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, format="png", dpi=150)
    return path
