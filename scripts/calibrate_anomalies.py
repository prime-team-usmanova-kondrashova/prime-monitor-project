"""Калибровка порогов аномалий на всей истории учебной базы.

Запуск: uv run python scripts/calibrate_anomalies.py

Для каждой метрики и каждого дня сравниваем значение с медианой того же
дня недели за 4 прошлые недели и считаем, на сколько «обычных отклонений»
(MAD) день от неё ушёл. Печатаем, как распределены отклонения в обычные
дни и какие дни выделяются сильнее всего. Данные — агрегаты по дням (~600 строк).
"""

from datetime import date

import pandas as pd

from prime import data
from prime.config import load_settings

WEEKS = 4
history = data.daily_history(load_settings(), date(2025, 1, 6), date(2026, 8, 30))
pd.set_option("display.width", 120)

for metric in data.HISTORY_COLUMNS:
    series = history[metric].astype(float)
    past = pd.concat([series.shift(7 * k) for k in range(1, WEEKS + 1)], axis=1)
    median = past.median(axis=1)
    mad = past.sub(median, axis=0).abs().median(axis=1) * 1.4826   # ≈ стандартное отклонение
    ratio = series / median
    score = (series - median) / mad.where(mad > 0)
    frame = pd.DataFrame({"value": series, "median": median, "ratio": ratio, "score": score}).iloc[7 * WEEKS:]
    frame = frame.dropna(subset=["score"])

    print(f"\n=== {metric} ===")
    print("отношение к медиане:", frame["ratio"].describe(percentiles=[.01, .05, .5, .95, .99]).round(3).to_dict())
    print("доля дней с |score| > 3:", round((frame["score"].abs() > 3).mean(), 3),
          "| > 4:", round((frame["score"].abs() > 4).mean(), 3),
          "| > 5:", round((frame["score"].abs() > 5).mean(), 3))
    top = frame.reindex(frame["score"].abs().sort_values(ascending=False).index).head(8)
    print(top.round({"value": 1, "median": 1, "ratio": 3, "score": 1}).to_string())