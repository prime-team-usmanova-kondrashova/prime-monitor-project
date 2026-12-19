"""Поиск аномалий в бизнес-показателях.

Как устроено правило. Значение за день сравниваем с медианой того же дня
недели за WEEKS прошлых недель (вторник — со вторниками: у будней и выходных
разный уровень). Срабатывает, если отношение к медиане выходит за порог.

Почему отношение, а не «число стандартных отклонений»: разброс по четырём
точкам неустойчив и часто почти нулевой — на учебной базе с ним за порог 3
выходило 28 % обычных дней. Отношение к медиане ведёт себя стабильно, а
пороги подобраны по всей истории (scripts/calibrate_anomalies.py и
scripts/check_thresholds.py): в обычные дни ни одно правило не срабатывает.

Каждое правило — функция rule_<имя>(history, day) -> dict | None | SKIP:
    history — data.daily_history минимум за WEEKS недель до day включительно;
    None    — проверили, всё в норме;
    SKIP    — проверить нельзя (мало истории): состояние инцидента не меняется;
    dict    — тревога: rule, metric, value, baseline, change, message, hint.

Аномалии ищем только на достоверных данных: если проверки качества не прошли,
отчёт не вызывает detect, а сообщает о проблеме с данными.
"""

from datetime import date, timedelta

import pandas as pd

from prime.config import load_settings

# --- Пороги ----------------------------------------------------------------------

WEEKS = 4             # сколько прошлых недель сравниваем
MIN_HISTORY = 2       # меньше точек — правило пропускается, а не срабатывает

# Отмены подписок: обычно 0,84–1,23 от медианы (1–99 % дней за 2025–2026).
# Порог 2× почти вдвое выше самого «шумного» обычного дня; массовые отмены
# 22–23.08.2026 — в 55 раз больше нормы. Других срабатываний в истории нет.
# Настройки читаются при запуске процесса.
_thresholds = load_settings()
CANCELLATIONS_MAX_RATIO = _thresholds.cancellations_max_ratio


# Правило не смогло проверить день (мало истории). Отличаем от «всё в норме»:
# пропущенный день не закрывает инцидент.
SKIP = "skip"

# --- Общая часть -----------------------------------------------------------------

def baseline(history: pd.DataFrame, day: date, metric: str, weeks: int = WEEKS) -> float | None:
    """Медиана метрики в тот же день недели за weeks прошлых недель.

    None — истории меньше MIN_HISTORY точек: сравнивать не с чем.
    """
    past = [history.at[d, metric] for d in (day - timedelta(weeks=k) for k in range(1, weeks + 1))
            if d in history.index and pd.notna(history.at[d, metric])]
    if len(past) < MIN_HISTORY:
        return None
    return float(pd.Series(past).median())


def compare(history: pd.DataFrame, day: date, metric: str) -> tuple[float, float, float] | None:
    """Значение за день, обычное значение и их отношение. None — сравнивать нельзя."""
    if day not in history.index or pd.isna(history.at[day, metric]):
        return None
    base = baseline(history, day, metric)
    if not base:
        return None
    value = float(history.at[day, metric])
    return value, base, value / base


def _number(x: float) -> str:
    return f"{x:,.0f}".replace(",", " ")


# --- Правила ---------------------------------------------------------------------

def rule_cancellations_spike(history: pd.DataFrame, day: date) -> dict | None:
    """Отмен подписок за день больше чем в CANCELLATIONS_MAX_RATIO раза от обычного."""
    result = compare(history, day, "ended_subscriptions")
    if result is None:
        return SKIP
    value, base, ratio = result
    if ratio <= CANCELLATIONS_MAX_RATIO:
        return None
    return {
        "rule": "cancellations_spike",
        "metric": "ended_subscriptions",
        "value": value,
        "baseline": base,
        "change": round(ratio, 2),
        "message": (f"Отмены подписок за {day:%d.%m}: {_number(value)} — "
                    f"в {ratio:.1f} раза больше обычного (≈{_number(base)} в этот день недели)"),
        "hint": ("Проверить причины отмен: сбой списаний, изменение тарифов, "
                 "массовые жалобы; следить за выручкой в ближайшие дни"),
    }


# Список правил: свои правила добавляйте в конец файла и в этот список.
RULES = [rule_cancellations_spike]


# --- Запуск всех правил ------------------------------------------------------------

