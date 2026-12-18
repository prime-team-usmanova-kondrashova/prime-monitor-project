"""Доставка отчётов и алёртов через Telegram Bot API."""

import logging
from pathlib import Path

import requests

from prime.config import Settings

log = logging.getLogger(__name__)


class TelegramError(RuntimeError):
    """Отправка отчёта в Telegram не удалась."""


def check_settings(settings: Settings) -> None:
    if not settings.telegram_token or not settings.telegram_chat_id:
        raise TelegramError("Укажите TELEGRAM_TOKEN и TELEGRAM_CHAT_ID в .env")


def _post(settings: Settings, method: str, **payload) -> None:
    check_settings(settings)
    url = f"https://api.telegram.org/bot{settings.telegram_token}/{method}"
    try:
        response = requests.post(
            url, timeout=settings.http_timeout, allow_redirects=False, **payload,
        )
        response.raise_for_status()
        body = response.json()
    except (requests.RequestException, ValueError):
        raise TelegramError(f"Telegram: не удалось выполнить {method}") from None

    if not isinstance(body, dict) or body.get("ok") is not True:
        raise TelegramError(f"Telegram отклонил запрос {method}")

    log.info("Telegram: %s выполнен", method)


def send_message(
    settings: Settings, text: str, *, reply_markup: dict | None = None,
) -> None:
    if not 1 <= len(text) <= 4096:
        raise TelegramError("Длина сообщения Telegram должна быть от 1 до 4096 символов")
    payload = {
        "chat_id": settings.telegram_chat_id,
        "text": text,
    }

    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    _post(settings, "sendMessage", json=payload)


def send_photo(settings: Settings, path: Path) -> None:
    with path.open("rb") as photo:
        _post(
            settings, "sendPhoto",
            data={"chat_id": settings.telegram_chat_id},
            files={"photo": (path.name, photo, "image/png")},
        )


def send_alert(settings: Settings, alert: dict) -> None:
    text = f"⚠ {alert['message']}"
    if alert.get("hint"):
        text += f"\n{alert['hint']}"
    send_message(settings, text)
