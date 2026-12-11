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
