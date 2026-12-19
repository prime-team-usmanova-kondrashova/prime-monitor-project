"""Пересчёт периода: каждая дата отчёта с start по end включительно.

В отличие от replay:
* ничего не отправляет — только считает и сохраняет;
* не трогает отметку replay, поэтому не сбивает учебное время;
* ошибка одной даты не останавливает остальные.

Пригодится, когда поменяли формулу метрики и нужно пересчитать историю
для дашборда, или чтобы наполнить хранилище перед защитой.
"""

import logging
from datetime import date, timedelta

from prime import report, storage
from prime.config import load_settings

log = logging.getLogger(__name__)


# --- Пересчёт периода ----------------------------------------------------------

def run_backfill(start: date, end: date) -> dict:
    """Пересчитать даты отчёта start..end. Возвращает итоги по датам."""
    if end < start:
        raise ValueError(f"Конец периода {end} раньше начала {start}")

    settings = load_settings()
    done, no_data, failed = [], [], []

    report_date = start
    while report_date <= end:
        try:
            row = report.build_day(report_date)
            storage.save_day(
                settings.storage_file,
                row,
                checks=row.get("checks"),
                anomalies=row.get("anomalies"),
            )
            done.append(report_date)
            log.info("backfill: %s сохранён", report_date)
        except report.NoDataError as error:
            no_data.append(report_date)
            log.info("backfill: %s пропущен — %s", report_date, error)
        except Exception as error:
            failed.append((report_date, error))
            log.exception("backfill: %s упал", report_date)
        report_date += timedelta(days=1)

    log.info("backfill %s..%s: сохранено %d, без данных %d, с ошибкой %d",
             start, end, len(done), len(no_data), len(failed))
    return {"done": done, "no_data": no_data, "failed": failed}