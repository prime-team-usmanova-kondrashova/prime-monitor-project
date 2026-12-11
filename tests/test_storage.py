"""Хранилище: без базы ПРАЙМ и без интернета."""

from datetime import date

import pytest

from prime import storage


def row(report_date: str, revenue: float = 100.0) -> dict:
    return {"report_date": report_date, "revenue_day": revenue}


def test_same_day_twice_keeps_one_row(tmp_path):
    db = tmp_path / "prime.sqlite"
    storage.save_day(db, row("2026-08-24", 100.0))
    storage.save_day(db, row("2026-08-24", 250.0))
    table = storage.load_daily(db)
    assert len(table) == 1
    assert table.loc[0, "revenue_day"] == 250.0


def test_mark_done_moves_replay_forward(tmp_path):
    db = tmp_path / "prime.sqlite"
    assert storage.last_done(db) is None
    storage.save_day(db, row("2026-08-24"), mark_done=True)
    assert storage.last_done(db) == date(2026, 8, 24)


def test_failure_mid_day_leaves_nothing(tmp_path):
    db = tmp_path / "prime.sqlite"
    storage.save_day(db, row("2026-08-24"), mark_done=True)
    with pytest.raises(RuntimeError):
        storage.save_day(db, row("2026-08-25"), mark_done=True, fail=True)
    # ни строки за 25-е, ни сдвинутой отметки: следующий replay повторит 25-е
    assert list(storage.load_daily(db)["report_date"]) == ["2026-08-24"]
    assert storage.last_done(db) == date(2026, 8, 24)