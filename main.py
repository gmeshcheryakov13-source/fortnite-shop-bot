import json
import os
import time
from datetime import datetime, timedelta, timezone
from io import BytesIO

import requests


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
STATE_FILE = "seen.json"  # что уже присылали (хранится в репозитории)
SEND_ALL = (os.environ.get("SEND_ALL") or "").strip().lower() == "true"
PAUSE = 3  # пауза между альбомами, секунд
BLACK_BG = {"emote"}  # эти категории кладём на чёрный фон

try:
    # сколько рублей стоит 1 В-бакс; если не задано, рубли не показываем
    RATE = float((os.environ.get("RUB_PER_VBUCK") or "0").replace(",", "."))
except ValueError:
    RATE = 0.0

print(
    "DIAG: токен длина=%d, есть ':'=%s, chat_id длина=%d, курс=%s"
    % (len(TOKEN), ":" in TOKEN, len(CHAT_ID), RATE or "не задан")
)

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
CAT_INFO = {c: (t, i) for c, t, i in CATEGORIES}
CAT_ORDER = {c: n for n, (c, _, _) in enumerate(CATEGORIES)}
PET_TYPES = {"pet", "petcarrier", "sidekick"}


# ---------- Сеть ----------

def get_json(url):
    for attempt in range(1, 5):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
            r.raise_for_status()
            return r.json()
        except Exception as ex:
            print(f"Сбой при загрузке магазина ({ex}), попытка {attempt}/4")
            if attempt == 4:
                raise
            time.sleep(3 * attempt)


def tg(method, params=None, files=None):
    """Вызов Telegram. Возвращает результат или None. Повторяет при обрывах и 429."""
    params = dict(params or {}, chat_id=CHAT_ID)
    for attempt in range(1, 5):
        try:
            if files:
                form = {
                    k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v)
                    for k, v in params.items()
                }
                r = requests.post(
                    f"https://api.telegram.org/bot{TOKEN}/{method}",
                    data=form, files=files, timeout=90,
                )
            else:
                r = requests.post(
                    f"https://api.telegram.org/bot{TOKEN}/{method}", json=params, timeout=90
                )
        except requests.RequestException as ex:
            print(f"Сбой сети ({ex}), попытка {attempt}/4")
            time.sleep(3 * attempt)
            continue
        try:
            j = r.json()
        except ValueError:
            j = {}
        if r.status_code == 429:
            wait = j.get("parameters", {}).get("retry_after", 10)
            print(f"Telegram просит подождать {wait} с")
            time.sleep(wait + 1)
            continue
        if r.status_code != 200 or not j.get("ok"):
            print("TELEGRAM ERROR", method, r.status_code, str(j)[:300])
            return None
        return j.get("result") or True
    return None


def send_text(text):
    return tg("sendMessage", {"text": text[:4000]}) is not None


_bg_cache = {}


def black_background(url):
    """Картинка на чёрном фоне (JPEG-байты) или None."""
    if url in _bg_cache:
        return _bg_cache[url]
    try:
        from PIL import Image

        r = requests.get(url, headers=HEADERS, timeout=30)
        r.raise_for_status()
        im = Image.open(BytesIO(r.content)).convert("RGBA")
        im.thumbnail((1280, 1280))
        bg = Image.new("RGB", im.size, (0, 0, 0))
        bg.paste(im, mask=im.split()[3])
        out = BytesIO()
        bg.save(out, "JPEG", quality=92)
        data = out.getvalue()
    except Exception as ex:
        print("Не удалось сделать чёрный фон:", ex)
        data = None
    _bg_cache[url] = data
    return data


# ---------- Разбор магазина ----------

def first(*vals):
    for v in vals:
        if v:
            return v
    return None


def num(x):
    return x if isinstance(x, (int, float)) else 0


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def rub(n):
    """« (≈ 1 230 ₽)» если задан курс."""
    if RATE and isinstance(n, (int, float)):
        return f" (≈ {fmt(round(n * RATE))} ₽)"
    return ""


def make_tag(title):
    t = "".join(
        ch if ch.isalnum() else "_" for ch in title.replace("ё", "е").replace("Ё", "Е")
    )
    return "#" + "_".join(p for p in t.split("_") if p)


def entry_image(e):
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
        names = [i.get("name") or i.get("title") for i in (e.get(key) or [])]
        names = [n for n in names if n]
        if names:
            return ", ".join(names[:3])
    return e.get("devName") or "Предмет"


def base_of(e):
    """Постоянный id предмета (без цены)."""
    return e.get("offerId") or e.get("devName") or entry_name(e)


def entry_key(e):
    """Ключ предмета. Цена входит в ключ: скидка = «новое»."""
    return f"{base_of(e)}|{e.get('finalPrice')}"


MSK = timezone(timedelta(hours=3))


