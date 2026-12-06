import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request


def clean_token(raw):
    t = (raw or "").strip().strip("\"'")
    if "/bot" in t:
        t = t.split("/bot", 1)[1]
    if t.lower().startswith("bot"):
        t = t[3:]
    return t.split("/")[0].strip()


TOKEN = clean_token(os.environ.get("TELEGRAM_BOT_TOKEN"))
CHAT_ID = (os.environ.get("TELEGRAM_CHAT_ID") or "").strip()
SHOP_URL = "https://fortnite-api.com/v2/shop?language=ru"
HEADERS = {"User-Agent": "Mozilla/5.0 (fortnite-shop-bot)"}
PAUSE = 4  # секунд между альбомами, чтобы Telegram не ограничил отправку


def get_json(url):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def tg(method, **params):
    """Вызов Telegram API. Возвращает True/False, при 429 ждёт и повторяет."""
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    body = urllib.parse.urlencode({"chat_id": CHAT_ID, **params}).encode()
    for _ in range(3):
        try:
            with urllib.request.urlopen(url, data=body, timeout=60) as r:
                r.read()
            return True
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            if e.code == 429:
                try:
                    wait = json.loads(text)["parameters"]["retry_after"]
                except Exception:
                    wait = 10
                print(f"Telegram просит подождать {wait} с")
                time.sleep(wait + 1)
                continue
            print("TELEGRAM ERROR", e.code, text[:300])
            return False
    return False


def first(*vals):
    for v in vals:
        if v:
            return v
    return None


def entry_image(e):
    """Ищет лучшую картинку предмета в разных форматах ответа API."""
    nda = e.get("newDisplayAsset") or {}
    render = (nda.get("renderImages") or [{}])[0].get("image")
    bundle = (e.get("bundle") or {}).get("image")
    br = (e.get("brItems") or [{}])[0].get("images") or {}
    track = (e.get("tracks") or [{}])[0].get("albumArt")
    car = ((e.get("cars") or [{}])[0].get("images") or {}).get("large")
    instr = ((e.get("instruments") or [{}])[0].get("images") or {}).get("large")
    return first(render, bundle, br.get("featured"), br.get("icon"), track, car, instr)


def entry_name(e):
    if e.get("bundle"):
        return e["bundle"].get("name") or "Набор"
    for key in ("brItems", "tracks", "cars", "instruments"):
        items = e.get(key) or []
        names = [i.get("name") or i.get("title") for i in items]
        names = [n for n in names if n]
        if names:
            return ", ".join(names[:3])
    return e.get("devName") or "Предмет"


def entry_price(e):
    return e.get("finalPrice", e.get("regularPrice", "?"))


def send_album(group):
    media = [
        {"type": "photo", "media": img, "caption": cap[:1000]}
        for img, cap in group
    ]
    if tg("sendMediaGroup", media=json.dumps(media, ensure_ascii=False)):
        return
    # если альбом не прошёл (битая ссылка) — шлём по одной
    for img, cap in group:
        tg("sendPhoto", photo=img, caption=cap[:1000])
        time.sleep(1.5)


def send_text(text):
    tg("sendMessage", text=text)


def main():
    data = get_json(SHOP_URL)["data"]
    entries = data.get("entries", [])
    if not entries:
        send_text("Магазин Fortnite сегодня пуст или API вернул другой формат.")
        return

    photos, no_image, seen = [], [], set()
    for e in entries:
        name, price = entry_name(e), entry_price(e)
        img = entry_image(e)
        if img and img not in seen:
            seen.add(img)
            photos.append((img, f"{name} — {price} В-баксов"))
        elif not img:
            no_image.append(f"• {name} — {price} В-баксов")

    send_text(f"🛒 Магазин Fortnite: {len(entries)} предметов")
    for i in range(0, len(photos), 10):
        send_album(photos[i : i + 10])
        time.sleep(PAUSE)

    if no_image:
        chunk = "Без картинки:\n"
        for line in no_image:
            if len(chunk) + len(line) > 3500:
                send_text(chunk)
                chunk = ""
            chunk += line + "\n"
        send_text(chunk)


if __name__ == "__main__":
    main()
