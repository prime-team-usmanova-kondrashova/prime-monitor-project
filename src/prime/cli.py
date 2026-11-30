
"""Командная строка для запуска мониторинга ПРАЙМ"""

import argparse
from datetime import date

from prime import report, replay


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

    if args.command == "report":
        print(report.format_report(report.build_day(args.date)))

    elif args.command == "replay":
        row = replay.run_replay(fail=args.fail)
        print(report.format_report(row))

