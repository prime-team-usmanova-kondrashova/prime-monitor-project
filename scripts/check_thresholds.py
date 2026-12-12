"""Сколько дней за всю историю сработало бы каждое правило (до защиты от повторов)."""

from datetime import date

import pandas as pd

from prime import data
from prime.config import load_settings

h = data.daily_history(load_settings(), date(2025, 1, 6), date(2026, 8, 30))


def ratio(metric):
    s = h[metric].astype(float)
    med = pd.concat([s.shift(7 * k) for k in range(1, 5)], axis=1).median(axis=1)
    return (s / med).iloc[28:]


rules = {
    "ended_subscriptions > 2.0x": ratio("ended_subscriptions") > 2.0,
    "revenue +-10%": (ratio("revenue") - 1).abs() > 0.10,
    "avg_payment +-5%": (ratio("avg_payment") - 1).abs() > 0.05,
}
for name, hit in rules.items():
    days = [d.isoformat() for d in hit[hit].index]
    print(f"{name}: {len(days)} дн. -> {', '.join(days)}")