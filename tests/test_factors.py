from datetime import date

import pandas as pd
import pytest

from prime import factors, metrics


PREVIOUS = {"active_subscriptions": 100, "payment_count": 200, "revenue": 20_000.0}
CURRENT = {"active_subscriptions": 120, "payment_count": 180, "revenue": 21_600.0}


def test_revenue_effects_add_up():
    result = factors.decompose_revenue(PREVIOUS, CURRENT)

    assert result["effects"] == pytest.approx({
        "subscriptions": 4000,
        "frequency": -6000,
        "avg_payment": 3600,
    })
    assert sum(result["effects"].values()) == pytest.approx(result["change"])


def test_waterfall_creates_png(tmp_path):
    result = factors.decompose_revenue(PREVIOUS, CURRENT)
    path = factors.save_waterfall(result, tmp_path / "report" / "factors.png")

    assert path.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")


def test_no_successful_payments_make_decomposition_undefined():
    empty = {**PREVIOUS, "payment_count": 0, "revenue": 0.0}

    assert factors.decompose_revenue(empty, CURRENT) is None


def test_compare_weeks_uses_two_complete_windows():
    payments = pd.DataFrame({
        "paid_at": pd.to_datetime(
            ["2026-08-09", "2026-08-10", "2026-08-16", "2026-08-17",
             "2026-08-18", "2026-08-23", "2026-08-24"],
            utc=True,
        ),
        "status": ["success", "success", "success", "success", "failed", "success", "success"],
        "amount": [900, 100, 200, 200, 900, 400, 900],
    })
    subscriptions = pd.DataFrame({
        "started_at": pd.to_datetime(
            ["2026-08-01", "2026-08-17", "2026-08-24"], utc=True,
        ),
        "ended_at": pd.to_datetime(["2026-08-18", None, None], utc=True),
    })

    result = metrics.compare_weeks(payments, subscriptions, date(2026, 8, 23))

    assert result["previous"]["revenue"] == 300
    assert result["current"]["revenue"] == 600
    assert result["current"]["payment_count"] == 2
    assert result["current"]["active_subscriptions"] == 2
    assert result["current"]["new_subscriptions"] == 1
    assert result["current"]["ended_subscriptions"] == 1
    assert result["changes"]["avg_payment"] == 150
    assert result["changes"]["churn_rate"] == 1.0
