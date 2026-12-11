"""Локальное хранилище результатов: SQLite в data/prime.sqlite.

Зачем отдельный файл базы, а не CSV:
* запись дня и отметка «день обработан» делаются одной транзакцией —
  либо записалось всё, либо ничего, половины не бывает;
* повторный расчёт того же дня заменяет строку, а не добавляет вторую
  (report_date — первичный ключ);
* дашборд и просмотр читают отсюда и не трогают учебную базу.

Строка отчёта хранится целиком в JSON: новая метрика в report.py
не требует менять таблицу.
"""

import json
import sqlite3
from contextlib import closing
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd


# --- Таблицы -------------------------------------------------------------------
# daily — одна строка на дату отчёта, state — отметка replay

SCHEMA = """
create table if not exists daily (
    report_date text primary key,   -- дата отчёта, ГГГГ-ММ-ДД
    data        text not null,      -- строка отчёта из report.build_day, JSON
    computed_at text not null       -- когда посчитано, UTC
);
create table if not exists state (
    key   text primary key,
    value text not null
);
create table if not exists checks (
    report_date text not null,      -- дата отчёта, ГГГГ-ММ-ДД
    name        text not null,      -- имя проверки
    ok          integer not null,   -- 1 прошла, 0 нет
    value       text,               -- фактическое значение, JSON
    threshold   text,               -- порог, JSON
    message     text not null,      -- текст для отчёта
    primary key (report_date, name)
);
"""

REPLAY_KEY = "replay_last_done"


# --- Подключение ---------------------------------------------------------------

def connect(path: Path) -> sqlite3.Connection:
    """Открыть базу и создать таблицы, если их ещё нет."""
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA)
    return conn


# --- Запись дня ----------------------------------------------------------------

def save_day(path: Path, row: dict, mark_done: bool = False, fail: bool = False,
             checks: list[dict] | None = None) -> None:
    """Записать строку отчёта. Строка за ту же дату отчёта заменяется.

    mark_done=True — в той же транзакции запомнить дату как обработанную (для replay).
    fail=True — учебный сбой после записи строки, но до конца транзакции:
    откат уберёт и строку, и отметку.
    checks — результаты проверок качества из checks.run_checks; пишутся
    в той же транзакции и заменяют прежние результаты за эту дату.
    """
    with closing(connect(path)) as conn:
        with conn:  # транзакция: выход без ошибки → commit, с ошибкой → rollback
            conn.execute(
                "insert or replace into daily (report_date, data, computed_at) values (?, ?, ?)",
                (row["report_date"], json.dumps(row, ensure_ascii=False),
                 datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
            if checks is not None:
                _write_checks(conn, row["report_date"], checks)
            if fail:
                raise RuntimeError("Учебный сбой: строка записана, транзакция не завершена")
            if mark_done:
                conn.execute(
                    "insert or replace into state (key, value) values (?, ?)",
                    (REPLAY_KEY, row["report_date"]),
                )


def _write_checks(conn: sqlite3.Connection, report_date: str, checks: list[dict]) -> None:
    """Заменить результаты проверок за дату отчёта (внутри уже открытой транзакции)."""
    conn.execute("delete from checks where report_date = ?", (report_date,))
    conn.executemany(
        "insert into checks (report_date, name, ok, value, threshold, message) "
        "values (?, ?, ?, ?, ?, ?)",
        [(report_date, c["name"], int(c["ok"]),
          json.dumps(c["value"], ensure_ascii=False),
          json.dumps(c["threshold"], ensure_ascii=False),
          c["message"]) for c in checks],
    )
# --- Чтение --------------------------------------------------------------------

def last_done(path: Path) -> date | None:
    """Последняя дата отчёта, обработанная replay. None — ещё ничего не было."""
    if not path.exists():
        return None
    with closing(connect(path)) as conn:
        found = conn.execute("select value from state where key = ?", (REPLAY_KEY,)).fetchone()
    return date.fromisoformat(found[0]) if found else None


def load_daily(path: Path) -> pd.DataFrame:
    """Все сохранённые строки отчёта, по возрастанию даты."""
    if not path.exists():
        return pd.DataFrame()
    with closing(connect(path)) as conn:
        stored = conn.execute("select data from daily order by report_date").fetchall()
    return pd.DataFrame([json.loads(data) for (data,) in stored])


def load_checks(path: Path) -> pd.DataFrame:
    """История проверок качества: строка на проверку за дату отчёта."""
    if not path.exists():
        return pd.DataFrame()
    with closing(connect(path)) as conn:
        table = pd.read_sql(
            "select report_date, name, ok, value, threshold, message "
            "from checks order by report_date, name", conn)
    table["ok"] = table["ok"].astype(bool)
    table["value"] = table["value"].map(json.loads)
    table["threshold"] = table["threshold"].map(json.loads)
    return table