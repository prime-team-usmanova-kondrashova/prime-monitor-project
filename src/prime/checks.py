"""Проверки качества данных перед расчётом метрик.

Каждая проверка возвращает словарь одного вида:
    name      — короткое имя проверки
    ok        — прошла ли
    value     — что получилось на самом деле
    threshold — с чем сравнивали
    message   — понятный текст для отчёта и журнала

Если проверка не прошла, это проблема данных, а не бизнеса: отчёт должен
сообщить о ней, а не делать выводы о падении выручки.
"""

from datetime import date, timedelta

import pandas as pd


from prime.config import (
    DEFAULT_MAX_FAILED_SHARE,
    DEFAULT_MIN_VOLUME_RATIO,
    DEFAULT_QUALITY_WEEKS,
    Settings,
    load_settings,
)


# Пороги и их обоснование — в config.py; значения можно поменять в .env.

# --- Вспомогательные функции ---------------------------------------------------

def _day_bounds(day: date) -> tuple[pd.Timestamp, pd.Timestamp]:
    """Начало и конец дня в UTC. Сравниваем метки времени, а не .dt.date:
    так не падает, даже если колонка целиком пустая."""
    start = pd.Timestamp(day, tz="UTC")
    return start, start + timedelta(days=1)


def _result(name: str, ok: bool, value, threshold, message: str) -> dict:
    """Результат проверки в одном формате для всех проверок."""
    return {"name": name, "ok": bool(ok), "value": value,
            "threshold": threshold, "message": message}


# --- Платежи -------------------------------------------------------------------

def check_payments_exist(payments: pd.DataFrame, day: date) -> dict:
    """За день есть хотя бы один платёж."""
    start, end = _day_bounds(day)
    count = int(((payments["paid_at"] >= start) & (payments["paid_at"] < end)).sum())
    return _result(
        "payments_exist", count > 0, count, "> 0",
        f"Платежей за {day}: {count}" if count else f"За {day} нет ни одного платежа: данные не загрузились")


def check_positive_amounts(payments: pd.DataFrame, day: date) -> dict:
    """У успешных платежей за день нет нулевых и отрицательных сумм."""
    start, end = _day_bounds(day)
    in_day = (payments["paid_at"] >= start) & (payments["paid_at"] < end)
    bad = int((in_day & (payments["status"] == "success") & (payments["amount"] <= 0)).sum())
    return _result(
        "positive_amounts", bad == 0, bad, "0",
        "Суммы успешных платежей корректны" if bad == 0
        else f"Успешных платежей с суммой ≤ 0: {bad}")


def check_failed_share(payments: pd.DataFrame, day: date,
                       max_share: float = DEFAULT_MAX_FAILED_SHARE) -> dict:
    """Доля неуспешных платежей за день не выше порога."""
    start, end = _day_bounds(day)
    statuses = payments.loc[(payments["paid_at"] >= start) & (payments["paid_at"] < end), "status"]
    share = float((statuses != "success").mean()) if len(statuses) else 0.0
    return _result(
        "failed_share", share <= max_share, round(share, 4), max_share,
        f"Доля неуспешных платежей: {share:.1%}" if share <= max_share
        else f"Доля неуспешных платежей {share:.1%} выше нормы {max_share:.0%}")


def check_no_duplicate_payments(duplicates: int | None) -> dict:
    """За день нет повторяющихся платежей. None — проверить нельзя."""
    if duplicates is None:
        return _result("no_duplicate_payments", True, None, "0",
                       "Дубли платежей не проверены: в данных нет payment_id")
    return _result(
        "no_duplicate_payments", duplicates == 0, duplicates, "0",
        "Дублей платежей нет" if duplicates == 0
        else f"Повторяющихся платежей: {duplicates} — выручка может быть завышена")


