"""Дашборд мониторинга ПРАЙМ.

Запуск:  uv run streamlit run src/prime/dashboard.py

Читает только локальное хранилище data/prime.sqlite. Чтобы было что
показать, сначала наполните его: uv run prime backfill --start … --end …
"""

from pathlib import Path

import streamlit as st

from prime import dashboard_data, factors
from prime.config import load_settings

st.set_page_config(page_title="Мониторинг ПРАЙМ", layout="wide")
settings = load_settings()
db = settings.storage_file

st.title("Мониторинг ПРАЙМ")

period = dashboard_data.available_period(db)
if period is None:
    st.info("Хранилище пустое. Наполните его: uv run prime backfill --start 2026-08-01 --end 2026-08-31")
    st.stop()


# --- Фильтр периода ------------------------------------------------------------

first, last = period
with st.sidebar:
    st.header("Период")
    chosen = st.date_input("Даты отчёта", value=(first, last),
                           min_value=first, max_value=last)
    start, end = chosen if isinstance(chosen, tuple) and len(chosen) == 2 else (first, last)
    st.caption(f"В хранилище: {first} — {last}")


# --- Динамика метрик -----------------------------------------------------------

table = dashboard_data.metrics_table(db, start, end)
st.header("Динамика метрик")

if table.empty:
    st.warning("За выбранный период отчётов нет.")
else:
    latest, previous = table.iloc[-1], table.iloc[-2] if len(table) > 1 else None
    cols = st.columns(4)
    for col, metric in zip(cols, ["revenue_day", "active_subscriptions",
                                  "new_subscriptions", "churn_rate"]):
        value = latest[metric]
        delta = None if previous is None else value - previous[metric]
        if metric == "churn_rate":
            col.metric(dashboard_data.METRICS[metric], f"{value:.2%}",
                       None if delta is None else f"{delta * 100:+.2f} п. п.",
                       delta_color="inverse")
        else:
            col.metric(dashboard_data.METRICS[metric], f"{value:,.0f}".replace(",", " "),
                       None if delta is None else f"{delta:+,.0f}".replace(",", " "))

    shown = st.multiselect(
        "Метрики на графике", options=list(table.columns),
        default=["revenue_day", "active_subscriptions"],
        format_func=lambda m: dashboard_data.METRICS[m])
    for metric in shown:
        st.subheader(dashboard_data.METRICS[metric])
        st.line_chart(table[metric])


# --- Проверки качества данных ---------------------------------------------------

st.header("Проверки качества данных")
matrix = dashboard_data.checks_matrix(db, start, end)
if matrix.empty:
    st.info("Результатов проверок за этот период нет.")
else:
    failed = dashboard_data.failed_checks(db, start, end)
    if failed.empty:
        st.success("Все проверки за период прошли.")
    else:
        st.error(f"Не прошло проверок: {len(failed)}")
        st.dataframe(failed, hide_index=True)
    with st.expander("Все проверки по дням"):
        st.dataframe(matrix)


# --- Факторный анализ выручки ---------------------------------------------------

st.header("Почему изменилась выручка")
factor_date = st.selectbox("Дата отчёта", options=list(reversed(table.index.date)) if not table.empty else [end])
result = dashboard_data.revenue_factors(db, factor_date)
if result is None:
    st.info("Для этой даты нет факторного разложения.")
else:
    png = Path(settings.data_dir) / f"factors-{factor_date}.png"
    if not png.exists():
        factors.save_waterfall(result, png)  # картинку рисует код факторного анализа
    st.image(str(png))


# --- История аномалий -----------------------------------------------------------

st.header("История аномалий")
st.info("Появится вместе с правилами аномалий (п. 3.6).")