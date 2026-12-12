
"""Тесты последовательного проигрывания истории"""

from datetime import date
from types import SimpleNamespace

import pytest

from prime import replay, report, storage


def test_replay_next_day(tmp_path, monkeypatch):
    """Проверяем последовательную обработку дат"""

    settings = SimpleNamespace(
        storage_file=tmp_path / "prime.sqlite",
        replay_start=date(2026, 8, 20))

    monkeypatch.setattr(replay, "load_settings", lambda: settings)

    monkeypatch.setattr(
        report,
        "build_day",
        lambda day: {"report_date": day.isoformat()})

    first = replay.run_replay()
    second = replay.run_replay()

    assert first["report_date"] == "2026-08-20"
    assert second["report_date"] == "2026-08-21"
    assert storage.last_done(settings.storage_file) == date(2026, 8, 21)


def test_replay_after_failure(tmp_path, monkeypatch):
    """Проверяем восстановление после сбоя"""

    settings = SimpleNamespace(
        storage_file=tmp_path / "prime.sqlite",
        replay_start=date(2026, 8, 20))

    monkeypatch.setattr(replay, "load_settings", lambda: settings)

    monkeypatch.setattr(
        report,
        "build_day",
        lambda day: {"report_date": day.isoformat()})

    replay.run_replay()

    with pytest.raises(RuntimeError):
        replay.run_replay(fail=True)

    assert storage.last_done(settings.storage_file) == date(2026, 8, 20)

    row = replay.run_replay()

    assert row["report_date"] == "2026-08-21"

    table = storage.load_daily(settings.storage_file)

    assert len(table) == 2
    assert table["report_date"].is_unique
    assert storage.last_done(settings.storage_file) == date(2026, 8, 21)


def test_replay_no_data(tmp_path, monkeypatch):
    """Проверяем сохранение даты при отсутствии данных"""

    settings = SimpleNamespace(
        storage_file=tmp_path / "prime.sqlite",
        replay_start=date(2026, 8, 20))

    monkeypatch.setattr(replay, "load_settings", lambda: settings)

    def no_data(day):
        raise report.NoDataError("Нет данных")

    monkeypatch.setattr(report, "build_day", no_data)

    with pytest.raises(report.NoDataError):
        replay.run_replay()

    assert storage.last_done(settings.storage_file) is None
    assert storage.load_daily(settings.storage_file).empty


def test_replay_advances_over_missing_days(tmp_path, monkeypatch):
    settings = SimpleNamespace(
        storage_file=tmp_path / "prime.sqlite",
        replay_start=date(2026, 4, 15),
        history_end=date(2026, 8, 30),
    )
    monkeypatch.setattr(replay, "load_settings", lambda: settings)
    monkeypatch.setattr(report, "load_settings", lambda: settings)
    monkeypatch.setattr(report.data, "last_data_day", lambda *_: date(2026, 4, 13))

    first = replay.run_replay()
    second = replay.run_replay()

    assert first["report_date"] == "2026-04-15"
    assert first["revenue_day"] is None
    assert "нет платежей" in report.format_report(first)
    assert second["report_date"] == "2026-04-16"
    assert storage.last_done(settings.storage_file) == date(2026, 4, 16)

    history = storage.load_checks(settings.storage_file)
    assert history["name"].tolist() == ["payments_exist", "payments_exist"]
    assert not history["ok"].any()
