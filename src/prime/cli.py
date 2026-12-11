
"""Командная строка для запуска мониторинга ПРАЙМ"""

import argparse
import logging
import sys
from datetime import date, timedelta


from prime import backfill, report, replay, storage
from prime.config import load_settings
from prime.logging_setup import setup_logging

log = logging.getLogger("prime")


def show_status(settings) -> None:
    """Последняя обработанная дата и следующая дата отчета"""

    previous = storage.last_done(settings.storage_file)

    if previous is None:
        next_date = settings.replay_start
    else:
        next_date = previous + timedelta(days=1)

    print(f"Последняя обработанная дата: {previous or 'еще не было'}")
    print(f"Следующая дата отчета: {next_date}")


def show_results(settings, last: int) -> None:
    """Просмотр сохраненных результатов"""

    table = storage.load_daily(settings.storage_file)

    if table.empty:
        print("Результатов пока нет: запустите prime replay или prime backfill")
        return

    table = table.tail(last)

    columns = [
        "report_date",
        "revenue_day",
        "revenue_7d",
        "new_subscriptions",
        "active_subscriptions",
        "churn_rate"]

    print(table[[c for c in columns if c in table.columns]].to_string(index=False))


def run_backfill(start: date, end: date) -> None:
    """Пересчитать период и коротко сообщить итог"""

    result = backfill.run_backfill(start, end)

    print(f"Сохранено дат: {len(result['done'])}")

    if result["no_data"]:
        print(f"Без данных: {len(result['no_data'])} "
              f"(с {result['no_data'][0]} по {result['no_data'][-1]})")

    for report_date, error in result["failed"]:
        print(f"Ошибка {report_date}: {error}")

    #если хоть одна дата упала — код выхода 1, чтобы это заметило расписание
    if result["failed"]:
        raise RuntimeError(f"backfill: {len(result['failed'])} дат с ошибкой")


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="prime",
        description="Мониторинг подписки ПРАЙМ")

    commands = parser.add_subparsers(
        dest="command",
        required=True)

    report_cmd = commands.add_parser(
        "report",
        help="Отчет за одну дату")

    report_cmd.add_argument(
        "--date",
        type=date.fromisoformat,
        required=True,
        help="Дата отчета, ГГГГ-ММ-ДД")

    replay_cmd = commands.add_parser(
        "replay",
        help="Отчет за следующий день")

    replay_cmd.add_argument(
        "--fail",
        action="store_true",
        help="Имитация сбоя")

    backfill_cmd = commands.add_parser(
        "backfill",
        help="Пересчитать период без отправки")

    backfill_cmd.add_argument(
        "--start",
        type=date.fromisoformat,
        required=True,
        help="Первая дата отчета, ГГГГ-ММ-ДД")

    backfill_cmd.add_argument(
        "--end",
        type=date.fromisoformat,
        required=True,
        help="Последняя дата отчета, ГГГГ-ММ-ДД")

    commands.add_parser(
        "status",
        help="Последняя обработанная и следующая дата")

    show_cmd = commands.add_parser(
        "show",
        help="Сохраненные результаты")

    show_cmd.add_argument(
        "--last",
        type=int,
        default=7,
        help="Количество последних дат")

    args = parser.parse_args()

    #подключаем настройки и журнал
    settings = load_settings()
    setup_logging(settings.log_file)

    log.info("Запуск команды: %s", args.command)

    #выполняем команду и обрабатываем ошибки
    try:
        if args.command == "report":
            print(report.format_report(report.build_day(args.date)))

        elif args.command == "replay":
            row = replay.run_replay(fail=args.fail)
            print(report.format_report(row))

        elif args.command == "backfill":
            run_backfill(args.start, args.end)
            
        elif args.command == "status":
            show_status(settings)

        elif args.command == "show":
            show_results(settings, args.last)

        log.info("Запуск успешно завершен")

    #обрабатываем отсутствие данных
    except report.NoDataError as error:
        log.info("Данных нет: %s", error)
        print(f"{error}. Обрабатывать пока нечего.")

    except Exception:
        log.exception("Ошибка при выполнении команды")
        sys.exit(1)

