

"""Командная строка для запуска мониторинга ПРАЙМ"""

import argparse
import logging
import sys
from datetime import date

from prime import report, replay
from prime.config import load_settings
from prime.logging_setup import setup_logging

log = logging.getLogger("prime")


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

        log.info("Запуск успешно завершен")

    except Exception:
        log.exception("Ошибка при выполнении команды")
        sys.exit(1)

