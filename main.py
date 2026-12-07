
import os
import json
import asyncio
import aiohttp
from pathlib import Path
from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message, InputMediaPhoto
from aiogram.utils.keyboard import ReplyKeyboardBuilder

TOKEN = os.getenv("BOT_TOKEN")

API_URL = "https://fortnite-api.com/v2/shop"
STATE_FILE = Path("seen_items.json")

bot = Bot(token=TOKEN)
dp = Dispatcher()

USD_TO_RUB = 80  # Временно, позже подключим актуальный курс


def load_seen():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return []


def save_seen(items):
    STATE_FILE.write_text(
        json.dumps(items, ensure_ascii=False)
    )


async def get_shop():
    async with aiohttp.ClientSession() as session:
        async with session.get(API_URL) as response:
            response.raise_for_status()
            return await response.json()


def get_items(data):
    entries = data.get("data", {}).get("entries", [])
    result = []

    for entry in entries:
        items = entry.get("brItems", [])

        for item in items:
            name = item.get("name", "Неизвестный предмет")
            images = item.get("images", {})
            image = images.get("icon")

            price = entry.get("finalPrice", 0)
            regular = entry.get("regularPrice", price)

            result.append({
                "id": item.get("id", name),
                "name": name,
                "image": image,
                "price": price,
                "regular": regular
            })

    return result


def rubles(vbucks):
    return round(vbucks * USD_TO_RUB / 100)


def item_caption(item):
    price = item["price"]
    regular = item["regular"]

    text = (
        f"🎮 {item['name']}\n"
        f"💰 Цена: {price} V-Bucks\n"
        f"🇷🇺 Примерно: {rubles(price)} ₽"
    )

    if regular > price:
        discount = round((regular - price) / regular * 100)
        text += (
            f"\n🔥 Скидка: {discount}%"
            f"\nСтарая цена: {regular} V-Bucks"
        )

    return text


def menu():
    builder = ReplyKeyboardBuilder()
    builder.button(text="🎁 Наборы")
    builder.button(text="🐾 Питомцы")
    builder.button(text="🆕 Новинки")
    builder.button(text="🔄 Обновить")
    builder.adjust(2, 2)
    return builder.as_markup(resize_keyboard=True)


async def send_items(message, items):
    if not items:
        await message.answer("Товаров пока нет.")
        return

    for start in range(0, len(items), 10):
        group = items[start:start + 10]
        media = []

        for item in group:
            if item["image"]:
                media.append(
                    InputMediaPhoto(
                        media=item["image"],
                        caption=item_caption(item)
                    )
                )

        if media:
            await message.answer_media_group(media)


@dp.message(Command("start"))
async def start(message: Message):
    await message.answer(
        "🎮 Fortnite Shop Tracker\n\n"
        "Я отслеживаю товары Fortnite и сообщаю о новинках!",
        reply_markup=menu()
    )


@dp.message(Command("наборы"))
@dp.message(lambda m: m.text == "🎁 Наборы")
async def bundles(message: Message):
    await message.answer(
        "🎁 Раздел наборов пока требует отдельного фильтра API."
    )


@dp.message(Command("питомцы"))
@dp.message(lambda m: m.text == "🐾 Питомцы")
async def pets(message: Message):
    await message.answer(
        "🐾 Раздел питомцев пока требует отдельного фильтра API."
    )


@dp.message(Command("новинки"))
@dp.message(lambda m: m.text == "🆕 Новинки")
async def new_items(message: Message):
    try:
        data = await get_shop()
        items = get_items(data)
        seen = set(load_seen())

        fresh = [
            item for item in items
            if item["id"] not in seen
        ]

        if fresh:
            await send_items(message, fresh)
        else:
            await message.answer("🆕 Новых товаров нет.")

    except Exception as e:
        await message.answer(f"Ошибка: {e}")


@dp.message(Command("обновить"))
@dp.message(lambda m: m.text == "🔄 Обновить")
async def update(message: Message):
    await message.answer("🔄 Проверяю магазин...")

    try:
        data = await get_shop()
        items = get_items(data)
        await send_items(message, items)
    except Exception as e:
        await message.answer(f"Ошибка: {e}")


async def scanner():
    while True:
        try:
            data = await get_shop()
            items = get_items(data)

            seen = set(load_seen())
            fresh = [
                item for item in items
                if item["id"] not in seen
            ]

            if fresh:
                for user_id in SUBSCRIBERS:
                    await send_items_to_user(user_id, fresh)

            save_seen([item["id"] for item in items])

        except Exception as e:
            print("Ошибка сканирования:", e)

        await asyncio.sleep(300)


SUBSCRIBERS = set()


async def send_items_to_user(user_id, items):
    for start in range(0, len(items), 10):
        group = items[start:start + 10]
        media = [
            InputMediaPhoto(
                media=item["image"],
                caption=item_caption(item)
            )
            for item in group if item["image"]
        ]

        if media:
            await bot.send_media_group(user_id, media)


async def main():
    if not TOKEN:
        raise RuntimeError("Укажи BOT_TOKEN в переменных окружения")

    asyncio.create_task(scanner())
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
