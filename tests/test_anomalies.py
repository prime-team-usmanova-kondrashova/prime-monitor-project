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


def test_avg_payment_growth():
    h = history(106, [100, 100, 100, 100], "avg_payment")
    alert = anomalies.rule_avg_payment_deviation(h, DAY)
    assert alert["rule"] == "avg_payment_deviation"
    assert "+6.0%" in alert["message"]


def test_avg_payment_drop():
    h = history(94, [100, 100, 100, 100], "avg_payment")
    alert = anomalies.rule_avg_payment_deviation(h, DAY)
    assert "-6.0%" in alert["message"]


def test_revenue_growth():
    h = history(112, [100, 100, 100, 100], "revenue")
    alert = anomalies.rule_revenue_deviation(h, DAY)
    assert alert["rule"] == "revenue_deviation"


def test_revenue_drop():
    h = history(88, [100, 100, 100, 100], "revenue")
    alert = anomalies.rule_revenue_deviation(h, DAY)
    assert "-12.0%" in alert["message"]


def test_deviation_at_threshold_does_not_fire():
    for value in (95, 105):
        h = history(value, [100] * 4, "avg_payment")
        assert anomalies.rule_avg_payment_deviation(h, DAY) is None

    for value in (90, 110):
        h = history(value, [100] * 4, "revenue")
        assert anomalies.rule_revenue_deviation(h, DAY) is None


def test_deviation_without_enough_history():
    h = history(120, [100], "revenue")
    assert anomalies.rule_revenue_deviation(h, DAY) == anomalies.SKIP

    h = history(120, [100], "avg_payment")
    assert anomalies.rule_avg_payment_deviation(h, DAY) == anomalies.SKIP


def test_deviation_without_valid_baseline():
    h = history(120, [0] * 4, "revenue")
    assert anomalies.rule_revenue_deviation(h, DAY) == anomalies.SKIP

    h = history(120, [100] * 4, "ended_subscriptions")
    assert anomalies.rule_avg_payment_deviation(h, DAY) == anomalies.SKIP


def test_all_three_rules_are_evaluated():
    h = history(300, [300] * 4)
    h["revenue"] = [120, 100, 100, 100, 100]
    h["avg_payment"] = [106, 100, 100, 100, 100]

    results = anomalies.evaluate(h, DAY)

    assert len(results) == 3
    assert all(r["evaluated"] for r in results)

    fired = {r["rule"] for r in results if r["fired"]}

    assert fired == {
        "avg_payment_deviation",
        "revenue_deviation",
    }

    skipped = anomalies.evaluate(h, DAY, data_ok=False)
    assert not any(r["evaluated"] for r in skipped)


# --- Каналы при всплеске отмен ----------------------------------------------------

def channels(**counts):
    return pd.DataFrame({"channel": list(counts), "ended": list(counts.values())})


def test_describe_channels_shows_top_channel_and_usual_share():
    today = channels(partner_telecom=13000, organic=600, **{"без канала": 367})
    usual = channels(partner_telecom=2000, organic=5000, **{"без канала": 1000})
    text = anomalies.describe_channels(today, usual)
    assert text.startswith("По каналам привлечения: partner_telecom — 93% (13 000, обычно 25%)")
    assert "без канала" in text


def test_add_channels_only_to_fired_cancellations():
    results = [{"rule": "cancellations_spike", "fired": True, "message": "Отмен много"},
               {"rule": "revenue_deviation", "fired": True, "message": "Выручка"}]
    anomalies.add_cancellation_channels(results, channels(partner_telecom=10), channels())
    assert "partner_telecom — 100%" in results[0]["message"]
    assert results[1]["message"] == "Выручка"


def test_describe_channels_empty_day():
    assert anomalies.describe_channels(channels(), channels()) == ""
