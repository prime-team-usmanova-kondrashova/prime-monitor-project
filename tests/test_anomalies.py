"""Правила аномалий: на игрушечной истории, без базы."""

from datetime import date, timedelta

import pandas as pd

from prime import anomalies

DAY = date(2026, 8, 23)


def history(today: float, past: list[float], metric: str = "ended_subscriptions") -> pd.DataFrame:
    """Значение за DAY и за те же дни недели в прошлые недели."""
    days = [DAY] + [DAY - timedelta(weeks=k) for k in range(1, len(past) + 1)]
    return pd.DataFrame({metric: [today] + past}, index=days)


def test_baseline_is_median_of_same_weekday():
    h = history(999, [250, 260, 255, 2000])          # один выброс в истории медиану не сдвигает
    assert anomalies.baseline(h, DAY, "ended_subscriptions") == 257.5


def test_cancellations_spike_is_caught():
    alert = anomalies.rule_cancellations_spike(history(14215, [250, 260, 255, 265]), DAY)
    assert alert["rule"] == "cancellations_spike"
    assert alert["change"] > 50 and "раза больше обычного" in alert["message"]


def test_normal_day_gives_no_alert():
    assert anomalies.rule_cancellations_spike(history(300, [250, 260, 255, 265]), DAY) is None


def test_drop_in_cancellations_is_not_an_alert():
    assert anomalies.rule_cancellations_spike(history(0, [250, 260, 255, 265]), DAY) is None


def test_too_little_history_is_skipped():
    assert anomalies.rule_cancellations_spike(history(14215, [250]), DAY) == anomalies.SKIP

def test_detect_returns_list():
    assert anomalies.detect(history(300, [250, 260, 255, 265]), DAY) == []
    assert [a["rule"] for a in anomalies.detect(history(14215, [250, 260, 255, 265]), DAY)] == ["cancellations_spike"]


def test_evaluate_marks_fired_normal_and_skipped():
    fired = anomalies.evaluate(history(14215, [250, 260, 255, 265]), DAY)
    assert fired[0]["evaluated"] and fired[0]["fired"] and "message" in fired[0]
    normal = anomalies.evaluate(history(300, [250, 260, 255, 265]), DAY)
    assert normal[0]["evaluated"] and not normal[0]["fired"]
    bad_data = anomalies.evaluate(history(14215, [250, 260, 255, 265]), DAY, data_ok=False)
    assert not bad_data[0]["evaluated"]