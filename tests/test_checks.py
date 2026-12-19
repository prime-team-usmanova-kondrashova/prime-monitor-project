"""Проверки качества данных: на игрушечных таблицах."""

from datetime import date, timedelta

import pandas as pd

from prime import checks, config


DAY = date(2026, 8, 23)


def ts(*values):
    return pd.to_datetime(pd.Series(values), utc=True, format="ISO8601")


def payments(paid_at, status, amount):
    return pd.DataFrame({"paid_at": ts(*paid_at), "status": status, "amount": amount})


# за 23.08 четыре успешных платежа; неуспешный за 22.08 не должен
# влиять на проверку 23.08
GOOD = payments(
    ["2026-08-22 10:00", "2026-08-23 09:00", "2026-08-23 12:00",
     "2026-08-23 15:00", "2026-08-23 17:00"],
    ["failed", "success", "success", "success", "success"],
    [299.0, 299.0, 499.0, 299.0, 999.0])


def test_good_day_passes_everything():
    subs = pd.DataFrame({"started_at": ts("2026-08-01"), "ended_at": ts(None)})
    results = checks.run_checks(GOOD, subs, DAY)
    assert checks.all_passed(results), results


def test_day_without_payments_is_caught():
    result = checks.check_payments_exist(GOOD, date(2026, 8, 24))
    assert not result["ok"] and result["value"] == 0


def test_zero_amount_is_caught():
    bad = payments(["2026-08-23 09:00"], ["success"], [0.0])
    assert not checks.check_positive_amounts(bad, DAY)["ok"]


def test_failed_share_above_threshold_is_caught():
    bad = payments(["2026-08-23 09:00", "2026-08-23 10:00"], ["failed", "success"], [299.0, 299.0])
    result = checks.check_failed_share(bad, DAY)
    assert not result["ok"] and result["value"] == 0.5


def test_subscription_ending_before_start_is_caught():
    subs = pd.DataFrame({"started_at": ts("2026-08-10"), "ended_at": ts("2026-08-05")})
    assert not checks.check_subscription_dates(subs)["ok"]


def test_all_ended_at_empty_does_not_crash():
    # случай, который нашла София: у всех подписок пустая дата завершения
    subs = pd.DataFrame({"started_at": ts("2026-08-01", "2026-08-02"), "ended_at": ts(None, None)})
    assert checks.check_subscription_dates(subs)["ok"]


def counts(today: int, history: list[int]) -> pd.DataFrame:
    """Число платежей за DAY и за те же дни недели в прошлые недели."""
    days = [DAY] + [DAY - timedelta(weeks=k) for k in range(1, len(history) + 1)]
    return pd.DataFrame({"day": days, "payments": [today] + history})


def test_normal_volume_passes():
    result = checks.check_payment_volume(counts(95, [100, 104, 98, 101]), DAY)
    assert result["ok"]


def test_half_volume_is_caught():
    result = checks.check_payment_volume(counts(40, [100, 104, 98, 101]), DAY)
    assert not result["ok"] and result["value"] < 0.5


def test_too_little_history_is_skipped():
    result = checks.check_payment_volume(counts(10, [100]), DAY)
    assert result["ok"] and "пропущена" in result["message"]


def test_duplicates_are_caught():
    assert checks.check_no_duplicate_payments(0)["ok"]
    assert not checks.check_no_duplicate_payments(3)["ok"]


def test_duplicates_without_payment_id_are_skipped():
    result = checks.check_no_duplicate_payments(None)
    assert result["ok"] and "не проверены" in result["message"]


def test_run_checks_adds_optional_checks():
    subs = pd.DataFrame({"started_at": ts("2026-08-01"), "ended_at": ts(None)})
    results = checks.run_checks(GOOD, subs, DAY, counts(4, [4, 5, 4]),
                               duplicates=0, check_duplicates=True)
    assert [r["name"] for r in results][-2:] == ["no_duplicate_payments", "payment_volume"]
    assert checks.all_passed(results)


def test_thresholds_come_from_env(monkeypatch):
    # 6 % неуспешных: проходит при пороге по умолчанию 8 %, но не при 5 %
    pays = payments(["2026-08-23 09:00"] * 50, ["failed"] * 3 + ["success"] * 47, [299.0] * 50)
    subs = pd.DataFrame({"started_at": ts("2026-08-01"), "ended_at": ts(None)})

    assert checks.all_passed(checks.run_checks(pays, subs, DAY))
    monkeypatch.setenv("PRIME_MAX_FAILED_SHARE", "0.05")
    assert config.load_settings().max_failed_share == 0.05
    assert not checks.all_passed(checks.run_checks(pays, subs, DAY))


# --- Полнота двух недель ----------------------------------------------------------

def daily(days_back, skip=(), zero=()):
    """Число платежей по дням: DAY и days_back дней до него, кроме skip."""
    rows = [(DAY - timedelta(days=k), 0 if k in zero else 5000)
            for k in range(days_back + 1) if k not in skip]
    return pd.DataFrame(rows, columns=["day", "payments"])


def test_weekly_completeness_full():
    result = checks.check_weekly_completeness(daily(28), DAY)
    assert result["ok"] and result["value"] == 0
    assert checks.weekly_quality_ok(daily(28), DAY)


def test_weekly_completeness_missing_days():
    # как 14–15.04.2026: двух дней внутри двух недель нет
    result = checks.check_weekly_completeness(daily(28, skip=(8, 9)), DAY)
    assert not result["ok"] and result["value"] == 2
    assert str(DAY - timedelta(days=9)) in result["message"]


def test_weekly_completeness_zero_day_is_missing():
    assert not checks.weekly_quality_ok(daily(28, zero=(3,)), DAY)


def test_weekly_completeness_ignores_older_gaps():
    # пропуск 20 дней назад в две недели не входит
    assert checks.weekly_quality_ok(daily(28, skip=(20,)), DAY)