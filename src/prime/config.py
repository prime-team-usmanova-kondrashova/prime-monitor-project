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


# --- Пороги проверок качества ----------------------------------------------------
# Значения по умолчанию; любое можно переопределить в .env (имена — в .env.example).

# Доля неуспешных платежей, выше которой выгрузка подозрительна.
# На учебной базе обычная доля около 4,5 %: март 2025 — 4,0–5,4 %,
# август 2026 — 4,0–4,9 %. Порог в полтора раза выше самого высокого
# обычного дня: колебания тревог не дают, технический сбой ловится.
DEFAULT_MAX_FAILED_SHARE = 0.08

# Платежей за день должно быть не меньше этой доли от медианы того же дня
# недели за DEFAULT_QUALITY_WEEKS прошлых недель; иначе выгрузка неполная.
# На учебной базе (янв 2025 – авг 2026) обычные дни дают 1,01–1,03 от медианы,
# реальная просадка бизнеса в конце августа 2026 — 0,86, неполная выгрузка
# 30.08.2026 — 0,44, дни без данных 14–15.04.2026 — 0. Порог 0,7 отделяет
# сбой выгрузки от настоящего падения, которое ловят правила аномалий.
DEFAULT_MIN_VOLUME_RATIO = 0.7
DEFAULT_QUALITY_WEEKS = 4

# --- Пороги бизнес-аномалий ----------------------------------------------------

# Пороги подобраны по историческим данным учебной базы.
# Выручка: отклонение свыше 10 % выявляет существенные изменения бизнеса.
DEFAULT_REVENUE_MAX_DEVIATION = 0.10

# Средний платёж: обычные отклонения находятся примерно в пределах 1,5 %.
# Порог 5 % позволяет обнаружить изменение стоимости подписки.
DEFAULT_AVG_PAYMENT_MAX_DEVIATION = 0.05

# Отмены: превышение обычного уровня более чем вдвое.
# Порог отделяет массовые отмены от повседневных колебаний.
DEFAULT_CANCELLATIONS_MAX_RATIO = 2.0

@dataclass(frozen=True)
class Settings:
    """Настройки мониторинга. Всё, что отличается от машины к машине, — в .env."""

    source: str  # "db" — учебная база ПРАЙМ, "csv" — снимок в data_dir
    data_dir: Path
    log_file: Path
    storage_file: Path  # SQLite с результатами и отметкой replay    
    replay_start: date
    history_end: date  # последняя дата событий в учебной базе
    http_timeout: float
    http_retries: int
    max_failed_share: float   # порог доли неуспешных платежей
    min_volume_ratio: float   # порог объёма платежей к обычному дню недели
    quality_weeks: int        # сколько прошлых недель брать для сравнения
    # repr=False: токен не печатается, даже если напечатать настройки целиком
    telegram_token: str = field(repr=False)
    telegram_chat_id: str = field(repr=False)
    revenue_max_deviation: float = DEFAULT_REVENUE_MAX_DEVIATION
    avg_payment_max_deviation: float = DEFAULT_AVG_PAYMENT_MAX_DEVIATION
    cancellations_max_ratio: float = DEFAULT_CANCELLATIONS_MAX_RATIO


def load_settings() -> Settings:
    load_dotenv(ROOT / ".env")
    return Settings(
        source=os.getenv("PRIME_SOURCE", "db"),
        # ROOT / "data" — относительный путь от корня проекта; абсолютный путь в .env его заменит
        data_dir=ROOT / os.getenv("PRIME_DATA_DIR", "data"),
        log_file=ROOT / "logs" / "prime.log",
        storage_file=ROOT / "data" / "prime.sqlite",        
        replay_start=date.fromisoformat(os.getenv("PRIME_REPLAY_START", "2026-08-20")),
        history_end=date.fromisoformat(os.getenv("PRIME_HISTORY_END", "2026-08-30")),
        http_timeout=float(os.getenv("PRIME_HTTP_TIMEOUT", "10")),
        http_retries=int(os.getenv("PRIME_HTTP_RETRIES", "3")),
        max_failed_share=float(os.getenv("PRIME_MAX_FAILED_SHARE", DEFAULT_MAX_FAILED_SHARE)),
        min_volume_ratio=float(os.getenv("PRIME_MIN_VOLUME_RATIO", DEFAULT_MIN_VOLUME_RATIO)),
        quality_weeks=int(os.getenv("PRIME_QUALITY_WEEKS", DEFAULT_QUALITY_WEEKS)),
        telegram_token=os.getenv("TELEGRAM_TOKEN", ""),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", ""),
        revenue_max_deviation=float(os.getenv(
            "PRIME_REVENUE_MAX_DEVIATION", DEFAULT_REVENUE_MAX_DEVIATION)),
        avg_payment_max_deviation=float(os.getenv(
            "PRIME_AVG_PAYMENT_MAX_DEVIATION", DEFAULT_AVG_PAYMENT_MAX_DEVIATION)),
        cancellations_max_ratio=float(os.getenv(
            "PRIME_CANCELLATIONS_MAX_RATIO", DEFAULT_CANCELLATIONS_MAX_RATIO)),
    )
