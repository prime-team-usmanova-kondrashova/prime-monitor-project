"""Проверки на игрушечных таблицах: без базы и без интернета."""

from datetime import date

import pandas as pd
import pytest
import requests

from prime import external, metrics
from prime.config import load_settings


def ts(*values):
    return pd.to_datetime(pd.Series(values), utc=True, format="ISO8601")


PAYMENTS = pd.DataFrame({
    "paid_at": ts("2026-08-22 10:00", "2026-08-23 09:00", "2026-08-23 23:59", "2026-08-23 12:00"),
    "status": ["success", "success", "success", "failed"],
    "amount": [100.0, 200.0, 400.0, 999.0],
})

SUBS = pd.DataFrame({
    "started_at": ts("2026-08-01", "2026-08-10", "2026-08-23 08:00", "2026-08-20"),
    "ended_at": ts(None, "2026-08-23 15:00", None, "2026-08-18"),  # последняя закончилась раньше старта окна
})


def test_revenue_and_avg_payment_ignore_failed():
    assert metrics.revenue(PAYMENTS, date(2026, 8, 23), date(2026, 8, 23)) == 600.0
    assert metrics.avg_payment(PAYMENTS, date(2026, 8, 23), date(2026, 8, 23)) == 300.0
    assert metrics.avg_payment(PAYMENTS, date(2026, 8, 1), date(2026, 8, 1)) is None


def test_active_subscriptions_on_end_of_day():
    # 01.08 — действует; 10.08 — закончилась днём 23.08; 23.08 — началась
    assert metrics.active_subscriptions(SUBS.iloc[:3], date(2026, 8, 23)) == 2
    assert metrics.active_subscriptions(SUBS.iloc[:3], date(2026, 8, 22)) == 2


def test_churn_rate():
    s = SUBS.iloc[:3]
    # на конец 16.08 действовали 2, за 17–23.08 закончилась 1
    assert metrics.churn_rate(s, date(2026, 8, 17), date(2026, 8, 23)) == pytest.approx(0.5)


CBR_XML = """<?xml version="1.0" encoding="windows-1251"?>
<ValCurs Date="22.08.2026" name="Foreign Currency Market">
  <Valute><CharCode>USD</CharCode><Nominal>1</Nominal><Value>91,2345</Value></Valute>
  <Valute><CharCode>EUR</CharCode><Nominal>1</Nominal><Value>99,8765</Value></Valute>
  <Valute><CharCode>JPY</CharCode><Nominal>100</Nominal><Value>62,0000</Value></Valute>
</ValCurs>""".encode("windows-1251")


class FakeResp:
    def __init__(self, content=b"", payload=None):
        self.content, self.payload = content, payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, resp=None, exc=None):
        self.resp, self.exc, self.calls = resp, exc, []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))
        if self.exc:
            raise self.exc
        return self.resp


def test_cbr_asks_for_historical_date_with_timeout():
    settings = load_settings()
    s = FakeSession(FakeResp(CBR_XML))
    rates = external.cbr_rates(date(2026, 8, 23), settings, s)
    assert s.calls[0][1] == {"date_req": "23/08/2026"}
    assert s.calls[0][2] == settings.http_timeout
    assert rates == {"rate_date": date(2026, 8, 22), "USD": 91.2345, "EUR": 99.8765}


def test_unavailable_source_gives_none_not_crash():
    settings = load_settings()
    s = FakeSession(exc=requests.ConnectTimeout("timeout"))
    assert external.cbr_rates(date(2026, 8, 23), settings, s) is None
    assert external.holiday(date(2026, 8, 23), settings, s) is False


def test_holiday_found():
    settings = load_settings()
    s = FakeSession(FakeResp(payload=[{"date": "2026-01-01", "localName": "Новый год", "name": "New Year"}]))
    assert external.holiday(date(2026, 1, 1), settings, s) == "Новый год"
    assert external.holiday(date(2026, 1, 5), settings, s) is None
