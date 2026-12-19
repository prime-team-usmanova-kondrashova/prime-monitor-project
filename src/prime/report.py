
"""Формирование ежедневного отчета ПРАЙМ"""

import logging
from datetime import date, timedelta

from prime import anomalies, checks, data, external, factors, metrics
from prime.config import load_settings

log = logging.getLogger(__name__)


class NoDataError(Exception):
    """За нужный день в базе нет данных"""


class HistoryEndedError(NoDataError):
    """Дата отчёта находится после конца учебной истории."""


def missing_day(report_date: date, day: date) -> dict:
    """Сформировать отчёт о пропуске данных внутри истории."""
    return {
        "report_date": report_date.isoformat(),
        "day": day.isoformat(),
        "missing_data": True,
        "quality_ok": False,
        "weekly_quality_ok": False,
        "anomalies": anomalies.evaluate(None, day, data_ok=False),
        "checks": [{
            "name": "payments_exist",
            "ok": False,
            "value": 0,
            "threshold": "> 0",
            "message": f"За {day} нет платежей в источнике",
        }],
        "revenue_day": None,
        "revenue_7d": None,
        "avg_payment": None,
        "active_subscriptions": None,
        "new_subscriptions": None,
        "ended_subscriptions": None,
        "churn_rate": None,
    }


def build_day(report_date: date) -> dict:
    """Рассчитать показатели на дату отчета"""

    settings = load_settings()

    day = report_date - timedelta(days=1)

    if day > settings.history_end:
        raise HistoryEndedError(
            f"История закончилась {settings.history_end} (UTC)"
        )
    start = day - timedelta(days=6)
    previous_start = day - timedelta(days=13)

    #проверили наличие актуальных данных
    last_day = data.last_data_day(settings, report_date)

    if last_day is None or last_day < day:
        log.warning("За %s нет платежей в источнике", day)
        return missing_day(report_date, day)

    #загрузили данные
    payments = data.load_payments(settings, previous_start, day)

    subscriptions = data.load_subscriptions(
        settings,
        previous_start - timedelta(days=1),
        report_date)
    daily_counts = data.daily_payment_counts(
        settings,
        min(previous_start, day - timedelta(weeks=settings.quality_weeks)),
        day,
    )
    weekly_quality_ok = checks.weekly_quality_ok(daily_counts, day)
    weekly_quality_message = (
        checks.check_weekly_completeness(daily_counts, day)["message"]
        if not weekly_quality_ok else None
    )

    quality_checks = checks.run_checks(
        payments, subscriptions, day,
        daily_counts=daily_counts,
        duplicates=data.count_duplicate_payments(settings, day),
        check_duplicates=True)

    #ищем аномалии только на достоверных данных
    quality_ok = checks.all_passed(quality_checks)

    history = None
    if quality_ok:
        history = data.daily_history(
            settings,
            day - timedelta(weeks=anomalies.WEEKS),
            day,
        )
        history = history[history["payments"] > 0]

    anomaly_results = anomalies.evaluate(
        history, day, data_ok=quality_ok
    )
    #при всплеске отмен показываем, с какими каналами привлечения он связан
    if any(r["rule"] == "cancellations_spike" and r["fired"] for r in anomaly_results):
        anomaly_results = anomalies.add_cancellation_channels(
            anomaly_results,
            data.cancellations_by_channel(settings, day, day),
            data.cancellations_by_channel(
                settings, day - timedelta(weeks=anomalies.WEEKS), day - timedelta(days=1)),
        )

    #сравниваем две недели
    weeks = None
    factor_result = None

    if quality_ok and weekly_quality_ok:
        weeks = metrics.compare_weeks(payments, subscriptions, day)
        factor_result = factors.decompose_revenue(
            weeks["previous"], weeks["current"]
        )

    waterfall_path = None
    if factor_result is not None:
        waterfall_path = factors.save_waterfall(
            factor_result,
            settings.data_dir / f"factors-{report_date}.png"
        )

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
        "quality_ok": quality_ok,
        "weekly_quality_ok": weekly_quality_ok,
        "weekly_quality_message": weekly_quality_message,
        "anomalies": anomaly_results,
        "checks": quality_checks,
        "weekly_metrics": weeks,
        "revenue_factors": factor_result,
        "waterfall_path": str(waterfall_path) if waterfall_path else None,
    }

    #записываем рассчитанные показатели в журнал
    log.info("Рассчитаны показатели за %s: %s", day, row)

    return row


