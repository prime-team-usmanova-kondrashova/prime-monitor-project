"""Хранилище: без базы ПРАЙМ и без интернета."""

from datetime import date

import pytest

from prime import backfill, config, external, report, storage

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


def test_backfill_skips_days_without_data_and_keeps_replay(tmp_path, monkeypatch):
    db = tmp_path / "prime.sqlite"
    monkeypatch.setattr(backfill, "load_settings",
                        lambda: type("S", (), {"storage_file": db})())

    def fake_build_day(report_date):
        if report_date >= date(2026, 8, 31):
            raise report.NoDataError(f"Нет данных за {report_date}")
        return row(report_date.isoformat())

    monkeypatch.setattr(report, "build_day", fake_build_day)
    result = backfill.run_backfill(date(2026, 8, 29), date(2026, 9, 1))

    assert result["done"] == [date(2026, 8, 29), date(2026, 8, 30)]
    assert result["no_data"] == [date(2026, 8, 31), date(2026, 9, 1)]
    assert len(storage.load_daily(db)) == 2
    assert storage.last_done(db) is None  # backfill не трогает учебное время


def test_backfill_with_only_open_subscriptions(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("PRIME_SOURCE", "csv")
    monkeypatch.setenv("PRIME_DATA_DIR", "data")
    monkeypatch.setattr(external, "cbr_rates", lambda day, settings: {})
    monkeypatch.setattr(external, "holiday", lambda day, settings: None)

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "payments.csv").write_text(
        "paid_at,status,amount\n2026-07-31T12:00:00Z,success,100.0\n",
        encoding="utf-8", )
    (data_dir / "subscriptions.csv").write_text(
        "started_at,ended_at\n2026-07-31T10:00:00Z,\n",
        encoding="utf-8", )

    report_date = date(2026, 8, 1)
    result = backfill.run_backfill(report_date, report_date)

    assert result == {"done": [report_date], "no_data": [], "failed": []}
    table = storage.load_daily(data_dir / "prime.sqlite")
    assert table.loc[0, "active_subscriptions"] == 1
    assert table.loc[0, "ended_subscriptions"] == 0
