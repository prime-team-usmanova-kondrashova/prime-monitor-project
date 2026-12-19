"""Дашборд мониторинга ПРАЙМ.

Запуск:  uv run streamlit run src/prime/dashboard.py

Читает только локальное хранилище data/prime.sqlite. Чтобы было что
показать, сначала наполните его: uv run prime backfill --start … --end …
"""

from datetime import timedelta
from pathlib import Path

import matplotlib.pyplot as plt
import streamlit as st

from prime import dashboard_charts, dashboard_data, factors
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

st.header("Динамика метрик")
table = dashboard_data.metrics_table(db, start, end)
summary = dashboard_data.day_summary(db, start, end)

if summary is None:
    st.warning("За выбранный период нет отчётов с корректными данными.")
else:
    day, compare_day = summary["day"], summary["compare_day"]
    st.caption(f"Показатели за **{day:%d.%m.%Y}** — последний день выбранного периода с "
               f"корректными данными. Изменение — к **{compare_day:%d.%m.%Y}**, тому же дню "
               f"недели неделей раньше: так не сравниваем будний день с выходным.")
    if summary["skipped"]:
        st.warning("После этой даты есть дни с проблемами данных: "
                   + ", ".join(f"{d:%d.%m}" for d in summary["skipped"])
                   + ". Их показатели недостоверны, подробности — в «Проверках качества».")
    labels = {
        "revenue_day": f"Выручка за {day:%d.%m}, ₽",
        "active_subscriptions": f"Активные подписки на конец {day:%d.%m}",
        "new_subscriptions": f"Новые подписки за {day:%d.%m}",
        "churn_rate": f"Отток за 7 дней по {day:%d.%m}",
    }
    for col, metric in zip(st.columns(4), dashboard_data.KPI):
        value = summary["values"][metric]
        before = summary["previous"][metric] if summary["previous"] else None
        delta = None if value is None or before is None else value - before
        if value is None:
            col.metric(labels[metric], "—")
        elif metric == "churn_rate":
            col.metric(labels[metric], f"{value:.2%}",
                       None if delta is None else f"{delta * 100:+.2f} п. п. к {compare_day:%d.%m}",
                       delta_color="inverse")
        else:
            col.metric(labels[metric], f"{value:,.0f}".replace(",", " "),
                       None if delta is None else f"{delta:+,.0f} к {compare_day:%d.%m}".replace(",", " "))

# первый график: выручка вместе с курсом ЦБ и праздниками
external = dashboard_data.external_table(db, start, end)
if not external.empty:
    fig = dashboard_charts.revenue_chart(
        external, dashboard_data.holidays_between(external.index.min(), external.index.max()))
    st.pyplot(fig)
    plt.close(fig)
    st.caption("Даты — дни событий. Курс ЦБ и праздники помогают отличить рыночные и "
               "календарные причины изменений выручки от наших.")

if not table.empty:
    others = [m for m in table.columns if m != "revenue_day"]
    shown = st.multiselect("Другие метрики", options=others, default=["active_subscriptions"],
                           format_func=lambda m: dashboard_data.METRICS[m])
    for metric in shown:
        st.subheader(dashboard_data.METRICS[metric])
        st.line_chart(table[metric])


# --- Доверительный интервал ---------------------------------------------------------

st.header("Доверительный интервал")
st.caption("Каждый день сравниваем с медианой того же дня недели за 4 прошлые недели. "
           "Полоса — интервал, в котором остаются обычные дни: те же пороги, что в правилах "
           "аномалий, подобраны по всей истории. Красные точки — резкое падение, оранжевые — "
           "резкий рост, серые крестики — дни с проблемами данных (не считаются аномалией).")
day_start, day_end = start - timedelta(days=1), end - timedelta(days=1)
for metric, rule in dashboard_data.CORRIDORS.items():
    band = dashboard_data.corridor(db, day_start, day_end, metric)
    if band.empty or band["median"].isna().all():
        st.info(f"{rule['label']}: для интервала нужны сохранённые отчёты за 4 недели до периода.")
        continue
    limits = (f"±{(rule['high'] - 1):.0%}" if rule["low"] is not None
              else f"не больше чем в {rule['high']:.0f} раза от обычного")
    fig = dashboard_charts.corridor_chart(band, f"{rule['label']} — интервал {limits}",
                                          log=rule["low"] is None)
    st.pyplot(fig)
    plt.close(fig)
    drops = band.index[band["drop"]]
    if len(drops):
        st.error(f"{rule['label']}: резкое падение — " + ", ".join(f"{d:%d.%m}" for d in drops))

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
    left, right = st.columns([3, 2])
    left.image(str(png))
    weeks = dashboard_data.week_comparison(db, factor_date)
    if weeks.empty:
        right.info("Нет недельного сравнения для этой даты.")
    else:
        right.subheader("Неделя к неделе")
        right.dataframe(weeks, hide_index=True)


# --- История аномалий -----------------------------------------------------------


st.header("История аномалий")
st.caption("Бизнес-аномалии по дню событий (дата отчёта − 1). "
           "При отправке отчётов в Telegram отдельная тревога предусмотрена для нового инцидента; "
           "следующие дни помечены «Продолжается». "
           "Колонка «Начало инцидента» показывает начало относительно выбранного периода, "
           "а не факт доставки тревоги. Backfill уведомления не отправляет. "
           "Дни с проблемами данных правила не проверяют: они в «Проверках качества».")
log_table = dashboard_data.anomaly_log(db, start, end)
if log_table.empty:
    st.success("За выбранный период бизнес-аномалий нет.")
else:
    all_rules = sorted(log_table["Правило"].unique())
    rules = st.multiselect("Правила", all_rules, default=all_rules)
    events = dashboard_data.incidents(db, start, end)
    events = events[events["Правило"].isin(rules)]
    shown = log_table[log_table["Правило"].isin(rules)]

    left, right = st.columns(2)
    left.metric("Инцидентов", len(events))
    right.metric("Дней со срабатыванием", len(shown))

    st.subheader("Инциденты")
    st.dataframe(events, hide_index=True)
    st.subheader("Все дни со срабатыванием")
    st.dataframe(shown, hide_index=True)