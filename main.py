import json
import os
import urllib.parse
import urllib.request

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
SHOP_URL = "https://fortnite-api.com/v2/shop?language=ru"
HEADERS = {"User-Agent": "Mozilla/5.0 (fortnite-shop-bot)"}


def get_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def entry_name(e):
    if e.get("bundle"):
        return e["bundle"].get("name") or "Набор"
    items = e.get("brItems") or e.get("items") or []
    names = [i.get("name") for i in items if i.get("name")]
    if names:
        return ", ".join(names[:3])
    return e.get("devName") or "Предмет"


def build_lines(data):
    lines = []
    for e in data.get("entries", []):
        price = e.get("finalPrice", e.get("regularPrice", "?"))
        lines.append(f"• {entry_name(e)} — {price} В-баксов")
    return lines


def send(text):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    body = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": text}).encode()
    with urllib.request.urlopen(url, data=body, timeout=30) as r:
        r.read()


def main():
    data = get_json(SHOP_URL)["data"]
    lines = build_lines(data)
    if not lines:
        send("Магазин Fortnite сегодня пуст или API вернул другой формат.")
        return
    send(f"🛒 Магазин Fortnite: {len(lines)} предметов")
    chunk = ""
    for line in lines:
        if len(chunk) + len(line) > 3500:
            send(chunk)
            chunk = ""
        chunk += line + "\n"
    if chunk:
        send(chunk)


if __name__ == "__main__":
    main()
