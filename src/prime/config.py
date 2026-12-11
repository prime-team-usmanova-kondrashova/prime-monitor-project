"""Подключение к учебной базе ПРАЙМ и настройки мониторинга.

Строка подключения живёт в файле .env, а не в коде. Причина простая:
ноутбук вы покажете преподавателю, выложите на GitHub, отправите
однокурснику — и пароль поедет вместе с ним. Файл .env закрыт
в .gitignore и не уедет никуда.
"""

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from dotenv import find_dotenv, load_dotenv
from sqlalchemy import Engine, create_engine

ROOT = Path(__file__).resolve().parents[2]


def get_engine() -> Engine:
    """Вернуть движок SQLAlchemy к базе ПРАЙМ.

    Файл .env ищется вверх по дереву от текущей папки, поэтому функция
    работает и из корня проекта, и из notebooks/.
    """
    load_dotenv(find_dotenv(usecwd=True))

    dsn = os.environ.get("PRIME_DSN")
    if not dsn:
        raise RuntimeError(
            "Не найдена переменная PRIME_DSN. "
            "Скопируйте .env.example в .env и впишите строку, "
            "которую выдал бот курса по команде /db."
        )

    return create_engine(dsn)


@dataclass(frozen=True)
class Settings:
    """Настройки мониторинга. Всё, что отличается от машины к машине, — в .env."""

    source: str  # "db" — учебная база ПРАЙМ, "csv" — снимок в data_dir
    data_dir: Path
    log_file: Path
    out_dir: Path
    state_file: Path
    storage_file: Path  # SQLite с результатами и отметкой replay    
    replay_start: date
    http_timeout: float
    http_retries: int
    # repr=False: токен не печатается, даже если напечатать настройки целиком
    telegram_token: str = field(repr=False)


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    return Settings(
        source=os.getenv("PRIME_SOURCE", "db"),
        # ROOT / "data" — относительный путь от корня проекта; абсолютный путь в .env его заменит
        data_dir=ROOT / os.getenv("PRIME_DATA_DIR", "data"),
        log_file=ROOT / "logs" / "prime.log",
        out_dir=ROOT / "out",
        state_file=ROOT / "state" / "replay.json",
        storage_file=ROOT / "data" / "prime.sqlite",        
        replay_start=date.fromisoformat(os.getenv("PRIME_REPLAY_START", "2026-08-20")),
        http_timeout=float(os.getenv("PRIME_HTTP_TIMEOUT", "10")),
        http_retries=int(os.getenv("PRIME_HTTP_RETRIES", "3")),
        telegram_token=os.getenv("TELEGRAM_TOKEN", ""),
    )
