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
PAUSE = 1.2  # пауза между сообщениями, чтобы Telegram не ограничил отправку


def get_json(url):
    for attempt in range(1, 5):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except (urllib.error.URLError, OSError) as ex:
            print(f"Сбой сети при загрузке магазина ({ex}), попытка {attempt}/4")
            if attempt == 4:
                raise
            time.sleep(3 * attempt)


def tg(method, **params):
    """Вызов Telegram API. Возвращает True/False, при 429 ждёт и повторяет."""
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    body = urllib.parse.urlencode({"chat_id": CHAT_ID, **params}).encode()
    for attempt in range(1, 5):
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
        except (urllib.error.URLError, OSError) as ex:
            print(f"Сбой сети ({ex}), попытка {attempt}/4")
            time.sleep(3 * attempt)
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


def num(x):
    return x if isinstance(x, (int, float)) else 0


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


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


BLACK_BG = {"emote"}  # категории, которые нужно класть на чёрный фон


def black_background(url):
    """Скачивает картинку и кладёт её на чёрный фон. None, если не получилось."""
    try:
        from io import BytesIO

        from PIL import Image

        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=30) as r:
            im = Image.open(BytesIO(r.read())).convert("RGBA")
        im.thumbnail((1280, 1280))
        bg = Image.new("RGB", im.size, (0, 0, 0))
        bg.paste(im, mask=im.split()[3])
        out = BytesIO()
        bg.save(out, "JPEG", quality=92)
        return out.getvalue()
    except Exception as ex:
        print("Не удалось сделать чёрный фон:", ex)
        return None


def send_photo_file(data, cap):
    try:
        import requests
    except Exception:
        return False
    url = f"https://api.telegram.org/bot{TOKEN}/sendPhoto"
    for attempt in range(1, 5):
        try:
            r = requests.post(
                url,
                data={"chat_id": CHAT_ID, "caption": cap[:1000]},
                files={"photo": ("item.jpg", data, "image/jpeg")},
                timeout=60,
            )
        except Exception as ex:
            print(f"Сбой сети ({ex}), попытка {attempt}/4")
            time.sleep(3 * attempt)
            continue
        if r.status_code == 429:
            time.sleep(r.json().get("parameters", {}).get("retry_after", 10) + 1)
            continue
        if r.status_code != 200:
            print("TELEGRAM ERROR", r.status_code, r.text[:300])
        return r.status_code == 200
    return False


def send_photo(img, cap, black=False):
    """Каждая картинка отправляется отдельно, чтобы цена была видна сразу."""
    if black:
        data = black_background(img)
        if data and send_photo_file(data, cap):
            return
    if not tg("sendPhoto", photo=img, caption=cap[:1000]):
        send_text_plain(cap)


def send_text_plain(text):
    tg("sendMessage", text=text)


def make_tag(title):
    """Хэштег из названия раздела: «Загрузочные экраны» -> #Загрузочные_экраны."""
    t = "".join(ch if ch.isalnum() else "_" for ch in title.replace("ё", "е").replace("Ё", "Е"))
    return "#" + "_".join(p for p in t.split("_") if p)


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

    def add(code, title, icon, set_name, name, caption, img, price=0):
        g = groups.setdefault(
            code, {"title": title, "icon": icon, "items": [], "total": 0, "count": 0}
        )
        g["total"] += price  # цену считаем всегда, даже если картинка повторилась
        g["count"] += 1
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
            for n, it in enumerate(brs):
                code, title, icon = item_category(it)
                im = it.get("images") or {}
                img = first(im.get("featured"), im.get("icon"), entry_image(e))
                name = it.get("name") or "Предмет"
                st = (it.get("set") or {}).get("value") or ""
                caption = (
                    f"{name}\n🛍 Продаётся вместе с другими ({len(brs)} шт.), "
                    f"цена за все: {total} В-баксов"
                )
                # цена покупки идёт в итог один раз (на первый предмет)
                add(code, title, icon, st, name, caption, img, num(total) if n == 0 else 0)
            continue
        code, title, icon = entry_category(e)
        name = entry_name(e)
        add(
            code, title, icon, entry_set(e), name,
            entry_caption(e, name), entry_image(e), num(entry_price(e)),
        )

    send_text(f"🛒 Магазин Fortnite: {len(entries)} предметов")

    order = sorted(groups, key=lambda c: CAT_ORDER.get(c, 99))
    for code in order:
        g = groups[code]
        tag = make_tag(g["title"])  # хэштег раздела: по нему работает навигация
        items = sorted(g["items"], key=lambda x: (x[0], x[1]))
        send_text(f"{g['icon']} {g['title']} ({len(items)}) {tag}")
        photos = [(img, cap + f"\n{tag}") for _, name, cap, img in items if img]
        for img, cap in photos:
            try:
                send_photo(img, cap, black=code in BLACK_BG)
            except Exception as ex:
                print("Пропускаю предмет из-за ошибки:", cap[:40], ex)
            time.sleep(PAUSE)
        no_image = [
            "• " + cap.replace("\n", " · ") for _, name, cap, img in items if not img
        ]
        if no_image:
            send_text(f"Без картинки {tag}:\n" + "\n".join(no_image)[:3800])
        send_text(
            f"💰 {g['title']}: {g['count']} шт., "
            f"цена всех вместе — {fmt(g['total'])} В-баксов {tag}"
        )

    # Меню в самом конце: открываешь чат и сразу видишь его внизу.
    # Нажатие на хэштег показывает только этот раздел.
    grand = sum(groups[c]["total"] for c in order)
    lines = [
        f"{groups[c]['icon']} {make_tag(groups[c]['title'])} — "
        f"{groups[c]['count']} шт., {fmt(groups[c]['total'])} В-баксов"
        for c in order
    ]
    send_text(
        "🧭 МЕНЮ. Нажми на раздел, чтобы увидеть только его:\n\n"
        + "\n".join(lines)
        + f"\n\n🛒 Весь магазин: {fmt(grand)} В-баксов"
    )


if __name__ == "__main__":
    main()