def format_report(row: dict) -> str:
    """Показатели в текстовый отчет"""

    if row.get("missing_data"):
        message = row["checks"][0]["message"]
        return (
            f"ПРАЙМ — отчёт на {row['report_date']}\n"
            f"⚠ Качество данных: {message}.\n"
            "Бизнес-показатели за этот отчёт недоступны."
        )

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

    anomaly_lines = []
    results = row.get("anomalies", [])

    if results:
        alerts = [item for item in results if item["fired"]]

        anomaly_lines = ["", "Бизнес-аномалии:"]

        if not row.get("quality_ok"):
            anomaly_lines.append(
                "Проверка пропущена из-за качества данных."
            )
        elif alerts:
            for alert in alerts:
                anomaly_lines.append(f"⚠ {alert['message']}")
                anomaly_lines.append(
                    f"Рекомендация: {alert['hint']}"
                )
        elif all(item["evaluated"] for item in results):
            anomaly_lines.append("Аномалии не обнаружены.")

        skipped = sum(not item["evaluated"] for item in results)

        if skipped and row.get("quality_ok"):
            anomaly_lines.append(
                f"Пропущено правил из-за нехватки истории: {skipped}"
            )

    weekly_lines = []
    weeks = row.get("weekly_metrics")

    weekly_unreliable = (
        row.get("weekly_quality_ok") is False
        or row.get("quality_ok") is False
    )

    if weekly_unreliable:
        reason = row.get("weekly_quality_message") or (
            "Ежедневные проверки качества не пройдены"
        )
        weekly_lines = [
            "",
            f"⚠ Недельное сравнение и факторный анализ недостоверны: {reason}.",
            "Показатели за 7 дней могут быть неполными.",
        ]

    elif weeks:
        previous = weeks["previous"]
        current = weeks["current"]
        changes = weeks["changes"]

        weekly_lines = [
            "",
            "Сравнение с предыдущей неделей:",
            f"Выручка: {money(previous['revenue'])} → {money(current['revenue'])}",
            f"Изменение выручки: {money(changes['revenue'])}",
            f"Платежи: {previous['payment_count']} → {current['payment_count']}",
            f"Средний платёж: {money(previous['avg_payment'])} → {money(current['avg_payment'])}",
            f"Активные подписки: {previous['active_subscriptions']} → {current['active_subscriptions']}",
            f"Новые подписки: {previous['new_subscriptions']} → {current['new_subscriptions']}",
            f"Завершённые подписки: {previous['ended_subscriptions']} → {current['ended_subscriptions']}",
            f"Отток: {percent(previous['churn_rate'])} → {percent(current['churn_rate'])}",
        ]

        if changes["churn_rate"] is not None:
            weekly_lines.append(
                f"Изменение оттока: {changes['churn_rate'] * 100:+.2f} п. п."
            )

    factor_lines = []
    result = row.get("revenue_factors")

    if result is not None and not weekly_unreliable:
        effects = result["effects"]
        factor_lines = [
            "",
            "Факторный анализ выручки:",
            f"Вклад активных подписок: {effects['subscriptions']:+,.2f} ₽",
            f"Вклад частоты платежей: {effects['frequency']:+,.2f} ₽",
            f"Вклад среднего платежа: {effects['avg_payment']:+,.2f} ₽",
            f"Общее изменение: {result['change']:+,.2f} ₽",
            f"Каскадная диаграмма: {row.get('waterfall_path')}",
        ]
    elif weeks and not weekly_unreliable:
        factor_lines = [
            "",
            "Факторный анализ: недостаточно данных для разложения",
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
        *weekly_lines,
        *factor_lines,
        *anomaly_lines,
        "",
        f"Курс USD: {money(row['USD'])}",
        f"Курс EUR: {money(row['EUR'])}",
        f"Праздник: {holiday}",
        *(["⚠ Внешние данные получить не удалось"] if external_failed else [])])
