
"""Настройка журнала работы системы"""

import logging
from pathlib import Path


def setup_logging(log_file: Path) -> None:
    """Сохранение событий в файл и вывод предупреждений"""

    log_file.parent.mkdir(parents=True, exist_ok=True)

    #настраиваем запись в файл
    to_file = logging.FileHandler(log_file, encoding="utf-8")
    to_file.setLevel(logging.INFO)

    #настраиваем вывод в терминал
    to_screen = logging.StreamHandler()
    to_screen.setLevel(logging.WARNING)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[to_file, to_screen])

