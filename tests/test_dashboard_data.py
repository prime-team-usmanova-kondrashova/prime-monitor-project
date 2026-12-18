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


def fill_history(db, spike_day: str = "2026-08-23"):
    """Пять недель дней с одинаковыми значениями и одним всплеском отмен."""
    from datetime import timedelta
    day = date(2026, 7, 20)
    while day <= date(2026, 8, 24):
        ended = 250 * 55 if day.isoformat() == spike_day else 250
        row = {"report_date": (day + timedelta(days=1)).isoformat(), "day": day.isoformat(),
               "revenue_day": 2_000_000.0, "avg_payment": 300.0, "ended_subscriptions": ended,
               "USD": 85.0, "EUR": 98.0, "holiday": None}
        storage.save_day(db, row)
        day += timedelta(days=1)


def test_corridor_marks_only_the_spike(tmp_path):
    db = tmp_path / "prime.sqlite"
    fill_history(db)
    band = dashboard_data.corridor(db, date(2026, 8, 17), date(2026, 8, 24), "ended_subscriptions")
    assert list(band.index[band["outside"]]) == [date(2026, 8, 23)]
    assert band.loc[date(2026, 8, 20), "high"] == 500.0          # 2 × медиана 250
    revenue = dashboard_data.corridor(db, date(2026, 8, 17), date(2026, 8, 24), "revenue_day")
    assert not revenue["outside"].any()


def test_external_table_has_rates(tmp_path):
    db = tmp_path / "prime.sqlite"
    fill_history(db)
    table = dashboard_data.external_table(db, date(2026, 8, 20), date(2026, 8, 22))
    assert list(table["USD"]) == [85.0, 85.0, 85.0]


def test_week_comparison_table(tmp_path):
    db = tmp_path / "prime.sqlite"
    weeks = {"previous": {"revenue": 100.0, "churn_rate": 0.01},
             "current": {"revenue": 110.0, "churn_rate": 0.02}}
    storage.save_day(db, {"report_date": "2026-08-24", "weekly_metrics": weeks})
    table = dashboard_data.week_comparison(db, date(2026, 8, 24)).set_index("Показатель")
    assert table.loc["Выручка, ₽", "Изменение"] == "+10.0%"
    assert table.loc["Отток", "Изменение"] == "+1.00 п. п."


def test_corridor_shows_data_problems_separately(tmp_path):
    db = tmp_path / "prime.sqlite"
    fill_history(db)
    storage.save_day(db, {"report_date": "2026-08-25", "day": "2026-08-24",
                          "revenue_day": 900_000.0, "avg_payment": 300.0,
                          "ended_subscriptions": 250, "quality_ok": False})
    band = dashboard_data.corridor(db, date(2026, 8, 17), date(2026, 8, 24), "revenue_day")
    assert band.loc[date(2026, 8, 24), "data_problem"]
    assert not band.loc[date(2026, 8, 24), "outside"]        # сбой данных — не аномалия


def test_corridor_has_every_day_of_period(tmp_path):
    import pandas as pd
    db = tmp_path / "prime.sqlite"
    fill_history(db)
    band = dashboard_data.corridor(db, date(2026, 8, 20), date(2026, 9, 3), "revenue_day")
    assert len(band) == 15                                       # каждый день периода
    assert pd.isna(band.loc[date(2026, 9, 2), "value"])          # пропуск → разрыв линии
    assert pd.isna(band.loc[date(2026, 9, 2), "median"])         # и без полосы нормы


def test_holidays_from_calendar():
    found = dashboard_data.holidays_between(date(2026, 1, 1), date(2026, 3, 10))
    assert found[date(2026, 1, 7)] == "Рождество Христово"
    assert found[date(2026, 1, 8)] == "Новогодние каникулы"
    assert date(2026, 2, 23) in found and date(2026, 3, 8) in found
    assert len(found) == 10                     # 8 январских + 23.02 + 08.03


def test_day_summary_skips_bad_day_and_compares_week_ago(tmp_path):
    db = tmp_path / "prime.sqlite"
    fill_history(db)                            # дни 20.07–24.08, отчёты до 25.08
    storage.save_day(db, {"report_date": "2026-08-25", "day": "2026-08-24",
                          "revenue_day": 900_000.0, "quality_ok": False})
    summary = dashboard_data.day_summary(db, date(2026, 8, 20), date(2026, 8, 25))
    assert summary["day"] == date(2026, 8, 23)               # битый 24.08 пропущен
    assert summary["compare_day"] == date(2026, 8, 16)       # неделей раньше
    assert summary["skipped"] == [date(2026, 8, 24)]
    assert summary["values"]["revenue_day"] == 2_000_000.0


def test_corridor_separates_drop_and_rise(tmp_path):
    db = tmp_path / "prime.sqlite"
    fill_history(db)
    storage.save_day(db, {"report_date": "2026-08-23", "day": "2026-08-22",
                          "revenue_day": 1_000_000.0, "avg_payment": 300.0, "ended_subscriptions": 250})
    band = dashboard_data.corridor(db, date(2026, 8, 17), date(2026, 8, 24), "revenue_day")
    assert band.loc[date(2026, 8, 22), "drop"] and not band.loc[date(2026, 8, 22), "rise"]
    spikes = dashboard_data.corridor(db, date(2026, 8, 17), date(2026, 8, 24), "ended_subscriptions")
    assert spikes.loc[date(2026, 8, 23), "rise"]