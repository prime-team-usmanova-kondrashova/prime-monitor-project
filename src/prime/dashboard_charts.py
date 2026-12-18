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


def _dates(ax) -> None:
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
    ax.grid(axis="y", alpha=0.3)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)


def _numbers(ax) -> None:
    ax.yaxis.set_major_formatter(
        matplotlib.ticker.FuncFormatter(lambda x, _: f"{x:,.0f}".replace(",", " ")))



def corridor_chart(table: pd.DataFrame, title: str, log: bool = False):
    """Линия показателя на фоне коридора нормы; дни вне коридора — красные точки.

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
                    color=BAND, label="Норма", step="mid")
    ax.plot(x, table["median"].astype(float), color=LINE, alpha=0.4, lw=1, ls="--",
            label="Медиана того же дня недели")
    ax.plot(x, value.where(~table["data_problem"]), color=LINE, lw=1.8, label="Факт")
    out = table[table["outside"]]
    if not out.empty:
        ax.scatter(pd.to_datetime(out.index), value[table["outside"]], color=ALERT,
                   zorder=5, s=36, label=f"Вне нормы: {len(out)} дн.")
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
    

def external_chart(table: pd.DataFrame):
    """Выручка (левая ось) и курс USD (правая ось), праздники — вертикальные полосы."""
    fig, ax = plt.subplots(figsize=(10, 3.4))
    x = pd.to_datetime(table.index)
    ax.plot(x, table["revenue_day"], color=LINE, lw=1.8, label="Выручка за день, ₽")
    ax.set_ylabel("Выручка, ₽", color=LINE)
    _numbers(ax)
    right = ax.twinx()
    right.plot(x, table["USD"], color=SECOND, lw=1.5, label="Курс USD, ₽")
    right.set_ylabel("Курс USD, ₽", color=SECOND)
    right.spines["top"].set_visible(False)
    holidays = table[table["holiday"].notna() & (table["holiday"] != "")]
    for day, name in holidays["holiday"].items():
        ax.axvspan(pd.Timestamp(day) - pd.Timedelta(hours=12), pd.Timestamp(day) + pd.Timedelta(hours=12),
                   color="#999999", alpha=0.25)
    _dates(ax)
    lines = ax.get_lines() + right.get_lines()
    labels = [line.get_label() for line in lines]
    if not holidays.empty:
        lines.append(plt.Rectangle((0, 0), 1, 1, color="#999999", alpha=0.25))
        labels.append("Праздник")
    ax.legend(lines, labels, loc="upper left", fontsize=8, frameon=False, ncol=3)
    ax.set_title("Выручка, курс ЦБ и праздники", loc="left", fontsize=12)
    fig.tight_layout()
    return fig



