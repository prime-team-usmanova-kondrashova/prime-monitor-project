"""Внешние источники: курс ЦБ и праздники на дату отчёта.

Зачем они руководителю ПРАЙМ:
* Курс ЦБ (USD, EUR) — помогает понять, связано ли движение выручки и среднего
  платежа с рынком (ослабление рубля, подорожание зарубежного контента) или с нами.
* Праздники — объясняют провалы и всплески в «обычные» дни недели. Без них
  1 января и 8 марта выглядят как аномалии.

Обязательные требования:
* тайм-аут и повторная попытка при ошибке;
* ошибки обращения пишутся в журнал;
* источник недоступен → None, а отчёт строится дальше с пометкой;
* данные на дату исторического отчёта, а не на сегодня.
"""

import logging
import xml.etree.ElementTree as ET
from datetime import date

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from prime.config import Settings

log = logging.getLogger(__name__)

CBR_URL = "https://www.cbr.ru/scripts/XML_daily.asp"
HOLIDAYS_URL = "https://date.nager.at/api/v3/PublicHolidays/{year}/RU"
CURRENCIES = ("USD", "EUR")


def make_session(settings: Settings) -> requests.Session:
    """Сессия с повторами: 1 c, 2 c, 4 c … на сетевые ошибки и 429/5xx."""
    retry = Retry(
        total=settings.http_retries,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    session.headers["User-Agent"] = "prime-monitoring (student project)"
    return session


def _get(session: requests.Session, url: str, params: dict, timeout: float) -> requests.Response | None:
    try:
        resp = session.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        return resp
    except requests.RequestException as exc:
        log.error("Внешний источник недоступен: %s → %s", url, type(exc).__name__)
        log.info("Подробности ошибки %s %s: %s", url, params, exc)
        return None


def parse_cbr(content: bytes) -> dict:
    """XML ЦБ → {'rate_date': date, 'USD': 91.23, 'EUR': 99.87}."""
    root = ET.fromstring(content)  # кодировка windows-1251 указана в самом XML
    d, m, y = root.attrib["Date"].split(".")
    rates: dict = {"rate_date": date(int(y), int(m), int(d))}
    for valute in root.findall("Valute"):
        code = valute.findtext("CharCode")
        if code in CURRENCIES:
            value = float(valute.findtext("Value").replace(",", "."))
            rates[code] = round(value / int(valute.findtext("Nominal")), 4)
    return rates


def cbr_rates(day: date, settings: Settings, session: requests.Session | None = None) -> dict | None:
    """Курсы ЦБ, действовавшие в день day. None — источник недоступен.

    На выходные ЦБ отдаёт последний установленный курс, его дата — в rate_date.
    """
    session = session or make_session(settings)
    resp = _get(session, CBR_URL, {"date_req": day.strftime("%d/%m/%Y")}, settings.http_timeout)
    if resp is None:
        return None
    try:
        rates = parse_cbr(resp.content)
    except (ET.ParseError, KeyError, ValueError, TypeError) as exc:
        log.error("Не разобрали ответ ЦБ за %s: %s", day, exc)
        return None
    log.info("Курс ЦБ на %s: %s", day, rates)
    return rates


def holiday(day: date, settings: Settings, session: requests.Session | None = None) -> str | None | bool:
    """Название праздника, None — обычный день, False — источник недоступен."""
    session = session or make_session(settings)
    resp = _get(session, HOLIDAYS_URL.format(year=day.year), {}, settings.http_timeout)
    if resp is None:
        return False
    try:
        holidays = {h["date"]: h.get("localName") or h["name"] for h in resp.json()}
    except (ValueError, KeyError, TypeError) as exc:
        log.error("Не разобрали праздники за %s: %s", day.year, exc)
        return False
    name = holidays.get(day.isoformat())
    log.info("Праздник %s: %s", day, name or "нет")
    return name


def context_for(day: date, settings: Settings) -> dict:
    """Всё внешнее на день day. Никогда не падает: недоступное помечается."""
    session = make_session(settings)
    rates = cbr_rates(day, settings, session)
    hol = holiday(day, settings, session)
    return {
        "usd": rates.get("USD") if rates else None,
        "eur": rates.get("EUR") if rates else None,
        "rate_date": rates["rate_date"].isoformat() if rates else None,
        "holiday": hol or None,
        "holidays_ok": hol is not False,
        "external_ok": rates is not None and hol is not False,
    }
