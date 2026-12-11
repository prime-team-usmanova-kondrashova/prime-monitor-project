
"""Формирование ежедневного отчета ПРАЙМ"""

import logging
from datetime import date, timedelta

from prime import checks, data, external, metrics
from prime.config import load_settings

log = logging.getLogger(__name__)


class NoDataError(Exception):
    """За нужный день в базе нет данных"""


def build_day(report_date: date) -> dict:
    """Рассчитать показатели на дату отчета"""

    settings = load_settings()

    day = report_date - timedelta(days=1)
    start = day - timedelta(days=6)

    #проверили наличие актуальных данных
    last_day = data.last_data_day(settings, report_date)

    if last_day is None or last_day < day:
        raise NoDataError(f"Нет данных за {day}")

    #загрузили данные
    payments = data.load_payments(settings, start, day)

    subscriptions = data.load_subscriptions(
        settings,
        start - timedelta(days=1),
        report_date)
    quality_checks = checks.run_checks(payments, subscriptions, day)

    #получили внешние данные
    rates = external.cbr_rates(day, settings)
    holiday = external.holiday(day, settings)

    #собираем показатели
    row = {
        "report_date": report_date.isoformat(),
        "day": day.isoformat(),
        "revenue_day": metrics.revenue(payments, day, day),
        "revenue_7d": metrics.revenue(payments, start, day),
        "avg_payment": metrics.avg_payment(payments, day, day),
        "new_subscriptions": metrics.new_subscriptions(
            subscriptions, day),
        "active_subscriptions": metrics.active_subscriptions(
            subscriptions, day),
        "ended_subscriptions": metrics.ended_subscriptions(
            subscriptions, day, day),
        "churn_rate": metrics.churn_rate(
            subscriptions, start, day),
        "USD": rates.get("USD") if rates else None,
        "EUR": rates.get("EUR") if rates else None,
        "holiday": holiday or None,
        "holidays_ok": holiday is not False,
        "quality_ok": checks.all_passed(quality_checks),
        "checks": quality_checks,
    }

    #записываем рассчитанные показатели в журнал
    log.info("Рассчитаны показатели за %s: %s", day, row)

    return row


def format_report(row: dict) -> str:
    """Показатели в текстовый отчет"""

    def money(value):
        return f"{value:,.2f} ₽" if value is not None else "Нет данных"

    def percent(value):
        return f"{value:.2%}" if value is not None else "Нет данных"

    #проверяем доступность источника праздников
    if not row["holidays_ok"]:
        holiday = "Источник недоступен"
    else:
        holiday = row["holiday"] or "Нет праздника"

    #проверяем доступность внешних данных
    external_failed = (
        row["USD"] is None
        or row["EUR"] is None
        or not row["holidays_ok"])

    quality_messages = [
        f"Проверка качества: {check['message']}"
        for check in row.get("checks", [])
        if not check["ok"]
    ]

    return "\n".join([
        f"ПРАЙМ — отчёт на {row['report_date']}",
        f"Данные за {row['day']}, UTC",
        *(["Качество данных: показатели требуют проверки", *quality_messages]
          if quality_messages else []),
        "",
        f"Выручка за день: {money(row['revenue_day'])}",
        f"Выручка за 7 дней: {money(row['revenue_7d'])}",
        f"Средний платёж: {money(row['avg_payment'])}",
        f"Новые подписки: {row['new_subscriptions']}",
        f"Активные подписки: {row['active_subscriptions']}",
        f"Завершённые подписки: {row['ended_subscriptions']}",
        f"Отток за 7 дней: {percent(row['churn_rate'])}",
        "",
        f"Курс USD: {money(row['USD'])}",
        f"Курс EUR: {money(row['EUR'])}",
        f"Праздник: {holiday}",
        *(["⚠ Внешние данные получить не удалось"] if external_failed else [])])
