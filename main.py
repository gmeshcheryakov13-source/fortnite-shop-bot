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


def entry_caption(e, name):
    """Подпись под картинкой. У наборов — полная цена (и цена со скидкой)."""
    final = e.get("finalPrice")
    regular = e.get("regularPrice")
    if e.get("bundle"):
        full = regular if regular is not None else final
        text = f"{name}\n💰 Полная цена: {full} В-баксов"
        if final is not None and regular is not None and final != regular:
            text += f"\n🔥 Сейчас: {final} В-баксов"
        return text
    return f"{name} — {entry_price(e)} В-баксов"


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


# порядок категорий в сообщении: (код типа, название, значок)
CATEGORIES = [
    ("bundle", "Наборы", "🎁"),
    ("outfit", "Костюмы", "🧑\u200d🎤"),
    ("backpack", "Рюкзаки", "🎒"),
    ("pet", "Питомцы", "🐾"),
    ("pickaxe", "Кирки", "⛏️"),
    ("glider", "Дельтапланы", "🪂"),
    ("emote", "Эмоции", "💃"),
    ("wrap", "Обёртки", "🎨"),
    ("contrail", "Следы", "✨"),
    ("loadingscreen", "Загрузочные экраны", "🖼️"),
    ("music", "Музыка в лобби", "🎵"),
    ("track", "Треки", "🎶"),
    ("car", "Машины", "🚗"),
    ("instrument", "Инструменты", "🎸"),
    ("lego", "LEGO", "🧱"),
    ("other", "Прочее", "📦"),
]
CAT_INFO = {code: (title, icon) for code, title, icon in CATEGORIES}
CAT_ORDER = {code: i for i, (code, _, _) in enumerate(CATEGORIES)}


PET_TYPES = {"pet", "petcarrier", "sidekick"}


def item_category(item):
    t = item.get("type") or {}
    code = t.get("value") or "other"
    if code in PET_TYPES:
        code = "pet"
    if code not in CAT_INFO:
        return code, t.get("displayValue") or code.capitalize(), "📦"
    title, icon = CAT_INFO[code]
    return code, title, icon


def entry_category(e):
    """Возвращает (код категории, название, значок)."""
    if e.get("bundle"):
        code = "bundle"
    elif e.get("brItems"):
        return item_category(e["brItems"][0])
    elif e.get("tracks"):
        code = "track"
    elif e.get("cars"):
        code = "car"
    elif e.get("instruments"):
        code = "instrument"
    elif e.get("legoKits"):
        code = "lego"
    else:
        code = "other"
    title, icon = CAT_INFO[code]
    return code, title, icon


def entry_set(e):
    """Название серии (например, комплект), чтобы предметы серии шли рядом."""
    if e.get("brItems"):
        st = (e["brItems"][0].get("set") or {})
        return st.get("value") or st.get("text") or ""
    return ""


def main():
    data = get_json(SHOP_URL)["data"]
    entries = data.get("entries", [])
    if not entries:
        send_text("Магазин Fortnite сегодня пуст или API вернул другой формат.")
        return

    groups = {}  # код -> {"title", "icon", "items": [...]}
    seen = set()

    def add(code, title, icon, set_name, name, caption, img):
        g = groups.setdefault(code, {"title": title, "icon": icon, "items": []})
        if img and img in seen:
            return
        if img:
            seen.add(img)
        g["items"].append((set_name, name, caption, img))

    for e in entries:
        brs = e.get("brItems") or []
        if not e.get("bundle") and len(brs) > 1:
            # несколько предметов в одной покупке: показываем каждый отдельно
            total = entry_price(e)
            for it in brs:
                code, title, icon = item_category(it)
                im = it.get("images") or {}
                img = first(im.get("featured"), im.get("icon"), entry_image(e))
                name = it.get("name") or "Предмет"
                st = (it.get("set") or {}).get("value") or ""
                caption = (
                    f"{name}\n🛍 Продаётся вместе с другими ({len(brs)} шт.), "
                    f"цена за все: {total} В-баксов"
                )
                add(code, title, icon, st, name, caption, img)
            continue
        code, title, icon = entry_category(e)
        name = entry_name(e)
        add(code, title, icon, entry_set(e), name, entry_caption(e, name), entry_image(e))

    send_text(f"🛒 Магазин Fortnite: {len(entries)} предметов")

    for code in sorted(groups, key=lambda c: CAT_ORDER.get(c, 99)):
        g = groups[code]
        items = sorted(g["items"], key=lambda x: (x[0], x[1]))
        send_text(f"{g['icon']} {g['title']} ({len(items)})")
        photos = [(img, cap) for _, name, cap, img in items if img]
        for i in range(0, len(photos), 10):
            send_album(photos[i : i + 10])
            time.sleep(PAUSE)
        no_image = [
            "• " + cap.replace("\n", " · ") for _, name, cap, img in items if not img
        ]
        if no_image:
            send_text("Без картинки:\n" + "\n".join(no_image)[:3800])


if __name__ == "__main__":
    main()
