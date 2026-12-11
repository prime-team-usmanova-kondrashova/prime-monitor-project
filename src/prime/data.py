"""Откуда берём данные: учебная база ПРАЙМ или снимок CSV.

Источник выбирает настройка PRIME_SOURCE (db | csv). Обе ветки возвращают
одинаковые таблицы, поэтому metrics.py и report.py не знают, откуда данные.

Правила для базы (она общая на всех студентов):
* грузим только окно, нужное отчёту, и только нужные колонки — не таблицы целиком;
* значения передаём параметрами (:name), а не подстановкой через f-строки;
* не берём ничего, что стало известно в день отчёта или позже (>= as_of).
  Отмену 25.08 отчёт за 24.08 ещё не видит, и подписка для него действующая;
* границы дней — полночь UTC: параметры передаём с часовым поясом, поэтому
  результат не зависит от часового пояса сессии.
"""

import logging
from datetime import date, datetime, timedelta, timezone
from functools import cache

import pandas as pd
from sqlalchemy import Engine, text

from prime.config import Settings, get_engine

log = logging.getLogger(__name__)

# --- SQL ---------------------------------------------------------------------

SQL_PAYMENTS = """
select paid_at, status, amount
from prime.payments
where paid_at >= :start
  and paid_at <  :end
"""

# Подписки, которые могли быть активны в окне [since, as_of).
# Окончание, которое случится в день отчёта или позже, ещё неизвестно → null.
SQL_SUBSCRIPTIONS = """
select started_at,
       case when ended_at < :as_of then ended_at end as ended_at
from prime.subscriptions
where started_at < :as_of
  and (ended_at is null or ended_at >= :since)
"""

# Последний день с платежами, известный на момент as_of. Агрегат в SQL: одна строка.
SQL_LAST_PAYMENT = """
select max(paid_at) as last_paid_at
from prime.payments
where paid_at < :as_of
"""


def _midnight_utc(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)


@cache
def _engine() -> Engine:
    """Один движок на запуск, а не новое подключение на каждый запрос."""
    return get_engine()


def _query(sql: str, params: dict) -> pd.DataFrame:
    with _engine().connect() as conn:
        return pd.read_sql(text(sql), conn, params=params)


def _to_utc(table: pd.DataFrame, *columns: str) -> pd.DataFrame:
    for col in columns:
        table[col] = pd.to_datetime(table[col], utc=True)
    return table


def _read_csv(settings: Settings, name: str, dates: list[str]) -> pd.DataFrame:
    table = pd.read_csv(settings.data_dir / name, parse_dates=dates)
    return _to_utc(table, *dates)


# --- функции для отчёта ------------------------------------------------------

def load_payments(settings: Settings, start: date, end: date) -> pd.DataFrame:
    """Платежи с start по end включительно: paid_at, status, amount."""
    if settings.source == "db":
        table = _query(SQL_PAYMENTS, {"start": _midnight_utc(start),
                                      "end": _midnight_utc(end + timedelta(days=1))})
        table = _to_utc(table, "paid_at")
        table["amount"] = table["amount"].astype(float)  # numeric приходит как Decimal
    else:
        table = _read_csv(settings, "payments.csv", ["paid_at"])
        day = table["paid_at"].dt.date.astype(object)
        table = table[(day >= start) & (day <= end)][["paid_at", "status", "amount"]]
    log.info("Платежей за %s..%s: %d", start, end, len(table))
    return table.reset_index(drop=True)


def load_subscriptions(settings: Settings, since: date, as_of: date) -> pd.DataFrame:
    """Подписки, которые могли быть активны с since до as_of: started_at, ended_at.

    ended_at в день as_of и позже заменяется на пусто: на момент отчёта
    об этом окончании ещё никто не знает.
    """
    if settings.source == "db":
        table = _query(SQL_SUBSCRIPTIONS, {"since": _midnight_utc(since),
                                           "as_of": _midnight_utc(as_of)})
        table = _to_utc(table, "started_at", "ended_at")
    else:
        table = _read_csv(settings, "subscriptions.csv", ["started_at", "ended_at"])
        started = table["started_at"].dt.date.astype(object)
        ended = table["ended_at"].dt.date.astype(object)
        table = table[(started < as_of) & (ended.isna() | (ended >= since))].copy()
        table.loc[ended >= as_of, "ended_at"] = pd.NaT
        table = table[["started_at", "ended_at"]]
    log.info("Подписок в окне %s..%s: %d", since, as_of, len(table))
    return table.reset_index(drop=True)


def last_data_day(settings: Settings, as_of: date) -> date | None:
    """Последний день с платежами до as_of. None — платежей нет совсем."""
    if settings.source == "db":
        value = _query(SQL_LAST_PAYMENT, {"as_of": _midnight_utc(as_of)}).iloc[0, 0]
        last = None if pd.isna(value) else pd.to_datetime(value, utc=True).date()
    else:
        paid = _read_csv(settings, "payments.csv", ["paid_at"])["paid_at"]
        paid = paid[paid.dt.date.astype(object) < as_of]
        last = paid.max().date() if len(paid) else None
    log.info("Последний день с платежами до %s: %s", as_of, last)
    return last
