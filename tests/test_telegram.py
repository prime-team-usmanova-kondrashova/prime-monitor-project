from types import SimpleNamespace

import pytest

from prime import telegram


@pytest.fixture
def settings():
    return SimpleNamespace(
        telegram_token="test-token",
        telegram_chat_id="123",
        http_timeout=10,
    )


def test_send_message(settings, monkeypatch):
    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"ok": True},
        )

    monkeypatch.setattr(telegram.requests, "post", fake_post)

    telegram.send_message(settings, "Тестовый отчёт")

    assert calls[0][0].endswith("/sendMessage")
    assert calls[0][1]["json"]["chat_id"] == "123"
    assert calls[0][1]["json"]["text"] == "Тестовый отчёт"


def test_send_photo(settings, monkeypatch, tmp_path):
    path = tmp_path / "factors.png"
    path.write_bytes(b"test image")

    def fake_post(url, **kwargs):
        assert url.endswith("/sendPhoto")
        assert kwargs["data"]["chat_id"] == "123"
        assert kwargs["files"]["photo"][0] == "factors.png"
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"ok": True},
        )

    monkeypatch.setattr(telegram.requests, "post", fake_post)

    telegram.send_photo(settings, path)


def test_missing_settings(settings):
    settings.telegram_token = ""

    with pytest.raises(telegram.TelegramError):
        telegram.check_settings(settings)


def test_network_failure(settings, monkeypatch):
    def fake_post(*args, **kwargs):
        raise telegram.requests.ConnectionError()

    monkeypatch.setattr(telegram.requests, "post", fake_post)

    with pytest.raises(telegram.TelegramError):
        telegram.send_message(settings, "Отчёт")


def test_send_alert(settings, monkeypatch):
    messages = []

    monkeypatch.setattr(
        telegram, "send_message",
        lambda settings, text: messages.append(text),
    )

    telegram.send_alert(settings, {
        "message": "Снижение выручки",
        "hint": "Проверить платежи",
    })

    assert messages == [
        "⚠ Снижение выручки\nПроверить платежи"
    ]
