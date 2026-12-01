
"""Командная строка для запуска мониторинга ПРАЙМ"""

import argparse
import logging
import sys
from datetime import date, timedelta

import pandas as pd

from prime import report, replay, results
from prime.config import load_settings
from prime.logging_setup import setup_logging

log = logging.getLogger("prime")


def show_status(settings) -> None:
    """Последняя обработанная дата и следующая дата отчета"""

    previous = results.last_done(settings.state_file)

    if previous is None:
        next_date = settings.replay_start
    else:
        next_date = previous + timedelta(days=1)

    print(f"Последняя обработанная дата: {previous or 'еще не было'}")
    print(f"Следующая дата отчета: {next_date}")


def show_results(settings, last: int) -> None:
    """Просмотр сохраненных результатов"""

    path = settings.out_dir / "daily.csv"

    if not path.exists():
        print("Результатов пока нет: запустите prime replay")
        return

    table = pd.read_csv(path).tail(last)

    columns = [
        "report_date",
        "revenue_day",
        "revenue_7d",
        "new_subscriptions",
        "active_subscriptions",
        "churn_rate"]

    print(table[columns].to_string(index=False))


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