def out_info(e):
    """(добавка к подписи, добавка к строке списка): когда предмет уйдёт из магазина."""
    raw = e.get("outDate")
    if not raw:
        return "", ""
    try:
        d = datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(MSK)
    except ValueError:
        return "", ""
    return f"\n⏳ Уйдёт: {d:%d.%m в %H:%M} МСК", f" · до {d:%d.%m}"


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
    if e.get("brItems"):
        st = e["brItems"][0].get("set") or {}
        return st.get("value") or st.get("text") or ""
    return ""


def _texts(e, name):
    """(подпись под фото, строка для списка). Со скидкой показываем обе цены."""
    final, regular = e.get("finalPrice"), e.get("regularPrice")
    discount = (
        isinstance(final, (int, float))
        and isinstance(regular, (int, float))
        and final < regular
    )
    if e.get("bundle"):
        full = regular if regular is not None else final
        cap = f"{name}\n💰 Полная цена: {full} В-баксов{rub(full)}"
        line = f"{name} — {full} В-баксов{rub(full)}"
        if discount:
            cap += f"\n🔥 Сейчас: {final} В-баксов{rub(final)}"
            line += f" → сейчас {final}{rub(final)} 🔥"
        return cap, line
    price = final if final is not None else regular
    if price is None:
        price = "?"
    if discount:
        return (
            f"{name}\n🔥 Скидка! Было {regular}, сейчас {final} В-баксов{rub(final)}",
            f"{name} — было {regular}, сейчас {final}{rub(final)} 🔥",
        )
    return f"{name}\n💰 {price} В-баксов{rub(price)}", f"{name} — {price} В-баксов{rub(price)}"


def texts(e, name):
    cap, line = _texts(e, name)
    cs, ls = out_info(e)
    return cap + cs, line + ls


def build_groups(entries):
    groups = {}

    def add(code, title, icon, set_name, name, cap, line, img, price, key):
        g = groups.setdefault(
            code, {"title": title, "icon": icon, "items": [], "total": 0, "count": 0}
        )
        g["total"] += price
        g["count"] += 1
        g["items"].append(
            {
                "set": set_name, "name": name, "cap": cap, "line": line,
                "img": img, "key": key, "black": code in BLACK_BG,
            }
        )

    for e in entries:
        key = entry_key(e)
        brs = e.get("brItems") or []
        price = e.get("finalPrice", e.get("regularPrice", "?"))
        if not e.get("bundle") and len(brs) > 1:
            # несколько предметов в одной покупке: каждый отдельно, цена за все
            cs, ls = out_info(e)
            for n, it in enumerate(brs):
                code, title, icon = item_category(it)
                im = it.get("images") or {}
                img = first(im.get("featured"), im.get("icon"), entry_image(e))
                name = it.get("name") or "Предмет"
                note = f"вместе с другими ({len(brs)} шт.), цена за все: {price} В-баксов{rub(price)}"
                add(
                    code, title, icon, (it.get("set") or {}).get("value") or "", name,
                    f"{name}\n🛍 Продаётся {note}{cs}", f"{name} — {note}{ls}", img,
                    num(price) if n == 0 else 0, key,
                )
            continue
        code, title, icon = entry_category(e)
        name = entry_name(e)
        cap, line = texts(e, name)
        add(code, title, icon, entry_set(e), name, cap, line, entry_image(e), num(price), key)

    for g in groups.values():
        g["items"].sort(key=lambda x: (x["set"], x["name"]))
    return groups


# ---------- Что уже присылали ----------

def load_state():
    """{id: {"key", "name", "out"}} или None при первом запуске."""
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if "items" in data:
        return data["items"]
    out = {}  # старый формат: просто список ключей, названий нет
    for k in data.get("keys", []):
        out[k.rsplit("|", 1)[0]] = {"key": k, "name": None, "out": None}
    return out


def save_state(items):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump({"items": items}, f, ensure_ascii=False, indent=0, sort_keys=True)


# ---------- Отправка ----------

def send_one_photo(it, tag):
    cap = (it["cap"] + f"\n{tag}")[:1000]
    data = black_background(it["img"]) if it["black"] else None
    if data:
        ok = tg("sendPhoto", {"caption": cap}, files={"photo": ("item.jpg", data, "image/jpeg")})
    else:
        ok = tg("sendPhoto", {"photo": it["img"], "caption": cap})
    if ok is None:  # картинка не открылась: хотя бы текст
        return send_text(cap)
    return True


def send_album(items, tag):
    """До 10 фото одним альбомом, а под ним список цен по номерам."""
    ok = False
    if len(items) == 1:
        ok = send_one_photo(items[0], tag)
    else:
        media, files = [], {}
        for n, it in enumerate(items):
            m = {"type": "photo", "caption": (it["cap"] + f"\n{tag}")[:1000]}
            data = black_background(it["img"]) if it["black"] else None
            if data:
                files[f"f{n}"] = (f"{n}.jpg", data, "image/jpeg")
                m["media"] = f"attach://f{n}"
            else:
                m["media"] = it["img"]
            media.append(m)
        if tg("sendMediaGroup", {"media": media}, files or None) is not None:
            ok = True
        else:  # альбом не прошёл (битая ссылка): по одному
            ok = all([send_one_photo(it, tag) for it in items])
            time.sleep(1)
    lines = [f"{n}. {it['line']}" for n, it in enumerate(items, 1)]
    send_text("💰 Цены по порядку фото:\n" + "\n".join(lines) + f"\n{tag}")
    return ok


