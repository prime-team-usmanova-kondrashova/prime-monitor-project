"""Интерактивный Telegram-бот мониторинга ПРАЙМ."""

from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from prime import data, report, storage, telegram
from prime.config import Settings, load_settings


MENU = {
    "keyboard": [
        [{"text": "📊 Последний отчёт"}],
        [{"text": "📅 Отчёт за выбранную дату"}],
        [{"text": "📈 Факторный анализ"}],
        [{"text": "⚠️ Активные аномалии"}],
        [{"text": "🟢 Статус системы"}],
    ],
    "resize_keyboard": True,
    "is_persistent": True,
}


def show_menu(settings: Settings) -> None:
    telegram.send_message(
        settings,
        "ПРАЙМ — Мониторинг\n\n"
        "Добро пожаловать! Выберите необходимое действие:",
        reply_markup=MENU,
    )


def get_updates(settings: Settings, offset: int) -> list:
    url = f"https://api.telegram.org/bot{settings.telegram_token}/getUpdates"

    try:
        response = requests.post(
            url,
            json={
                "offset": offset,
                "timeout": 20,
                "allowed_updates": ["message"],
            },
            timeout=settings.http_timeout + 20,
            allow_redirects=False,
        )

        response.raise_for_status()
        body = response.json()

    except (requests.RequestException, ValueError):
        raise telegram.TelegramError(
            "Не удалось получить сообщения Telegram"
        ) from None

    if not isinstance(body, dict) or body.get("ok") is not True:
        raise telegram.TelegramError("Ошибка Telegram API")

    return body["result"]


def send_report(settings: Settings, report_date: date) -> None:
    telegram.send_message(
        settings, f"Формирую отчёт на {report_date}..."
    )

    row = report.build_day(report_date)
    text = report.format_report(row)

    text = "\n".join(
        line for line in text.splitlines()
        if not line.startswith("Каскадная диаграмма:")
    )

    telegram.send_message(settings, text)

    if row.get("waterfall_path"):
        telegram.send_photo(
            settings, Path(row["waterfall_path"])
        )


def latest_report(settings: Settings) -> None:
    table = storage.load_daily(settings.storage_file)

    if table.empty:
        last_day = data.last_data_day(
            settings, settings.history_end + timedelta(days=1)
        )

        if last_day is None:
            telegram.send_message(settings, "Нет доступных данных.")
            return

        report_date = last_day + timedelta(days=1)
    else:
        report_date = date.fromisoformat(
            str(table["report_date"].max())[:10]
        )

    send_report(settings, report_date)


def send_status(settings: Settings) -> None:
    previous = storage.last_done(settings.storage_file)

    next_date = (
        previous + timedelta(days=1)
        if previous is not None
        else settings.replay_start
    )

    text = (
        "🟢 Статус системы\n\n"
        f"Последняя обработанная дата: {previous or 'ещё не было'}\n"
        f"Следующая дата отчёта: {next_date}\n"
        f"Конец учебной истории: {settings.history_end}"
    )

    if next_date > settings.history_end + timedelta(days=1):
        text += "\nУчебная история полностью обработана."

    telegram.send_message(settings, text)


