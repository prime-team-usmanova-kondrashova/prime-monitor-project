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


# Число платежей по дням (UTC). Агрегат в SQL: одна строка на день, а не все платежи.
SQL_DAILY_PAYMENT_COUNTS = """
select (paid_at at time zone 'UTC')::date as day,
       count(*)                           as payments
from prime.payments
where paid_at >= :start
  and paid_at <  :end
group by 1
order by 1
"""

# Сколько платежей за период повторяют уже встреченный payment_id.
SQL_DUPLICATE_PAYMENTS = """
select count(*) - count(distinct payment_id) as duplicates
from prime.payments
where paid_at >= :start
  and paid_at <  :end
"""

# Платежи по дням для поиска аномалий: выручка и число успешных платежей.
SQL_DAILY_PAYMENTS = """
select (paid_at at time zone 'UTC')::date                 as day,
       coalesce(sum(amount) filter (where status = 'success'), 0) as revenue,
       count(*) filter (where status = 'success')          as payments
from prime.payments
where paid_at >= :start
  and paid_at <  :end
group by 1
"""

# Новые и закончившиеся подписки по дням. Окончание учитывается в день,
# когда оно произошло, и только если известно до :end (дата отчёта).
SQL_DAILY_SUBSCRIPTIONS = """
select day, sum(is_new) as new_subscriptions, sum(is_ended) as ended_subscriptions
from (
    select (started_at at time zone 'UTC')::date as day, 1 as is_new, 0 as is_ended
    from prime.subscriptions
    where started_at >= :start and started_at < :end
    union all
    select (ended_at at time zone 'UTC')::date, 0, 1
    from prime.subscriptions
    where ended_at >= :start and ended_at < :end
) as events
group by day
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


# Отмены по каналу привлечения владельца подписки. Пустой канал — явная
# категория «без канала»: иначе group by потеряет эти подписки и сумма
# по каналам не сойдётся с общим числом отмен.
SQL_CANCELLATIONS_BY_CHANNEL = """
select coalesce(nullif(c.acquisition_channel, ''), 'без канала') as channel,
       count(*) as ended
from prime.subscriptions s
left join prime.clients c on c.client_id = s.owner_client_id
where s.ended_at >= :start
  and s.ended_at < :end
group by 1
order by ended desc
"""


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


# --- функции для проверок качества -------------------------------------------

def daily_payment_counts(settings: Settings, start: date, end: date) -> pd.DataFrame:
    """Число платежей по дням с start по end включительно: day, payments.

    Дни без платежей в результат не попадают — их отсутствие и ловит проверка.
    """
    if settings.source == "db":
        table = _query(SQL_DAILY_PAYMENT_COUNTS, {"start": _midnight_utc(start),
                                                  "end": _midnight_utc(end + timedelta(days=1))})
        table["day"] = pd.to_datetime(table["day"]).dt.date
        table["payments"] = table["payments"].astype(int)
    else:
        paid = load_payments(settings, start, end)["paid_at"]
        table = (paid.dt.floor("D").dt.date.astype(object)
                 .value_counts().sort_index()
                 .rename_axis("day").reset_index(name="payments"))
    log.info("Число платежей по дням %s..%s: %d дн.", start, end, len(table))
    return table


def count_duplicate_payments(settings: Settings, day: date) -> int | None:
    """Сколько платежей за день повторяют уже встреченный payment_id.

    None — проверить нельзя: в снимке CSV нет колонки payment_id.
    Одинаковые время, статус и сумма — ещё не дубль: у разных клиентов
    они могут совпасть, поэтому без идентификатора не гадаем.
    """
    start, end = _midnight_utc(day), _midnight_utc(day + timedelta(days=1))
    if settings.source == "db":
        duplicates = int(_query(SQL_DUPLICATE_PAYMENTS, {"start": start, "end": end}).iloc[0, 0])
    else:
        table = _read_csv(settings, "payments.csv", ["paid_at"])
        if "payment_id" not in table.columns:
            log.info("Дубли платежей за %s не проверены: в снимке нет payment_id", day)
            return None
        table = table[(table["paid_at"] >= pd.Timestamp(start)) & (table["paid_at"] < pd.Timestamp(end))]
        duplicates = int(table["payment_id"].duplicated().sum())
    log.info("Дублей платежей за %s: %d", day, duplicates)
    return duplicates

# --- функции для поиска аномалий ---------------------------------------------

HISTORY_COLUMNS = ["revenue", "payments", "avg_payment", "new_subscriptions", "ended_subscriptions"]


def daily_history(settings: Settings, start: date, end: date) -> pd.DataFrame:
    """Метрики по дням с start по end включительно, индекс — день (date).

    Колонки: revenue, payments, avg_payment, new_subscriptions, ended_subscriptions.
    Всё считается агрегатами в SQL: одна строка на день. Дни без событий — нули.
    """
    if settings.source == "db":
        params = {"start": _midnight_utc(start), "end": _midnight_utc(end + timedelta(days=1))}
        pays = _query(SQL_DAILY_PAYMENTS, params)
        subs = _query(SQL_DAILY_SUBSCRIPTIONS, params)
        for table in (pays, subs):
            table["day"] = pd.to_datetime(table["day"]).dt.date
    else:
        p = load_payments(settings, start, end)
        p = p[p["status"] == "success"]
        pays = (p.assign(day=p["paid_at"].dt.floor("D").dt.date.astype(object))
                 .groupby("day").agg(revenue=("amount", "sum"), payments=("amount", "size"))
                 .reset_index())
        s = load_subscriptions(settings, start, end + timedelta(days=1))
        new = s["started_at"].dt.floor("D").dt.date.astype(object).value_counts()
        ended = s["ended_at"].dropna().dt.floor("D").dt.date.astype(object).value_counts()
        subs = pd.DataFrame({"new_subscriptions": new, "ended_subscriptions": ended})
        subs = subs.rename_axis("day").reset_index()

    days = pd.Index([start + timedelta(days=i) for i in range((end - start).days + 1)], name="day")
    table = (pays.set_index("day").join(subs.set_index("day"), how="outer")
             .reindex(days).fillna(0))
    table["revenue"] = table["revenue"].astype(float)
    for col in ("payments", "new_subscriptions", "ended_subscriptions"):
        table[col] = table[col].astype(int)
    table["avg_payment"] = (table["revenue"] / table["payments"]).where(table["payments"] > 0)
    log.info("История метрик %s..%s: %d дн.", start, end, len(table))
    return table[HISTORY_COLUMNS]


def cancellations_by_channel(settings: Settings, start: date, end: date) -> pd.DataFrame:
    """Отмены подписок по каналу привлечения с start по end включительно: channel, ended.

    Нужна только при всплеске отмен, чтобы показать, с каким каналом он связан.
    """
    if settings.source != "db":
        log.info("Каналы отмен есть только в базе, в снимке CSV их нет")
        return pd.DataFrame(columns=["channel", "ended"])
    table = _query(SQL_CANCELLATIONS_BY_CHANNEL, {"start": _midnight_utc(start),
                                                  "end": _midnight_utc(end + timedelta(days=1))})
    table["ended"] = table["ended"].astype(int)
    log.info("Отмены по каналам %s..%s: %d каналов", start, end, len(table))
    return table