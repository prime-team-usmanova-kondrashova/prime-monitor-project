
"""Сохранение результатов мониторинга"""

import json
import os
from datetime import date
from pathlib import Path

import pandas as pd


def write_atomic(path: Path, text: str) -> None:
    """Безопасная запись файла"""

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def save_day(path: Path, row: dict) -> None:
    """Сохранение показателей без дубликатов"""

    table = pd.DataFrame([row])

    if path.exists():
        old = pd.read_csv(path)
        table = pd.concat([
            old[old["report_date"] != row["report_date"]],
            table])

    write_atomic(
        path,
        table.sort_values("report_date").to_csv(index=False))


def last_done(path: Path) -> date | None:
    """Получение последней обработанной даты"""

    if not path.exists():
        return None

    state = json.loads(path.read_text(encoding="utf-8"))
    return date.fromisoformat(state["last_done"])


def mark_done(path: Path, report_date: date) -> None:
    """Сохранение обработанной даты"""

    state = {"last_done": report_date.isoformat()}
    write_atomic(path, json.dumps(state))