def parse_date(text: str) -> date:
    for fmt in ("%Y-%m-%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue

    raise ValueError("Неверный формат даты")


def send_factors(settings: Settings, report_date: date) -> None:
    row = report.build_day(report_date)

    if row.get("quality_ok") is False or row.get("weekly_quality_ok") is False:
        reason = row.get("weekly_quality_message") or (
            "Ежедневные проверки качества не пройдены"
        )
        telegram.send_message(
            settings,
            f"⚠ Факторный анализ недоступен: {reason}.",
        )
        return

    result = row.get("revenue_factors")

    if result is None:
        telegram.send_message(
            settings,
            "Недостаточно данных для факторного анализа."
        )
        return

    effects = result["effects"]

    text = (
        f"📈 Факторный анализ на {report_date}\n\n"
        f"Выручка прошлой недели: {result['previous_revenue']:,.2f} ₽\n"
        f"Выручка текущей недели: {result['current_revenue']:,.2f} ₽\n\n"
        f"Вклад активных подписок: {effects['subscriptions']:+,.2f} ₽\n"
        f"Вклад частоты платежей: {effects['frequency']:+,.2f} ₽\n"
        f"Вклад среднего платежа: {effects['avg_payment']:+,.2f} ₽\n\n"
        f"Общее изменение: {result['change']:+,.2f} ₽"
    )


    telegram.send_message(settings, text)

    if row.get("waterfall_path"):
        telegram.send_photo(
            settings, Path(row["waterfall_path"])
        )


def send_anomalies(settings: Settings) -> None:
    if not settings.storage_file.exists():
        telegram.send_message(
            settings, "История аномалий пока отсутствует."
        )
        return

    with closing(storage.connect(settings.storage_file)) as conn:
        checked = conn.execute(
            "SELECT COUNT(*) FROM anomalies WHERE evaluated = 1"
        ).fetchone()[0]

        active = conn.execute("""
            WITH latest AS (
                SELECT rule, MAX(day) AS day
                FROM anomalies
                WHERE evaluated = 1
                GROUP BY rule
            )
            SELECT a.day, a.rule, a.message, a.hint
            FROM anomalies AS a
            JOIN latest AS l
                ON a.rule = l.rule AND a.day = l.day
            WHERE a.fired = 1
            ORDER BY a.day DESC, a.rule
        """).fetchall()

    if not checked:
        telegram.send_message(
            settings, "История проверенных аномалий пока отсутствует."
        )
        return

    if not active:
        telegram.send_message(
            settings,
            "✅ По сохранённой истории активных аномалий нет."
        )
        return

    lines = [f"⚠️ Активные аномалии: {len(active)}"]

    for day, rule, message, hint in active:
        lines.append("")
        lines.append(f"Последнее срабатывание: {day}")
        lines.append(message or rule)

        if hint:
            lines.append(f"Рекомендация: {hint}")

    telegram.send_message(settings, "\n".join(lines))


def handle_message(
    settings: Settings, message: dict, pending: dict,
) -> None:
    chat = message.get("chat", {})
    chat_id = str(chat.get("id"))

    if chat.get("type") != "private":
        return

    if chat_id != str(settings.telegram_chat_id):
        return

    text = message.get("text", "").strip()

    if text == "/menu" or text.split()[:1] == ["/start"]:
        pending.pop(chat_id, None)
        show_menu(settings)

    elif text == "/cancel":
        pending.pop(chat_id, None)
        show_menu(settings)

    elif text == "📊 Последний отчёт":
        pending.pop(chat_id, None)
        try:
            latest_report(settings)
        except Exception:
            telegram.send_message(
                settings, "Не удалось сформировать отчёт."
            )

    elif text == "🟢 Статус системы":
        pending.pop(chat_id, None)
        try:
            send_status(settings)
        except Exception:
            telegram.send_message(
                settings, "Не удалось получить статус системы."
            )

    elif text == "📅 Отчёт за выбранную дату":
        pending[chat_id] = "report"
        telegram.send_message(
            settings,
            "Введите дату отчёта, например 24.08.2026."
        )

    elif text == "📈 Факторный анализ":
        pending[chat_id] = "factors"
        telegram.send_message(
            settings,
            "Введите дату факторного анализа, например 24.08.2026."
        )

    elif text == "⚠️ Активные аномалии":
        pending.pop(chat_id, None)
        try:
            send_anomalies(settings)
        except Exception:
            telegram.send_message(
                settings, "Не удалось получить историю аномалий."
            )

    elif chat_id in pending:
        try:
            report_date = parse_date(text)
        except ValueError:
            telegram.send_message(
                settings, "⚠️ Некорректная дата. Введите существующую дату, например 24.08.2026."
            )
            return

        if report_date > settings.history_end + timedelta(days=1):
            telegram.send_message(
                settings, f"⚠️ Дата за пределами учебной истории. Последняя доступная дата отчёта: {settings.history_end + timedelta(days=1):%d.%m.%Y}. Введите другую дату."
            )
            return

        mode = pending.pop(chat_id)

        try:
            if mode == "report":
                send_report(settings, report_date)
            else:
                send_factors(settings, report_date)
        except Exception:
            telegram.send_message(
                settings, "Не удалось обработать выбранную дату."
            )

    elif text:
        show_menu(settings)


def run_bot(settings: Settings) -> None:
    telegram.check_settings(settings)

    pending = {}
    offset = 0
    print("Бот запущен. Для остановки нажмите Ctrl+C.")

    while True:
        updates = get_updates(settings, offset)

        for update in updates:
            handle_message(settings, update.get("message", {}), pending)
            offset = update["update_id"] + 1


if __name__ == "__main__":
    try:
        run_bot(load_settings())
    except KeyboardInterrupt:
        print("\nБот остановлен.")
    except telegram.TelegramError as error:
        raise SystemExit(str(error)) from None
