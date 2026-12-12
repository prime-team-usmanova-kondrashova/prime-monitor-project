"""Данные для дашборда: на временном хранилище, без Streamlit и без базы."""

from datetime import date

from prime import dashboard_data, storage

CHECKS_OK = [{"name": "payments_exist", "ok": True, "value": 300, "threshold": "> 0",
              "message": "Платежей за 2026-08-29: 300"}]
CHECKS_BAD = [{"name": "payment_volume", "ok": False, "value": 0.44, "threshold": 0.7,
               "message": "Платежей 2900 — это 44% от обычных 6600: похоже на неполную выгрузку"}]


def fill(db):
    for report_date, revenue, checks in [("2026-08-29", 100.0, CHECKS_OK),
                                         ("2026-08-30", 120.0, CHECKS_OK),
                                         ("2026-08-31", 60.0, CHECKS_BAD)]:
        row = {"report_date": report_date, "revenue_day": revenue, "revenue_7d": revenue * 7,
               "active_subscriptions": 1000, "churn_rate": 0.01,
               "revenue_factors": {"previous_revenue": 1.0, "current_revenue": 2.0, "change": 1.0,
                                   "effects": {"subscriptions": 0.5, "frequency": 0.3,
                                               "avg_payment": 0.2}}}
        storage.save_day(db, row, checks=checks)


def test_period_and_metrics(tmp_path):
    db = tmp_path / "prime.sqlite"
    assert dashboard_data.available_period(db) is None
    fill(db)
    assert dashboard_data.available_period(db) == (date(2026, 8, 29), date(2026, 8, 31))
    table = dashboard_data.metrics_table(db, date(2026, 8, 30), date(2026, 8, 31))
    assert list(table["revenue_day"]) == [120.0, 60.0]


def test_checks_matrix_and_failed(tmp_path):
    db = tmp_path / "prime.sqlite"
    fill(db)
    matrix = dashboard_data.checks_matrix(db, date(2026, 8, 29), date(2026, 8, 31))
    assert matrix.loc["2026-08-31", "Объём платежей"] == "✗"
    failed = dashboard_data.failed_checks(db, date(2026, 8, 29), date(2026, 8, 31))
    assert list(failed["Дата отчёта"]) == ["2026-08-31"]
    assert "неполную выгрузку" in failed.loc[0, "Что случилось"]


def test_revenue_factors_for_date(tmp_path):
    db = tmp_path / "prime.sqlite"
    fill(db)
    result = dashboard_data.revenue_factors(db, date(2026, 8, 30))
    assert result["effects"]["subscriptions"] == 0.5
    assert dashboard_data.revenue_factors(db, date(2026, 9, 1)) is None