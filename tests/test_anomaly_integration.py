from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from prime import cli, replay, report, storage, telegram


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "FALLBACK_DIR", tmp_path / "out")
    return SimpleNamespace(
        storage_file=tmp_path / "prime.sqlite",
        replay_start=date(2026, 8, 23),
    )


@pytest.fixture
def sent(monkeypatch):
    messages = []

    monkeypatch.setattr(
        report, "format_report", lambda row: "Тестовый отчёт"
    )
    monkeypatch.setattr(
        telegram, "send_message", lambda *args: None
    )
    monkeypatch.setattr(
        telegram, "send_alert",
        lambda settings, alert: messages.append(alert["rule"])
    )

    return messages


def make_row(day, fired=True, evaluated=True):
    return {
        "report_date": (day + timedelta(days=1)).isoformat(),
        "day": day.isoformat(),
        "checks": [],
        "anomalies": [{
            "rule": "revenue_deviation",
            "evaluated": evaluated,
            "fired": fired,
            "message": "Изменилась выручка",
            "hint": "Проверить платежи",
        }],
    }


def send_report(settings, row):
    args = SimpleNamespace(
        command="report", send=True, output=None
    )
    cli.output_report(row, args, settings)


def test_same_day_is_not_sent_twice(settings, sent):
    row = make_row(date(2026, 8, 22))

    send_report(settings, row)
    send_report(settings, row)

    assert sent == ["revenue_deviation"]
    assert storage.last_done(settings.storage_file) is None


def test_incident_skips_bad_data_and_closes_on_normal_day(
    settings, sent,
):
    day = date(2026, 8, 22)

    send_report(settings, make_row(day))

    send_report(settings, make_row(
        day + timedelta(days=1),
        fired=False, evaluated=False,
    ))

    send_report(settings, make_row(day + timedelta(days=2)))

    assert len(sent) == 1

    send_report(settings, make_row(
        day + timedelta(days=3), fired=False,
    ))

    send_report(settings, make_row(day + timedelta(days=4)))

    assert len(sent) == 2


def test_failed_alert_can_be_retried(
    settings, sent, monkeypatch,
):
    def fail(*args):
        raise telegram.TelegramError("Учебный сетевой сбой")

    row = make_row(date(2026, 8, 22))

    monkeypatch.setattr(telegram, "send_alert", fail)

    with pytest.raises(telegram.TelegramError):
        send_report(settings, row)

    assert len(storage.new_alerts(
        settings.storage_file, row["day"]
    )) == 1

    monkeypatch.setattr(
        telegram, "send_alert",
        lambda settings, alert: sent.append(alert["rule"])
    )

    send_report(settings, row)

    assert sent == ["revenue_deviation"]
    assert storage.new_alerts(
        settings.storage_file, row["day"]
    ) == []


def test_output_without_telegram(
    settings, sent, tmp_path,
):
    path = tmp_path / "report.txt"

    args = SimpleNamespace(
        command="report", send=False, output=path
    )

    cli.output_report(
        make_row(date(2026, 8, 22)), args, settings
    )

    assert path.exists()
    assert not sent


def test_missing_day_skips_all_rules():
    row = report.missing_day(
        date(2026, 4, 15), date(2026, 4, 14)
    )

    assert not row["quality_ok"]
    assert len(row["anomalies"]) == 3
    assert not any(
        item["evaluated"] for item in row["anomalies"]
    )


def test_replay_saves_anomalies(settings, monkeypatch):
    row = make_row(date(2026, 8, 22))

    monkeypatch.setattr(
        replay, "load_settings", lambda: settings
    )
    monkeypatch.setattr(
        report, "build_day", lambda day: row
    )

    replay.run_replay()

    assert storage.last_done(
        settings.storage_file
    ) == date(2026, 8, 23)

    assert len(storage.new_alerts(
        settings.storage_file, row["day"]
    )) == 1


@pytest.mark.parametrize("stage", [
    "send_message",
    "send_photo",
    "send_alert",
])
def test_telegram_failure_saves_report(
    settings, sent, monkeypatch, caplog, tmp_path, stage,
):
    def fail(*args):
        raise telegram.TelegramError("Учебный сетевой сбой")

    row = make_row(date(2026, 8, 22))
    row["waterfall_path"] = str(tmp_path / "chart.png")

    monkeypatch.setattr(telegram, "send_photo", lambda *args: None)
    monkeypatch.setattr(telegram, stage, fail)

    with pytest.raises(telegram.TelegramError):
        send_report(settings, row)

    fallback = cli.FALLBACK_DIR / "unsent-2026-08-23.txt"

    assert fallback.read_text(encoding="utf-8") == "Тестовый отчёт\n"
    assert "Отчёт сохранён" in caplog.text
    assert len(storage.new_alerts(
        settings.storage_file, row["day"]
    )) == 1
