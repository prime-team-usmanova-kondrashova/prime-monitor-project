"""Проверки качества данных: на игрушечных таблицах."""

from datetime import date

import pandas as pd

from prime import checks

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