"""Уведомление о неудачном запуске replay на сервере.

Запуск: uv run python -m prime.notify
Вызывается systemd (prime-failure.service), когда replay завершился с ошибкой:
отправляет в Telegram короткое сообщение и последние строки журнала.
Пароли в журнал не пишутся, поэтому их нет и в сообщении.
"""

import logging
import socket
import sys
from datetime import datetime
from pathlib import Path

from prime import storage, telegram
from prime.config import load_settings
from prime.logging_setup import setup_logging

log = logging.getLogger("prime.notify")

LOG_LINES = 15


def failure_message(log_file: Path, last_done, lines: int = LOG_LINES) -> str:
    """Текст уведомления: где и когда упало, на какой дате остановились, конец журнала."""
    tail = log_file.read_text(encoding="utf-8").splitlines()[-lines:] if log_file.exists() else []
    text = (f"❌ Запуск replay на сервере {socket.gethostname()} завершился с ошибкой "
            f"({datetime.now():%d.%m.%Y %H:%M}).\n"
            f"Последний обработанный день: {last_done or 'ещё не было'}. "
            f"Следующий запуск повторит необработанный день.\n\n"
            "Конец журнала:\n" + "\n".join(tail))
    return text[:4000]   # лимит Telegram — 4096 символов


def main() -> None:
    settings = load_settings()
    setup_logging(settings.log_file)
    message = failure_message(settings.log_file, storage.last_done(settings.storage_file))
    try:
        telegram.send_message(settings, message)
        log.info("Уведомление о сбое отправлено")
    except telegram.TelegramError:
        log.exception("Не удалось отправить уведомление о сбое")
        sys.exit(1)


if __name__ == "__main__":
    main()