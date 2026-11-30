
"""Командная строка для запуска мониторинга ПРАЙМ"""

import argparse
from datetime import date

from prime import report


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

    args = parser.parse_args()

    if args.command == "report":
        print(report.format_report(report.build_day(args.date)))

