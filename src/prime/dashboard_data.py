"""Данные для дашборда: только из локального хранилища, без обращений к учебной базе.

Функции чистые — получают путь к SQLite и даты, возвращают таблицы.
Поэтому их можно проверить тестами без Streamlit.
"""

from datetime import date, timedelta

from pathlib import Path

import pandas as pd

from prime import anomalies, storage

# --- Подписи -------------------------------------------------------------------

# какие метрики показываем на графиках и как они подписаны
METRICS = {
    "revenue_day": "Выручка за день, ₽",
    "revenue_7d": "Выручка за 7 дней, ₽",
    "avg_payment": "Средний платёж, ₽",
    "new_subscriptions": "Новые подписки",
    "ended_subscriptions": "Завершённые подписки",
    "active_subscriptions": "Активные подписки",
    "churn_rate": "Отток за 7 дней",
}

# подписи проверок качества
CHECK_NAMES = {
    "payments_exist": "Платежи есть",
    "positive_amounts": "Суммы > 0",
    "failed_share": "Доля неуспешных",
    "subscription_dates": "Даты подписок",
    "no_duplicate_payments": "Нет дублей",
    "payment_volume": "Объём платежей",
}

# --- Праздники РФ ------------------------------------------------------------------

# Официальные нерабочие праздничные дни (ст. 112 Трудового кодекса РФ).
# Берём из календаря, а не только из ответов API: так праздники видны
# на любом периоде, даже если в день расчёта отчёта источник был недоступен.
RU_HOLIDAYS = {
    (1, 1): "Новогодние каникулы", (1, 2): "Новогодние каникулы",
    (1, 3): "Новогодние каникулы", (1, 4): "Новогодние каникулы",
    (1, 5): "Новогодние каникулы", (1, 6): "Новогодние каникулы",
    (1, 7): "Рождество Христово", (1, 8): "Новогодние каникулы",
    (2, 23): "День защитника Отечества",
    (3, 8): "Международный женский день",
    (5, 1): "Праздник Весны и Труда",
    (5, 9): "День Победы",
    (6, 12): "День России",
    (11, 4): "День народного единства",
}


def holidays_between(start: date, end: date) -> dict[date, str]:
    """Праздники РФ с start по end включительно."""
    found, day = {}, start
    while day <= end:
        if (day.month, day.day) in RU_HOLIDAYS:
            found[day] = RU_HOLIDAYS[(day.month, day.day)]
        day += timedelta(days=1)
    return found

# --- Вспомогательные функции ---------------------------------------------------

