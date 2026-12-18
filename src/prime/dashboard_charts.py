"""Графики дашборда (matplotlib). Получают таблицы из dashboard_data, возвращают фигуру."""

import matplotlib

matplotlib.use("Agg")  # рисуем без окна: картинку показывает Streamlit

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

LINE = "#1f4e79"
BAND = "#cfe0f1"
ALERT = "#c0392b"
SECOND = "#e67e22"
RISE = "#d68910"       # резкий рост
HOLIDAY = "#9e9e9e"


def _dates(ax) -> None:
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
    ax.grid(axis="y", alpha=0.3)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def _numbers(ax) -> None:
    ax.yaxis.set_major_formatter(
        matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:,.0f}".replace(",", " ")))



def corridor_chart(table: pd.DataFrame, title: str, log: bool = False):
    """Линия показателя на фоне доверительного интервала (интервала нормы).

    Резкое падение — красные точки, резкий рост — оранжевые, проблема данных — серые крестики.

    log=True — логарифмическая шкала: всплеск в десятки раз не сплющивает обычные дни.
    """
    fig, ax = plt.subplots(figsize=(10, 3.4))
    x = pd.to_datetime(table.index)
    value = table["value"].astype(float)
    if log:
        value = value.where(value > 0)       # ноль на логарифмической шкале не рисуется
    floor = max(float(value.min(skipna=True)) * 0.5, 1.0) if log and value.notna().any() else 0.0
    low = table["low"].astype(float).fillna(floor)
    high = table["high"].astype(float)
    ax.fill_between(x, low.where(table["median"].notna()), high.where(table["median"].notna()),
                    color=BAND, label="Доверительный интервал", step="mid")
    ax.plot(x, table["median"].astype(float), color=LINE, alpha=0.4, lw=1, ls="--",
            label="Медиана того же дня недели")
    ax.plot(x, value.where(~table["data_problem"]), color=LINE, lw=1.8, label="Факт")
    for flag, color, name in (("drop", ALERT, "Резкое падение"), ("rise", RISE, "Резкий рост")):
        hit = table[flag] if flag in table.columns else pd.Series(False, index=table.index)
        if hit.any():
            ax.scatter(x[hit.values], value[hit], color=color, zorder=5, s=36,
                       label=f"{name}: {int(hit.sum())} дн.")
    bad = table[table["data_problem"]]
    if not bad.empty:
        y = value[table["data_problem"]].fillna(table["median"][table["data_problem"]]).astype(float)
        ax.scatter(pd.to_datetime(bad.index), y, color="#7f7f7f", marker="x", zorder=5, s=40,
                   label=f"Проблема данных: {len(bad)} дн.")
    ax.set_title(title, loc="left", fontsize=12)
    _dates(ax)
    if log:
        ax.set_yscale("log")
    _numbers(ax)
    ax.legend(loc="upper left", fontsize=8, frameon=False, ncol=4)
    fig.tight_layout()
    return fig    

def revenue_chart(table: pd.DataFrame, holidays: dict):
    """Выручка (левая ось), курс USD ЦБ (правая ось) и праздники РФ — серые полосы с подписями.

    table — dashboard_data.external_table (индекс — день события),
    holidays — dashboard_data.holidays_between за тот же период.
    """
    fig, ax = plt.subplots(figsize=(10, 3.8))
    x = pd.to_datetime(table.index)
    problem = table["data_problem"] if "data_problem" in table.columns else pd.Series(False, index=table.index)
    ax.plot(x, table["revenue_day"].where(~problem), color=LINE, lw=1.8, label="Выручка за день, ₽")
    if problem.any():                        # сбой данных — не падение выручки
        ax.scatter(x[problem.values], table["revenue_day"][problem], color="#7f7f7f", marker="x",
                   s=40, zorder=5, label=f"Проблема данных: {int(problem.sum())} дн.")
    ax.set_ylabel("Выручка за день, ₽", color=LINE)
    _numbers(ax)
    right = None
    if table["USD"].notna().any():
        right = ax.twinx()
        right.plot(x, table["USD"], color=SECOND, lw=1.4, label="Курс USD ЦБ, ₽")
        right.set_ylabel("Курс USD, ₽", color=SECOND)
        right.spines["top"].set_visible(False)

    # подряд идущие праздничные дни — одна полоса и одна подпись (1–8 января — один блок)
    groups = []
    for day, name in sorted(holidays.items()):
        if groups and (day - groups[-1][1]).days == 1:
            groups[-1][1] = day
            if name not in groups[-1][2]:
                groups[-1][2].append(name)
        else:
            groups.append([day, day, [name]])
    top = ax.get_ylim()[1]
    for first, last, names in groups:
        ax.axvspan(pd.Timestamp(first) - pd.Timedelta(hours=12),
                   pd.Timestamp(last) + pd.Timedelta(hours=12), color=HOLIDAY, alpha=0.25)
        ax.text(pd.Timestamp(first), top, ", ".join(names), rotation=90, va="top", ha="right",
                fontsize=7, color="#555555")

    _dates(ax)
    lines, labels = ax.get_legend_handles_labels()
    if right:
        more = right.get_legend_handles_labels()
        lines, labels = lines + more[0], labels + more[1]
    if groups:
        lines.append(plt.Rectangle((0, 0), 1, 1, color=HOLIDAY, alpha=0.25))
        labels.append("Праздник")
    ax.legend(lines, labels, loc="upper left", bbox_to_anchor=(0, -0.1), fontsize=8,
              frameon=False, ncol=4)
    ax.set_title("Выручка за день, курс ЦБ и праздники", loc="left", fontsize=12)
    fig.tight_layout()
    return fig