def send_removed(names, unnamed):
    """Сообщение(я) «ушло из магазина». True, если всё отправилось."""
    lines = ["• " + n for n in names]
    if unnamed:
        lines.append(f"• и ещё {unnamed} шт. (без названия)")
    ok, chunk = True, "🚪 Ушло из магазина #Ушло:\n"
    for line in lines:
        if len(chunk) + len(line) > 3500:
            ok = send_text(chunk) and ok
            chunk = "🚪 Ушло из магазина (продолжение) #Ушло:\n"
        chunk += line + "\n"
    return send_text(chunk) and ok


def main():
    entries = get_json(SHOP_URL)["data"].get("entries", [])
    if not entries:
        send_text("Магазин Fortnite сегодня пуст или API вернул другой формат.")
        return

    prev = load_state()
    prev_items = prev or {}
    meta = {}
    for e in entries:
        meta.setdefault(base_of(e), {"name": entry_name(e), "out": e.get("outDate")})
    current = set(meta)
    first_run = prev is None or SEND_ALL

    if first_run:
        new_entries = entries
    else:
        new_entries = [
            e for e in entries if prev_items.get(base_of(e), {}).get("key") != entry_key(e)
        ]

    # что осталось в магазине и уже присылалось
    new_state = {b: v for b, v in prev_items.items() if b in current}

    # что ушло из магазина
    if prev is not None:
        gone = [b for b in prev_items if b not in current]
        if len(prev_items) >= 10 and len(current) < len(prev_items) / 2:
            print("Магазин резко уменьшился, похоже на сбой API: уход не отмечаем")
            new_state.update({b: prev_items[b] for b in gone})
        elif gone:
            names = sorted(prev_items[b]["name"] for b in gone if prev_items[b].get("name"))
            unnamed = sum(1 for b in gone if not prev_items[b].get("name"))
            if not send_removed(names, unnamed):
                new_state.update({b: prev_items[b] for b in gone})  # повторим позже

    if not new_entries:
        print("Нового в магазине нет")
        save_state(new_state)
        return

    groups = build_groups(new_entries)
    order = sorted(groups, key=lambda c: CAT_ORDER.get(c, 99))
    sent_keys = set()
    send_text(
        f"🛒 Магазин Fortnite: {len(new_entries)} предметов"
        if first_run
        else f"🆕 Новое в магазине Fortnite: {len(new_entries)}"
    )

    for code in order:
        g = groups[code]
        tag = make_tag(g["title"])
        items = g["items"]
        send_text(f"{g['icon']} {g['title']} ({len(items)}) {tag}")

        with_img = [it for it in items if it["img"]]
        for i in range(0, len(with_img), 10):
            chunk = with_img[i : i + 10]
            try:
                if send_album(chunk, tag):
                    sent_keys.update(it["key"] for it in chunk)
            except Exception as ex:
                print("Пропускаю альбом из-за ошибки:", ex)
            time.sleep(PAUSE)

        no_img = [it for it in items if not it["img"]]
        if no_img:
            text = "Без картинки:\n" + "\n".join("• " + it["line"] for it in no_img)
            if send_text(text + f"\n{tag}"):
                sent_keys.update(it["key"] for it in no_img)

        send_text(
            f"💰 {g['title']}: {g['count']} шт., цена всех вместе — "
            f"{fmt(g['total'])} В-баксов{rub(g['total'])} {tag}"
        )

    # меню в конце: нажатие на хэштег показывает только этот раздел
    grand = sum(groups[c]["total"] for c in order)
    lines = [
        f"{groups[c]['icon']} {make_tag(groups[c]['title'])} — {groups[c]['count']} шт., "
        f"{fmt(groups[c]['total'])} В-баксов{rub(groups[c]['total'])}"
        for c in order
    ]
    send_text(
        "🧭 МЕНЮ. Нажми на раздел, чтобы увидеть только его:\n\n"
        + "\n".join(lines)
        + f"\n\n🛒 Всего: {fmt(grand)} В-баксов{rub(grand)}"
    )

    # запоминаем только то, что реально отправилось; остальное уйдёт в следующий раз
    for k in sent_keys:
        base = k.rsplit("|", 1)[0]
        m = meta.get(base, {})
        new_state[base] = {"key": k, "name": m.get("name") or base, "out": m.get("out")}
    save_state(new_state)


if __name__ == "__main__":
    main()
