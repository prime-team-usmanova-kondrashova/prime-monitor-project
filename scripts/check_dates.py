"""Прогон проверочных дат из раздела 4 задания.

Запуск:  uv run python scripts/check_dates.py 2026-03-02 2026-04-15 ...
Для каждой даты отчёта строит отчёт так же, как prime report --date,
и печатает таблицу в Markdown, которую можно вставить в README.
Ничего не сохраняет и не отправляет в Telegram.
"""

import sys
from datetime import date

from prime import report
from prime.config import load_settings
from prime.logging_setup import setup_logging


def _names(items: list[dict] | None, key: str, value=True) -> str:
    """Имена проверок или правил, у которых поле key равно value."""
    found = [i.get("name") or i.get("rule") for i in items or [] if i.get(key) == value]
    return ", ".join(found) or "—"


def describe(report_date: date) -> dict:
    """Что получилось на дату отчёта: данные, проверки, недели, аномалии."""
    try:
        row = report.build_day(report_date)
    except report.NoDataError as error:
        return {"date": report_date, "data": f"нет отчёта: {error}", "checks": "—",
                "weekly": "—", "fired": "—", "skipped": "—", "revenue": "—"}
    weekly = row.get("weekly_quality_ok")
    revenue = row.get("revenue_day")
    return {
        "date": report_date,
        "data": "пропуск данных" if row.get("missing_data")
                else ("корректны" if row.get("quality_ok") else "проблема данных"),
        "checks": _names(row.get("checks"), "ok", False),
        "weekly": "—" if weekly is None else ("полные" if weekly else "неполные"),
        "fired": _names(row.get("anomalies"), "fired"),
        "skipped": _names(row.get("anomalies"), "evaluated", False),
        "revenue": "—" if revenue is None else f"{revenue:,.0f} ₽",
    }


def main() -> None:
    dates = [date.fromisoformat(arg) for arg in sys.argv[1:]]
    if not dates:
        sys.exit("Укажите даты отчёта: uv run python scripts/check_dates.py 2026-03-02 ...")
    setup_logging(load_settings().log_file)
    print("| Дата отчёта | Данные | Не прошли проверки | Две недели | Сработали правила "
          "| Правила не проверяли | Выручка за день |")
    print("|---|---|---|---|---|---|---|")
    for report_date in dates:
        r = describe(report_date)
        print(f"| {r['date']} | {r['data']} | {r['checks']} | {r['weekly']} | {r['fired']} "
              f"| {r['skipped']} | {r['revenue']} |")


if __name__ == "__main__":
    main()