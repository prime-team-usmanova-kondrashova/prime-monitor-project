from datetime import date
from types import SimpleNamespace

import pytest

from prime import bot, storage, telegram


@pytest.fixture
def settings(tmp_path):
    return SimpleNamespace(
        telegram_chat_id="123",
        telegram_token="test-token",
        storage_file=tmp_path / "prime.sqlite",
        replay_start=date(2026, 8, 20),
        history_end=date(2026, 8, 30),
    )


@pytest.fixture
def messages(monkeypatch):
    result = []

    monkeypatch.setattr(
        telegram, "send_message",
        lambda settings, text, **kwargs: result.append(text)
    )

    return result


def message(text, chat_id=123):
    return {
        "chat": {"id": chat_id, "type": "private"},
        "text": text,
    }


def test_start(settings, messages):
    bot.handle_message(settings, message("/start"), {})
    assert "Добро пожаловать" in messages[0]


def test_unauthorized_user(settings, messages):
    bot.handle_message(settings, message("/start", 999), {})
    assert not messages


def test_invalid_date(settings, messages):
    pending = {"123": "report"}

    bot.handle_message(
        settings, message("32.08.2026"), pending
    )

    assert "Некорректная дата" in messages[0]
    assert pending["123"] == "report"


def test_date_outside_history(settings, messages):
    pending = {"123": "report"}

    bot.handle_message(
        settings, message("18.12.2026"), pending
    )

    assert "за пределами" in messages[0]
    assert pending["123"] == "report"


def test_report_by_date(settings, monkeypatch):
    calls = []

    monkeypatch.setattr(
        bot, "send_report",
        lambda settings, day: calls.append(day)
    )

    pending = {"123": "report"}
    bot.handle_message(
        settings, message("24.08.2026"), pending
    )

    assert calls == [date(2026, 8, 24)]
    assert not pending


def test_factors_by_date(settings, monkeypatch):
    calls = []

    monkeypatch.setattr(
        bot, "send_factors",
        lambda settings, day: calls.append(day)
    )

    pending = {"123": "factors"}
    bot.handle_message(
        settings, message("25.08.2026"), pending
    )

    assert calls == [date(2026, 8, 25)]


def test_status(settings, messages):
    bot.send_status(settings)
    assert "2026-08-20" in messages[0]


def test_empty_anomalies(settings, messages):
    bot.send_anomalies(settings)
    assert "отсутствует" in messages[0]


def test_active_anomalies(settings, messages):
    def save(day, rule, evaluated, fired, text):
        storage.save_day(
            settings.storage_file,
            {"report_date": day, "day": day},
            anomalies=[{
                "rule": rule,
                "evaluated": evaluated,
                "fired": fired,
                "message": text,
                "hint": "Проверить платежи",
            }],
        )

    save(
        "2026-08-24", "revenue_deviation",
        True, True, "Выручка снизилась"
    )

    save(
        "2026-08-25", "revenue_deviation",
        False, False, None
    )

    save(
        "2026-08-26", "avg_payment_deviation",
        True, True, "Средний платёж изменился"
    )

    save(
        "2026-08-27", "avg_payment_deviation",
        True, False, None
    )

    bot.send_anomalies(settings)

    assert "Активные аномалии: 1" in messages[0]
    assert "Выручка снизилась" in messages[0]
    assert "Средний платёж изменился" not in messages[0]
