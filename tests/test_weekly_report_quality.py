from datetime import date, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from prime import bot, report, telegram


@pytest.mark.parametrize("daily_ok,has_gap", [
    (True, True),
    (False, False),
    (True, False),
])
def test_weekly_analysis_quality(
    tmp_path, monkeypatch, daily_ok, has_gap,
):
    day = date(2026, 4, 19)
    settings = SimpleNamespace(
        history_end=date(2026, 8, 30),
        quality_weeks=4,
        data_dir=tmp_path,
    )

    dates = [
        day - timedelta(days=k) for k in range(29)
        if not (has_gap and k == 5)
    ]

    counts = pd.DataFrame({
        "day": dates,
        "payments": [100] * len(dates),
    })

    monkeypatch.setattr(report, "load_settings", lambda: settings)
    monkeypatch.setattr(report.data, "last_data_day", lambda *a: day)
    monkeypatch.setattr(report.data, "load_payments", lambda *a: None)
    monkeypatch.setattr(report.data, "load_subscriptions", lambda *a: None)
    monkeypatch.setattr(report.data, "daily_payment_counts", lambda *a: counts)
    monkeypatch.setattr(report.data, "count_duplicate_payments", lambda *a: 0)
    monkeypatch.setattr(report.checks, "run_checks", lambda *a, **kw: [
        {"ok": daily_ok, "message": "Тест качества"},
    ])
    monkeypatch.setattr(report.data, "daily_history", lambda *a:
                        pd.DataFrame({"payments": [100]}))
    monkeypatch.setattr(report.anomalies, "evaluate", lambda *a, **kw: [
        {"rule": "test", "evaluated": kw["data_ok"], "fired": False},
    ])

    for name in (
        "revenue", "avg_payment", "new_subscriptions",
        "active_subscriptions", "ended_subscriptions", "churn_rate",
    ):
        monkeypatch.setattr(report.metrics, name, lambda *a: 1)

    calls = []

    def compare(*args):
        calls.append("compare")
        return {"previous": {}, "current": {}}

    monkeypatch.setattr(report.metrics, "compare_weeks", compare)
    monkeypatch.setattr(report.factors, "decompose_revenue",
                        lambda *a: {"change": 0})
    monkeypatch.setattr(report.factors, "save_waterfall",
                        lambda result, path: path)
    monkeypatch.setattr(report.external, "cbr_rates", lambda *a: {})
    monkeypatch.setattr(report.external, "holiday", lambda *a: None)

    row = report.build_day(day + timedelta(days=1))

    assert row["quality_ok"] is daily_ok
    assert row["weekly_quality_ok"] is (not has_gap)
    assert row["anomalies"][0]["evaluated"] is daily_ok

    if daily_ok and not has_gap:
        assert calls == ["compare"]
        assert row["revenue_factors"] is not None
        assert row["waterfall_path"] is not None
    else:
        assert calls == []
        assert row["weekly_metrics"] is None
        assert row["revenue_factors"] is None
        assert row["waterfall_path"] is None
        assert "недостоверны" in report.format_report(row)


@pytest.mark.parametrize("daily_ok,weekly_ok", [
    (True, False),
    (False, True),
])
def test_bot_blocks_unreliable_factors(
    monkeypatch, daily_ok, weekly_ok,
):
    messages = []
    row = {
        "quality_ok": daily_ok,
        "weekly_quality_ok": weekly_ok,
        "revenue_factors": {},
        "waterfall_path": "old-chart.png",
    }

    monkeypatch.setattr(report, "build_day", lambda _: row)
    monkeypatch.setattr(telegram, "send_message",
                        lambda settings, text: messages.append(text))
    monkeypatch.setattr(telegram, "send_photo",
                        lambda *a: pytest.fail("Недостоверный каскад отправлен"))

    bot.send_factors(SimpleNamespace(), date(2026, 4, 20))

    assert len(messages) == 1
    assert "Факторный анализ недоступен" in messages[0]
