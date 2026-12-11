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


# --- Пороги --------------------------------------------------------------------

# доля неуспешных платежей, выше которой считаем выгрузку подозрительной.
# На учебной базе обычная доля около 4,5 %: март 2025 — 4,0–5,4 %,
# август 2026 — 4,0–4,9 %. Порог в полтора раза выше самого высокого
# обычного дня: колебания тревог не дают, технический сбой ловится.
MAX_FAILED_SHARE = 0.08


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
                       max_share: float = MAX_FAILED_SHARE) -> dict:
    """Доля неуспешных платежей за день не выше порога."""
    start, end = _day_bounds(day)
    statuses = payments.loc[(payments["paid_at"] >= start) & (payments["paid_at"] < end), "status"]
    share = float((statuses != "success").mean()) if len(statuses) else 0.0
    return _result(
        "failed_share", share <= max_share, round(share, 4), max_share,
        f"Доля неуспешных платежей: {share:.1%}" if share <= max_share
        else f"Доля неуспешных платежей {share:.1%} выше нормы {max_share:.0%}")


# --- Подписки ------------------------------------------------------------------

def check_subscription_dates(subscriptions: pd.DataFrame) -> dict:
    """Ни одна подписка не заканчивается раньше, чем началась."""
    ended = subscriptions["ended_at"]
    bad = int((ended.notna() & (ended < subscriptions["started_at"])).sum())
    return _result(
        "subscription_dates", bad == 0, bad, "0",
        "Даты подписок корректны" if bad == 0
        else f"Подписок, закончившихся раньше начала: {bad}")


# --- Все проверки --------------------------------------------------------------

def run_checks(payments: pd.DataFrame, subscriptions: pd.DataFrame, day: date) -> list[dict]:
    """Запустить все проверки за день."""
    return [
        check_payments_exist(payments, day),
        check_positive_amounts(payments, day),
        check_failed_share(payments, day),
        check_subscription_dates(subscriptions),
    ]


def all_passed(results: list[dict]) -> bool:
    """Прошли ли все проверки."""
    return all(r["ok"] for r in results)