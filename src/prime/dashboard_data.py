"""Данные для дашборда: только из локального хранилища, без обращений к учебной базе.

Функции чистые — получают путь к SQLite и даты, возвращают таблицы.
Поэтому их можно проверить тестами без Streamlit.
"""

from datetime import date
from pathlib import Path

import pandas as pd

from prime import storage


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