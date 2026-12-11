"""Что считаем: показатели за день и за период.

Функции получают таблицу и даты и возвращают число. Откуда пришли данные
и куда уйдёт результат, они не знают, поэтому их легко проверить
на игрушечной таблице и вызвать из отчёта, из повторного прогона и из бота.
Дни считаются по UTC: в этом поясе время хранится в базе ПРАЙМ.
"""

from datetime import date, timedelta

import pandas as pd


def _paid(payments: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    paid = payments[payments["status"] == "success"]
    day = paid["paid_at"].dt.date.astype(object)
    return paid[(day >= start) & (day <= end)]


def revenue(payments: pd.DataFrame, start: date, end: date) -> float:
    """Выручка по успешным платежам с start по end включительно."""
    return float(_paid(payments, start, end)["amount"].sum())


def avg_payment(payments: pd.DataFrame, start: date, end: date) -> float | None:
    """Средний успешный платёж с start по end. None — платежей не было."""
    paid = _paid(payments, start, end)
    return float(paid["amount"].mean()) if len(paid) else None


def new_subscriptions(subscriptions: pd.DataFrame, day: date) -> int:
    """Сколько подписок оформлено в этот день."""
    return int((subscriptions["started_at"].dt.date == day).sum())


def active_subscriptions(subscriptions: pd.DataFrame, day: date) -> int:
    """Сколько подписок действовало на конец дня day.

    Началась не позже day и не закончилась до конца day.
    """
    started = subscriptions["started_at"].dt.date.astype(object) <= day
    ended = subscriptions["ended_at"]
    still_on = ended.isna() | (ended.dt.date.astype(object) > day)
    return int((started & still_on).sum())


def ended_subscriptions(subscriptions: pd.DataFrame, start: date, end: date) -> int:
    """Сколько подписок закончилось с start по end включительно."""
    day = subscriptions["ended_at"].dt.date.astype(object)
    return int(((day >= start) & (day <= end)).sum())


def churn_rate(subscriptions: pd.DataFrame, start: date, end: date) -> float | None:
    """Отток за период: закончившиеся / действовавшие на начало периода.

    «На начало» — на конец дня перед start. None — база пустая.
    """
    base = active_subscriptions(subscriptions, start - timedelta(days=1))
    return ended_subscriptions(subscriptions, start, end) / base if base else None


def weekly_metrics(
    payments: pd.DataFrame, subscriptions: pd.DataFrame, end: date,
) -> dict:
    """Рассчитать метрики за семь календарных дней, включая end."""
    start = end - timedelta(days=6)
    week_start = pd.Timestamp(start, tz="UTC")
    week_end = pd.Timestamp(end + timedelta(days=1), tz="UTC")

    paid = _paid(payments, start, end)
    payment_count = len(paid)
    total_revenue = float(paid["amount"].sum())

    started = subscriptions["started_at"]
    ended = subscriptions["ended_at"]
    active = (started < week_end) & (ended.isna() | (ended >= week_start))
    new = (started >= week_start) & (started < week_end)

    return {
        "revenue": total_revenue,
        "payment_count": payment_count,
        "avg_payment": total_revenue / payment_count if payment_count else None,
        "active_subscriptions": int(active.sum()),
        "new_subscriptions": int(new.sum()),
        "ended_subscriptions": ended_subscriptions(subscriptions, start, end),
        "churn_rate": churn_rate(subscriptions, start, end),
    }


def compare_weeks(
    payments: pd.DataFrame, subscriptions: pd.DataFrame, end: date,
) -> dict:
    """Вернуть метрики двух соседних недель и разницу между ними."""
    previous = weekly_metrics(payments, subscriptions, end - timedelta(days=7))
    current = weekly_metrics(payments, subscriptions, end)

    changes = {
        name: current[name] - previous[name]
        if current[name] is not None and previous[name] is not None
        else None
        for name in current
    }
    return {"previous": previous, "current": current, "changes": changes}
