
"""Последовательное проигрывание истории"""

from datetime import timedelta

from prime import report, results
from prime.config import load_settings


def run_replay(fail: bool = False) -> dict:
    settings = load_settings()

    #получаем предыдущую дату
    previous = results.last_done(settings.state_file)

    #определяем следующую дату
    if previous is None:
        report_date = settings.replay_start
    else:
        report_date = previous + timedelta(days=1)

    #формируем отчет
    row = report.build_day(report_date)

    #сохраняем результаты
    results.save_day(settings.out_dir / "daily.csv", row)

    #имитируем сбой
    if fail:
        raise RuntimeError("Учебный сбой")

    #запоминаем обработанную дату
    results.mark_done(settings.state_file, report_date)

    return row

