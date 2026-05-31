import os
import json
import time
import datetime
import xml.etree.ElementTree as ET
from urllib.request import urlopen, Request
from urllib.error import URLError, HTTPError
import gspread
from google.oauth2.service_account import Credentials

# ── аккаунты ──────────────────────────────────────────────────────────────────
ACCOUNTS = [
    {"handle": "@w",        "username": "memsyachnie"},
    {"handle": "@ify",      "username": "memsyachnie3"},
    {"handle": "@umen", "username": "memsya4nie"},
    {"handle": "@liv",      "username": "livec6078"},
    {"handle": "@dark",   "username": "witeniteshade"},
    {"handle": "@kanas", "username": "diemchaunguuy4536"},
    {"handle": "@Nord",    "username": "memsyachn1e"},
]

HOURS = 24          # окно подсчёта пинов
SHEET_NAME = os.environ.get("SHEET_NAME", "Pinterest Monitor")


def fetch_rss(username: str) -> list[dict]:
    """Скачивает RSS-фид Pinterest и возвращает список пинов с датами."""
    url = f"https://www.pinterest.com/{username}/feed.json"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.pinterest.com/",
    }
    req = Request(url, headers=headers)
    try:
        with urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return data.get("items", [])
    except (URLError, HTTPError, json.JSONDecodeError):
        pass

    # fallback: RSS XML
    rss_url = f"https://www.pinterest.com/{username}.rss"
    req2 = Request(rss_url, headers=headers)
    try:
        with urlopen(req2, timeout=15) as resp:
            xml_data = resp.read()
        root = ET.fromstring(xml_data)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        items = []
        for item in root.findall(".//item"):
            pub = item.findtext("pubDate") or ""
            items.append({"date_published": pub})
        return items
    except Exception:
        return None   # None = ошибка запроса


def parse_date(date_str: str) -> datetime.datetime | None:
    """Пробует распарсить дату в нескольких форматах."""
    if not date_str:
        return None
    formats = [
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%SZ",
        "%a, %d %b %Y %H:%M:%S %z",
        "%a, %d %b %Y %H:%M:%S GMT",
    ]
    for fmt in formats:
        try:
            return datetime.datetime.strptime(date_str.strip(), fmt)
        except ValueError:
            continue
    return None


def count_recent_pins(items: list[dict], hours: int) -> int:
    """Считает пины за последние N часов."""
    cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours)
    count = 0
    for item in items:
        date_str = (
            item.get("date_published")
            or item.get("published_at")
            or item.get("created_at")
            or ""
        )
        dt = parse_date(date_str)
        if dt:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone.utc)
            if dt >= cutoff:
                count += 1
    return count


def get_sheet(spreadsheet_id: str):
    """Авторизуется в Google Sheets и возвращает объект таблицы."""
    creds_json = os.environ["GOOGLE_CREDENTIALS_JSON"]
    creds_data = json.loads(creds_json)
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_info(creds_data, scopes=scopes)
    client = gspread.authorize(creds)
    return client.open_by_key(spreadsheet_id)


def ensure_headers(sheet):
    """Создаёт заголовки если лист пустой."""
    if sheet.row_count == 0 or sheet.cell(1, 1).value != "Дата/время":
        headers = ["Дата/время"] + [a["handle"] for a in ACCOUNTS] + ["Всего"]
        sheet.insert_row(headers, index=1)
        # форматирование заголовка жирным
        sheet.format("1:1", {"textFormat": {"bold": True}})


def write_row(sheet, results: list[dict]):
    """Добавляет строку с результатами."""
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    pin_counts = [r["pins"] if r["pins"] is not None else "ERR" for r in results]
    total = sum(p for p in pin_counts if isinstance(p, int))
    row = [now] + pin_counts + [total]
    sheet.append_row(row, value_input_option="USER_ENTERED")


def main():
    spreadsheet_id = os.environ["SPREADSHEET_ID"]

    print(f"[{datetime.datetime.now().strftime('%H:%M:%S')}] Запуск мониторинга Pinterest")
    print(f"Окно подсчёта: {HOURS} часов | Аккаунтов: {len(ACCOUNTS)}")
    print("-" * 50)

    results = []
    for acc in ACCOUNTS:
        print(f"  Загружаю {acc['handle']} ({acc['username']})...", end=" ", flush=True)
        items = fetch_rss(acc["username"])
        if items is None:
            print("ОШИБКА")
            results.append({**acc, "pins": None})
        else:
            count = count_recent_pins(items, HOURS)
            print(f"{count} пинов за {HOURS}ч")
            results.append({**acc, "pins": count})
        time.sleep(1.5)  # пауза между запросами

    print("-" * 50)
    total = sum(r["pins"] for r in results if r["pins"] is not None)
    print(f"Итого пинов за {HOURS}ч: {total}")

    print("\nЗаписываю в Google Sheets...")
    spreadsheet = get_sheet(spreadsheet_id)

    # ищем лист или создаём
    try:
        sheet = spreadsheet.worksheet(SHEET_NAME)
    except gspread.WorksheetNotFound:
        sheet = spreadsheet.add_worksheet(title=SHEET_NAME, rows=1000, cols=20)

    ensure_headers(sheet)
    write_row(sheet, results)
    print("✓ Готово!")


if __name__ == "__main__":
    main()
