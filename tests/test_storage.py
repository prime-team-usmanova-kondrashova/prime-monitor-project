"""Хранилище: без базы ПРАЙМ и без интернета."""

from datetime import date

import pytest

from prime import backfill, config, external, report, storage


def row(report_date: str, revenue: float = 100.0) -> dict:
    return {"report_date": report_date, "revenue_day": revenue}


def test_same_day_twice_keeps_one_row(tmp_path):
    db = tmp_path / "prime.sqlite"
    storage.save_day(db, row("2026-08-24", 100.0))
    storage.save_day(db, row("2026-08-24", 250.0))
    table = storage.load_daily(db)
    assert len(table) == 1
    assert table.loc[0, "revenue_day"] == 250.0


def test_mark_done_moves_replay_forward(tmp_path):
    db = tmp_path / "prime.sqlite"
    assert storage.last_done(db) is None
    storage.save_day(db, row("2026-08-24"), mark_done=True)
    assert storage.last_done(db) == date(2026, 8, 24)


def test_failure_mid_day_leaves_nothing(tmp_path):
    db = tmp_path / "prime.sqlite"
    storage.save_day(db, row("2026-08-24"), mark_done=True)
    with pytest.raises(RuntimeError):
        storage.save_day(db, row("2026-08-25"), mark_done=True, fail=True)
    # ни строки за 25-е, ни сдвинутой отметки: следующий replay повторит 25-е
    assert list(storage.load_daily(db)["report_date"]) == ["2026-08-24"]
    assert storage.last_done(db) == date(2026, 8, 24)


def test_backfill_skips_days_without_data_and_keeps_replay(tmp_path, monkeypatch):
    db = tmp_path / "prime.sqlite"
    monkeypatch.setattr(backfill, "load_settings",
                        lambda: type("S", (), {"storage_file": db})())

    def fake_build_day(report_date):
        if report_date >= date(2026, 8, 31):
            raise report.NoDataError(f"Нет данных за {report_date}")
        return row(report_date.isoformat())

    monkeypatch.setattr(report, "build_day", fake_build_day)
    result = backfill.run_backfill(date(2026, 8, 29), date(2026, 9, 1))

    assert result["done"] == [date(2026, 8, 29), date(2026, 8, 30)]
    assert result["no_data"] == [date(2026, 8, 31), date(2026, 9, 1)]
    assert len(storage.load_daily(db)) == 2
    assert storage.last_done(db) is None  # backfill не трогает учебное время


CHECKS = [
    {"name": "payments_exist", "ok": True, "value": 297, "threshold": "> 0",
     "message": "Платежей за 2026-08-23: 297"},
    {"name": "failed_share", "ok": False, "value": 0.12, "threshold": 0.08,
     "message": "Доля неуспешных платежей 12.0% выше нормы 8%"},
]


def test_checks_saved_with_day_and_replaced_on_rerun(tmp_path):
    db = tmp_path / "prime.sqlite"
    storage.save_day(db, row("2026-08-24"), checks=CHECKS)
    storage.save_day(db, row("2026-08-24"), checks=CHECKS[:1])  # пересчёт: осталась одна
    table = storage.load_checks(db)
    assert list(table["name"]) == ["payments_exist"]
    assert table.loc[0, "value"] == 297 and bool(table.loc[0, "ok"])


def test_failure_mid_day_leaves_no_checks(tmp_path):
    db = tmp_path / "prime.sqlite"
    with pytest.raises(RuntimeError):
        storage.save_day(db, row("2026-08-25"), checks=CHECKS, fail=True)
    assert storage.load_checks(db).empty


def test_backfill_with_only_open_subscriptions(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ROOT", tmp_path)
    monkeypatch.setenv("PRIME_SOURCE", "csv")
    monkeypatch.setenv("PRIME_DATA_DIR", "data")
    monkeypatch.setattr(external, "cbr_rates", lambda day, settings: {})
    monkeypatch.setattr(external, "holiday", lambda day, settings: None)

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "payments.csv").write_text(
        "paid_at,status,amount\n2026-07-31T12:00:00Z,success,100.0\n",
        encoding="utf-8", )
    (data_dir / "subscriptions.csv").write_text(
        "started_at,ended_at\n2026-07-31T10:00:00Z,\n",
        encoding="utf-8", )

    report_date = date(2026, 8, 1)
    result = backfill.run_backfill(report_date, report_date)

    assert result == {"done": [report_date], "no_data": [], "failed": []}
    table = storage.load_daily(data_dir / "prime.sqlite")
    assert table.loc[0, "active_subscriptions"] == 1
    assert table.loc[0, "ended_subscriptions"] == 0


def save(db, day, fired=False, evaluated=True):
    """Сохранить отчёт за день с результатом правила отмен."""
    result = {"rule": "cancellations_spike", "evaluated": evaluated, "fired": fired}
    if fired:
        result |= {"value": 14000.0, "baseline": 250.0, "change": 56.0,
                   "message": f"Отмены за {day}", "hint": "Проверить причины"}
    report_date = (date.fromisoformat(day) + __import__("datetime").timedelta(days=1)).isoformat()
    storage.save_day(db, {"report_date": report_date, "day": day}, anomalies=[result])


def test_one_event_one_alert(tmp_path):
    db = tmp_path / "prime.sqlite"
    save(db, "2026-08-21")
    save(db, "2026-08-22", fired=True)
    save(db, "2026-08-23", fired=True)
    assert [a["day"] for a in storage.new_alerts(db, "2026-08-22")] == ["2026-08-22"]
    assert storage.new_alerts(db, "2026-08-23") == []          # то же событие — без повтора


def test_bad_data_day_does_not_close_incident(tmp_path):
    db = tmp_path / "prime.sqlite"
    save(db, "2026-08-22", fired=True)
    save(db, "2026-08-23", evaluated=False)                     # плохие данные: правило пропущено
    save(db, "2026-08-24", fired=True)
    assert storage.new_alerts(db, "2026-08-24") == []          # инцидент продолжается


def test_normal_day_closes_incident(tmp_path):
    db = tmp_path / "prime.sqlite"
    save(db, "2026-08-22", fired=True)
    save(db, "2026-08-23")                                      # норма — инцидент закрыт
    save(db, "2026-08-24", fired=True)
    assert len(storage.new_alerts(db, "2026-08-24")) == 1      # новое событие — новая тревога


def test_rerun_gives_no_second_alert(tmp_path):
    db = tmp_path / "prime.sqlite"
    save(db, "2026-08-21")
    save(db, "2026-08-22", fired=True)
    assert len(storage.new_alerts(db, "2026-08-22")) == 1
    storage.mark_notified(db, "2026-08-22", "cancellations_spike")   # уведомление ушло
    save(db, "2026-08-22", fired=True)                          # пересчёт того же дня
    assert storage.new_alerts(db, "2026-08-22") == []          # второй раз не отправляем
    history = storage.load_anomalies(db)
    assert list(history["new"]) == [True]