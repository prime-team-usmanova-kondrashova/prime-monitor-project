import sqlite3
from datetime import date
from types import SimpleNamespace

from prime import backfill, storage


def test_backfill_saves_anomalies(tmp_path, monkeypatch):
    path = tmp_path / "prime.sqlite"
    settings = SimpleNamespace(storage_file=path)

    report_date = date(2026, 3, 2)

    row = {
        "report_date": "2026-03-02",
        "day": "2026-03-01",
        "anomalies": [
            {
                "rule": "revenue_deviation",
                "evaluated": True,
                "fired": True,
                "message": "Рост выручки",
            }
        ],
    }

    monkeypatch.setattr(backfill, "load_settings", lambda: settings)
    monkeypatch.setattr(backfill.report, "build_day", lambda _: row)

    for _ in range(2):
        result = backfill.run_backfill(report_date, report_date)
        assert result["done"] == [report_date]
        assert result["failed"] == []

    with sqlite3.connect(path) as conn:
        saved = conn.execute(
            "SELECT rule, evaluated, fired, notified FROM anomalies"
        ).fetchall()

    assert saved == [("revenue_deviation", 1, 1, 0)]
    assert storage.last_done(path) is None
