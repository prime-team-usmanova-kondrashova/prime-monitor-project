
"""Тесты последовательного проигрывания истории"""

from datetime import date
from types import SimpleNamespace

import pandas as pd
import pytest

from prime import replay, report, results


def test_replay_next_day(tmp_path, monkeypatch):
    """Проверяем последовательную обработку дат"""

    settings = SimpleNamespace(
        state_file=tmp_path / "replay.json",
        out_dir=tmp_path,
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
    assert results.last_done(settings.state_file) == date(2026, 8, 21)


def test_replay_after_failure(tmp_path, monkeypatch):
    """Проверяем восстановление после сбоя"""

    settings = SimpleNamespace(
        state_file=tmp_path / "replay.json",
        out_dir=tmp_path,
        replay_start=date(2026, 8, 20))

    monkeypatch.setattr(replay, "load_settings", lambda: settings)

    monkeypatch.setattr(
        report,
        "build_day",
        lambda day: {"report_date": day.isoformat()})

    replay.run_replay()

    with pytest.raises(RuntimeError):
        replay.run_replay(fail=True)

    assert results.last_done(settings.state_file) == date(2026, 8, 20)

    row = replay.run_replay()

    assert row["report_date"] == "2026-08-21"

    table = pd.read_csv(tmp_path / "daily.csv")

    assert len(table) == 2
    assert table["report_date"].is_unique
    assert results.last_done(settings.state_file) == date(2026, 8, 21)


def test_replay_no_data(tmp_path, monkeypatch):
    """Проверяем сохранение даты при отсутствии данных"""

    settings = SimpleNamespace(
        state_file=tmp_path / "replay.json",
        out_dir=tmp_path,
        replay_start=date(2026, 8, 20))

    monkeypatch.setattr(replay, "load_settings", lambda: settings)

    def no_data(day):
        raise report.NoDataError("Нет данных")

    monkeypatch.setattr(report, "build_day", no_data)

    with pytest.raises(report.NoDataError):
        replay.run_replay()

    assert results.last_done(settings.state_file) is None
    assert not (tmp_path / "daily.csv").exists()