def detect(history: pd.DataFrame, day: date) -> list[dict]:
    """Все сработавшие правила за день (пустой список — день обычный)."""
    return [r for r in evaluate(history, day) if r["fired"]]


def evaluate(history: pd.DataFrame | None, day: date, data_ok: bool = True) -> list[dict]:
    """Результат каждого правила за день — для истории и защиты от повторов.

    evaluated=False — правило день не проверяло: данные недостоверны (data_ok=False)
    или мало истории. fired=True — сработало; тогда в словаре и поля тревоги.
    """
    results = []
    for rule in RULES:
        name = rule.__name__.removeprefix("rule_")
        outcome = rule(history, day) if data_ok and history is not None else SKIP
        if outcome == SKIP:
            results.append({"rule": name, "evaluated": False, "fired": False})
        elif outcome is None:
            results.append({"rule": name, "evaluated": True, "fired": False})
        else:
            results.append({**outcome, "rule": name, "evaluated": True, "fired": True})
    return results


# --- Каналы привлечения при всплеске отмен ----------------------------------------

def describe_channels(today: pd.DataFrame, usual: pd.DataFrame, top: int = 3) -> str:
    """Какие каналы дали отмены за день и какая у них обычная доля.

    today и usual — таблицы channel, ended (data.cancellations_by_channel)
    за день и за 4 недели до него.
    """
    total = int(today["ended"].sum()) if not today.empty else 0
    if total == 0:
        return ""
    usual_total = int(usual["ended"].sum()) if not usual.empty else 0
    usual_share = (dict(zip(usual["channel"], usual["ended"] / usual_total))
                   if usual_total else {})
    parts = []
    for channel, ended in today.nlargest(top, "ended")[["channel", "ended"]].itertuples(index=False):
        normal = usual_share.get(channel)
        tail = f", обычно {normal:.0%}" if normal is not None else ""
        parts.append(f"{channel} — {ended / total:.0%} ({_number(ended)}{tail})")
    return "По каналам привлечения: " + "; ".join(parts)


def add_cancellation_channels(results: list[dict], today: pd.DataFrame,
                              usual: pd.DataFrame) -> list[dict]:
    """Дописать к тревоге об отменах, с какими каналами связан всплеск."""
    text = describe_channels(today, usual)
    for result in results:
        if result["rule"] == "cancellations_spike" and result.get("fired") and text:
            result["message"] = f"{result['message']}. {text}"
    return results


# --- Отклонения выручки и среднего платежа ----------------------------

# Пороги откалиброваны на исторических данных.
AVG_PAYMENT_MAX_DEVIATION = _thresholds.avg_payment_max_deviation
REVENUE_MAX_DEVIATION = _thresholds.revenue_max_deviation
del _thresholds


def _rule_deviation(
    history: pd.DataFrame, day: date, metric: str,
    threshold: float, label: str, hint: str,
) -> dict | str | None:
    """Проверить отклонение от медианы того же дня недели."""

    if metric not in history.columns:
        return SKIP

    result = compare(history, day, metric)

    if result is None:
        return SKIP

    value, base, ratio = result

    if base <= 0:
        return SKIP

    if 1 - threshold <= ratio <= 1 + threshold:
        return None

    delta = ratio - 1

    return {
        "rule": f"{metric}_deviation",
        "metric": metric,
        "value": value,
        "baseline": base,
        "change": round(ratio, 4),
        "message": (
            f"{label} за {day:%d.%m}: {value:,.2f} ₽ против "
            f"{base:,.2f} ₽ в обычный день недели ({delta:+.1%})"
        ),
        "hint": hint,
    }


def rule_avg_payment_deviation(
    history: pd.DataFrame, day: date,
) -> dict | str | None:
    """Отклонение среднего платежа выше настроенного порога."""
    return _rule_deviation(
        history, day, "avg_payment",
        AVG_PAYMENT_MAX_DEVIATION, "Средний платёж",
        "Проверить цены тарифов и распределение платежей по тарифам.",
    )


def rule_revenue_deviation(
    history: pd.DataFrame, day: date,
) -> dict | str | None:
    """Отклонение выручки выше настроенного порога."""
    return _rule_deviation(
        history, day, "revenue",
        REVENUE_MAX_DEVIATION, "Выручка",
        "Проверить количество успешных платежей и средний платёж.",
    )


RULES.extend([
    rule_avg_payment_deviation,
    rule_revenue_deviation,
])