def check_payment_volume(daily_counts: pd.DataFrame, day: date,
                         min_ratio: float = DEFAULT_MIN_VOLUME_RATIO,
                         weeks: int = DEFAULT_QUALITY_WEEKS) -> dict:
    """Платежей за день не меньше min_ratio от медианы того же дня недели.

    daily_counts — таблица day, payments (data.daily_payment_counts).
    Сравниваем вторник со вторниками: у будней и выходных разный уровень.
    """
    counts = dict(zip(daily_counts["day"], daily_counts["payments"]))
    today = int(counts.get(day, 0))
    history = [counts[d] for d in (day - timedelta(weeks=k) for k in range(1, weeks + 1))
               if d in counts]
    if len(history) < 2:
        return _result("payment_volume", True, today, None,
                       f"Мало истории для сравнения ({len(history)} нед.), проверка пропущена")
    typical = float(pd.Series(history).median())
    ratio = today / typical if typical else 0.0
    return _result(
        "payment_volume", ratio >= min_ratio, round(ratio, 3), min_ratio,
        f"Платежей {today}, обычно в этот день недели {typical:.0f} ({ratio:.0%})" if ratio >= min_ratio
        else f"Платежей {today} — это {ratio:.0%} от обычных {typical:.0f}: похоже на неполную выгрузку")


# --- Подписки ------------------------------------------------------------------

def check_subscription_dates(subscriptions: pd.DataFrame) -> dict:
    """Ни одна подписка не заканчивается раньше, чем началась."""
    ended = subscriptions["ended_at"]
    bad = int((ended.notna() & (ended < subscriptions["started_at"])).sum())
    return _result(
        "subscription_dates", bad == 0, bad, "0",
        "Даты подписок корректны" if bad == 0
        else f"Подписок, закончившихся раньше начала: {bad}")


# --- Полнота двух недель для сравнения неделя к неделе ---------------------------

WEEKLY_DAYS = 14   # текущая и предыдущая неделя: столько дней берёт compare_weeks


def check_weekly_completeness(daily_counts: pd.DataFrame, day: date,
                              days: int = WEEKLY_DAYS) -> dict:
    """За каждый из последних days дней (по day включительно) есть платежи.

    daily_counts — таблица day, payments (data.daily_payment_counts).
    Если хотя бы одного дня нет, выручка недели занижена и сравнение
    неделя к неделе покажет падение, которого не было.
    """
    present = {d for d, n in zip(daily_counts["day"], daily_counts["payments"]) if n > 0}
    window = [day - timedelta(days=k) for k in range(days - 1, -1, -1)]
    missing = [d for d in window if d not in present]
    if not missing:
        return _result("weekly_completeness", True, 0, "0",
                       f"Данные за {days} дней ({window[0]}..{day}) полные")
    shown = ", ".join(str(d) for d in missing[:5]) + (" и др." if len(missing) > 5 else "")
    return _result("weekly_completeness", False, len(missing), "0",
                   f"Нет данных за {len(missing)} дн. из {days}: {shown}. "
                   "Сравнение неделя к неделе недостоверно")


def weekly_quality_ok(daily_counts: pd.DataFrame, day: date,
                      days: int = WEEKLY_DAYS) -> bool:
    """Можно ли доверять сравнению неделя к неделе и факторному анализу."""
    return check_weekly_completeness(daily_counts, day, days)["ok"]
    

# --- Все проверки --------------------------------------------------------------

def run_checks(payments: pd.DataFrame, subscriptions: pd.DataFrame, day: date,
               daily_counts: pd.DataFrame | None = None,
               duplicates: int | None = None,
               check_duplicates: bool = False,
               settings: Settings | None = None) -> list[dict]:
    """Запустить все проверки за день.

    daily_counts — для проверки объёма; без неё она не запускается.
    check_duplicates=True — добавить проверку дублей (duplicates может быть
    None, если в данных нет payment_id: тогда проверка помечается пропущенной).
    settings — откуда брать пороги; по умолчанию из .env через load_settings().
    """
    settings = settings or load_settings()
    results = [
        check_payments_exist(payments, day),
        check_positive_amounts(payments, day),
        check_failed_share(payments, day, settings.max_failed_share),
        check_subscription_dates(subscriptions),
    ]
    if check_duplicates:
        results.append(check_no_duplicate_payments(duplicates))
    if daily_counts is not None:
        results.append(check_payment_volume(
            daily_counts, day, settings.min_volume_ratio, settings.quality_weeks))
    return results

def all_passed(results: list[dict]) -> bool:
    """Прошли ли все проверки."""
    return all(r["ok"] for r in results)