import os
import subprocess
import sys


def test_configured_thresholds_change_rules():
    env = dict(os.environ)
    env.update({
        "PRIME_REVENUE_MAX_DEVIATION": "0.40",
        "PRIME_AVG_PAYMENT_MAX_DEVIATION": "0.20",
        "PRIME_CANCELLATIONS_MAX_RATIO": "4.0",
    })

    script = """
from datetime import date, timedelta
import pandas as pd
from prime import anomalies
from prime.config import load_settings

settings = load_settings()

assert settings.revenue_max_deviation == 0.40
assert settings.avg_payment_max_deviation == 0.20
assert settings.cancellations_max_ratio == 4.0

assert anomalies.REVENUE_MAX_DEVIATION == 0.40
assert anomalies.AVG_PAYMENT_MAX_DEVIATION == 0.20
assert anomalies.CANCELLATIONS_MAX_RATIO == 4.0

day = date(2026, 8, 23)
days = [day - timedelta(weeks=k) for k in range(5)]

history = pd.DataFrame({
    "revenue": [130, 100, 100, 100, 100],
    "avg_payment": [110, 100, 100, 100, 100],
    "ended_subscriptions": [300, 100, 100, 100, 100],
}, index=days)

assert anomalies.detect(history, day) == []

history.loc[day] = [150, 125, 500]

assert {a["rule"] for a in anomalies.detect(history, day)} == {
    "revenue_deviation",
    "avg_payment_deviation",
    "cancellations_spike",
}
"""

    subprocess.run(
        [sys.executable, "-c", script],
        env=env,
        check=True,
    )
