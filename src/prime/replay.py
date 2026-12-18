
"""Последовательное проигрывание истории"""

import logging
from datetime import timedelta

from prime import report, storage
from prime.config import load_settings

log = logging.getLogger(__name__)


def run_replay(fail: bool = False) -> dict:
    settings = load_settings()

    #получаем предыдущую дату
    previous = storage.last_done(settings.storage_file)

    #определяем следующую дату
    if previous is None:
        report_date = settings.replay_start
    else:
        report_date = previous + timedelta(days=1)

    log.info("Начинаем обработку даты: %s", report_date)

    #формируем отчет
    row = report.build_day(report_date)


    #сохраняем строку и отметку о дне одной транзакцией:
    #при сбое (в том числе учебном) не запишется ни то, ни другое
    storage.save_day(
        settings.storage_file,
        row,
        mark_done=True,
        fail=fail,
        checks=row.get("checks"),
        anomalies=row.get("anomalies"),
    )
    log.info("Дата %s сохранена и отмечена как обработанная", report_date)

    return row
