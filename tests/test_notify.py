"""Уведомление о сбое replay: текст сообщения и связь с telegram.py."""

import inspect
from datetime import date

from prime import notify, telegram


def test_failure_message_has_last_day_and_log_tail(tmp_path):
    log_file = tmp_path / "prime.log"
    log_file.write_text("\n".join(f"строка {i}" for i in range(30)), encoding="utf-8")
    text = notify.failure_message(log_file, date(2026, 3, 14))
    assert "завершился с ошибкой" in text and "2026-03-14" in text
    assert "строка 29" in text and "строка 10" not in text      # только последние 15 строк


def test_failure_message_without_log(tmp_path):
    text = notify.failure_message(tmp_path / "нет.log", None)
    assert "ещё не было" in text and len(text) <= 4000


def test_telegram_interface_for_notify():
    """notify.py вызывает send_message(settings, text) и ловит TelegramError."""
    params = list(inspect.signature(telegram.send_message).parameters)
    assert params[:2] == ["settings", "text"]
    assert issubclass(telegram.TelegramError, Exception)