def _in_period(table: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Оставить строки с датой отчёта от start до end включительно."""
    if table.empty:
        return table
    dates = pd.to_datetime(table["report_date"]).dt.date
    return table[(dates >= start) & (dates <= end)].reset_index(drop=True)


# --- Метрики -------------------------------------------------------------------

def available_period(path: Path) -> tuple[date, date] | None:
    """Первая и последняя сохранённая дата отчёта. None — хранилище пустое."""
    daily = storage.load_daily(path)
    if daily.empty:
        return None
    dates = pd.to_datetime(daily["report_date"]).dt.date
    return dates.min(), dates.max()


def metrics_table(path: Path, start: date, end: date) -> pd.DataFrame:
    """Метрики по датам отчёта: индекс — дата, колонки — METRICS."""
    daily = _in_period(storage.load_daily(path), start, end)
    if daily.empty:
        return pd.DataFrame(columns=list(METRICS))
    table = daily.set_index(pd.to_datetime(daily["report_date"]))
    return table[[m for m in METRICS if m in table.columns]].astype(float)

# --- Карточки дня ----------------------------------------------------------------

KPI = ["revenue_day", "active_subscriptions", "new_subscriptions", "churn_rate"]


def day_summary(path: Path, start: date, end: date) -> dict | None:
    """Показатели последнего дня периода с корректными данными и того же дня неделей раньше.

    Дни, где проверки качества не прошли, пропускаем: иначе неполная выгрузка
    выглядела бы как обвал выручки. Возвращает day, compare_day, values,
    previous (None, если отчёта неделей раньше нет) и skipped (пропущенные дни).
    """
    daily = _in_period(storage.load_daily(path), start, end)
    if daily.empty or "day" not in daily.columns:
        return None
    daily = daily.assign(_day=pd.to_datetime(daily["day"]).dt.date).sort_values("_day")
    ok = daily["quality_ok"].map(lambda q: q is not False) if "quality_ok" in daily.columns \
        else pd.Series(True, index=daily.index)
    good = daily[ok]
    if good.empty:
        return None
    row = good.iloc[-1]
    day = row["_day"]
    skipped = [d for d in daily.loc[~ok, "_day"] if d > day]

    compare_day = day - timedelta(days=7)        # тот же день недели неделей раньше
    every = storage.load_daily(path)
    before = every[pd.to_datetime(every["day"]).dt.date == compare_day]

    def pick(r):
        return {m: (float(r[m]) if m in r and pd.notna(r[m]) else None) for m in KPI}

    return {"day": day, "compare_day": compare_day, "values": pick(row),
            "previous": pick(before.iloc[0]) if not before.empty else None, "skipped": skipped}

            
# --- Проверки качества ---------------------------------------------------------

def checks_matrix(path: Path, start: date, end: date) -> pd.DataFrame:
    """Результаты проверок: строка — дата отчёта, колонка — проверка, значение ✓/✗."""
    checks = _in_period(storage.load_checks(path), start, end)
    if checks.empty:
        return pd.DataFrame()
    matrix = checks.pivot(index="report_date", columns="name", values="ok")
    matrix = matrix[[c for c in CHECK_NAMES if c in matrix.columns]]
    return matrix.map(lambda ok: "✓" if ok else "✗").rename(columns=CHECK_NAMES)


def failed_checks(path: Path, start: date, end: date) -> pd.DataFrame:
    """Только непрошедшие проверки: дата, проверка, сообщение."""
    checks = _in_period(storage.load_checks(path), start, end)
    if checks.empty:
        return pd.DataFrame(columns=["Дата отчёта", "Проверка", "Что случилось"])
    failed = checks[~checks["ok"]]
    return pd.DataFrame({
        "Дата отчёта": failed["report_date"],
        "Проверка": failed["name"].map(CHECK_NAMES).fillna(failed["name"]),
        "Что случилось": failed["message"],
    }).reset_index(drop=True)


# --- Факторный анализ ----------------------------------------------------------

def revenue_factors(path: Path, report_date: date) -> dict | None:
    """Факторное разложение выручки за дату отчёта, как его сохранил отчёт."""
    daily = storage.load_daily(path)
    if daily.empty or "revenue_factors" not in daily.columns:
        return None
    row = daily[daily["report_date"] == report_date.isoformat()]
    if row.empty:
        return None
    factors = row.iloc[0]["revenue_factors"]
    return factors if isinstance(factors, dict) else None


# --- Доверительный интервал (интервал нормы) ---------------------------------------------------------------

# Те же правила, что в anomalies.py: медиана того же дня недели за 4 недели
# и допустимое отношение к ней. low/high — границы отношения (None — без границы).
CORRIDORS = {
    "revenue_day": {"label": "Выручка за день, ₽",
                    "low": 1 - anomalies.REVENUE_MAX_DEVIATION,
                    "high": 1 + anomalies.REVENUE_MAX_DEVIATION},
    "avg_payment": {"label": "Средний платёж, ₽",
                    "low": 1 - anomalies.AVG_PAYMENT_MAX_DEVIATION,
                    "high": 1 + anomalies.AVG_PAYMENT_MAX_DEVIATION},
    "ended_subscriptions": {"label": "Отмены подписок за день", "low": None,
                            "high": anomalies.CANCELLATIONS_MAX_RATIO},
}


def daily_values(path: Path) -> pd.DataFrame:
    """Метрики по дню событий (day = дата отчёта − 1) из всех сохранённых отчётов.

    Колонка data_problem — проверки качества за этот день не прошли.
    """
    daily = storage.load_daily(path)
    if daily.empty or "day" not in daily.columns:
        return pd.DataFrame()
    table = daily.set_index(pd.to_datetime(daily["day"]).dt.date)
    columns = [c for c in CORRIDORS if c in table.columns]
    values = table[columns].apply(pd.to_numeric, errors="coerce")
    quality = table["quality_ok"] if "quality_ok" in table.columns else pd.Series(True, index=table.index)
    values["data_problem"] = quality.map(lambda ok: ok is False)
    return values.sort_index()


def corridor(path: Path, start: date, end: date, metric: str) -> pd.DataFrame:
    """Показатель, медиана того же дня недели за 4 недели, границы нормы и выход за них.

    Медиана считается по всем сохранённым дням, поэтому для начала периода
    нужны сохранённые отчёты за 4 недели до него.
    """
    values = daily_values(path)
    if values.empty or metric not in values.columns:
        return pd.DataFrame()
    series = values[metric].where(~values["data_problem"])   # битые дни не идут в медиану
    rule = CORRIDORS[metric]
    rows = []
    day = start
    while day <= end:                       # каждый день периода: пропуски дают разрыв линии
        stored = day in values.index
        problem = bool(values.at[day, "data_problem"]) if stored else False
        value = values.at[day, metric] if stored else None
        past = [series.get(day - timedelta(weeks=k)) for k in range(1, anomalies.WEEKS + 1)]
        past = [v for v in past if v is not None and pd.notna(v)]
        enough = stored and len(past) >= anomalies.MIN_HISTORY   # в пропуске полосу не рисуем
        median = float(pd.Series(past).median()) if enough else None
        low = median * rule["low"] if median is not None and rule["low"] is not None else None
        high = median * rule["high"] if median is not None and rule["high"] is not None else None
        usable = not problem and value is not None and pd.notna(value) and median is not None
        drop = bool(usable and low is not None and value < low)
        rise = bool(usable and high is not None and value > high)
        rows.append({"day": day, "value": value, "median": median, "low": low, "high": high,
                     "outside": drop or rise, "drop": drop, "rise": rise, "data_problem": problem})        
        day += timedelta(days=1)
    table = pd.DataFrame(rows).set_index("day")
    return table if table["value"].notna().any() else pd.DataFrame()

# --- Внешние данные ----------------------------------------------------------------

def external_table(path: Path, start: date, end: date) -> pd.DataFrame:
    """Выручка, курсы ЦБ и праздники по дню событий за период отчётов."""
    daily = _in_period(storage.load_daily(path), start, end)
    if daily.empty or "day" not in daily.columns:
        return pd.DataFrame()
    table = pd.DataFrame({"day": pd.to_datetime(daily["day"]).dt.date})
    for column in ("revenue_day", "USD", "EUR"):
        table[column] = pd.to_numeric(daily.get(column), errors="coerce")
    table["holiday"] = daily["holiday"] if "holiday" in daily.columns else None
    quality = daily["quality_ok"] if "quality_ok" in daily.columns else pd.Series(True, index=daily.index)
    table["data_problem"] = quality.map(lambda ok: ok is False).values
    return table.set_index("day").sort_index()


# --- Неделя к неделе ---------------------------------------------------------------

WEEK_METRICS = {
    "revenue": "Выручка, ₽",
    "payment_count": "Платежи",
    "avg_payment": "Средний платёж, ₽",
    "active_subscriptions": "Активные подписки",
    "new_subscriptions": "Новые подписки",
    "ended_subscriptions": "Завершённые подписки",
    "churn_rate": "Отток",
}


def week_comparison(path: Path, report_date: date) -> pd.DataFrame:
    """Таблица «прошлая неделя → эта неделя → изменение» из сохранённого отчёта."""
    daily = storage.load_daily(path)
    if daily.empty or "weekly_metrics" not in daily.columns:
        return pd.DataFrame()
    row = daily[daily["report_date"] == report_date.isoformat()]
    weeks = row.iloc[0]["weekly_metrics"] if not row.empty else None
    if not isinstance(weeks, dict):
        return pd.DataFrame()

    def show(name, value):
        if value is None or pd.isna(value):
            return "—"
        if name == "churn_rate":
            return f"{value:.2%}"
        return f"{value:,.0f}".replace(",", " ")

    rows = []
    for name, label in WEEK_METRICS.items():
        before, after = weeks["previous"].get(name), weeks["current"].get(name)
        if before is None or after is None:
            change = "—"
        elif name == "churn_rate":
            change = f"{(after - before) * 100:+.2f} п. п."
        else:
            change = f"{(after - before) / before:+.1%}" if before else "—"
        rows.append({"Показатель": label, "Прошлая неделя": show(name, before),
                     "Эта неделя": show(name, after), "Изменение": change})
    return pd.DataFrame(rows)


# --- История аномалий ------------------------------------------------------------

RULE_LABELS = {
    "cancellations_spike": "Всплеск отмен подписок",
    "revenue_deviation": "Отклонение выручки",
    "avg_payment_deviation": "Отклонение среднего платежа",
}


def _fired_in_period(path: Path, start: date, end: date) -> pd.DataFrame:
    """Срабатывания правил за дни событий периода (день события = дата отчёта − 1).

    Номер инцидента считаем по всей истории, а не только по периоду: если
    инцидент начался раньше периода, первый день в периоде — «продолжается».
    """
    table = storage.load_anomalies(path)
    if table.empty:
        return table
    table = table.sort_values(["rule", "day"]).copy()
    table["incident"] = table.groupby("rule")["new"].cumsum()
    table["day"] = pd.to_datetime(table["day"]).dt.date
    first, last = start - timedelta(days=1), end - timedelta(days=1)
    return table[(table["day"] >= first) & (table["day"] <= last)]


def anomaly_log(path: Path, start: date, end: date) -> pd.DataFrame:
    """Все дни, когда сработало правило: новые инциденты и их продолжение."""
    table = _fired_in_period(path, start, end)
    if table.empty:
        return pd.DataFrame()
    return pd.DataFrame({
        "День": table["day"],
        "Правило": table["rule"].map(RULE_LABELS).fillna(table["rule"]),
        "Статус": table["new"].map({True: "Новый инцидент", False: "Продолжается"}),
        "Что произошло": table["message"],
        "Что проверить": table["hint"],
    }).sort_values("День", ascending=False).reset_index(drop=True)


def incidents(path: Path, start: date, end: date) -> pd.DataFrame:
    """Инциденты: подряд идущие дни срабатывания одного правила — одна строка."""
    table = _fired_in_period(path, start, end)
    if table.empty:
        return pd.DataFrame()
    grouped = (table.groupby(["rule", "incident"])
               .agg(begin=("day", "min"), finish=("day", "max"), days=("day", "size"),
                    started_here=("new", "any"))
               .reset_index()
               .sort_values("begin", ascending=False))
    return pd.DataFrame({
        "Правило": grouped["rule"].map(RULE_LABELS).fillna(grouped["rule"]),
        "Начало": grouped["begin"],
        "Конец": grouped["finish"],
        "Дней": grouped["days"],
        "Тревога": grouped["started_here"].map({True: "отправлена в начале",
                                                False: "начался до периода"}),
    }).reset_index(drop=True)


