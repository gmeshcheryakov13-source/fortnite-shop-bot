
import os
import json
import urllib.request

TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

API = "https://itemshop.gg/api/v1/shop/fortnite"
TG = f"https://api.telegram.org/bot{TOKEN}/"

def post(method, data):
    request = urllib.request.Request(
        TG + method,
        data=json.dumps(data).encode(),
        headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())

def main():
   request = urllib.request.Request(
    url,
    headers={"User-Agent": "Mozilla/5.0"}
)
    with urllib.request.urlopen(request, timeout=30) as response:
        shop = json.loads(response.read())["data"]

    date = shop.get("shopDate", "Сегодня")
    images = shop.get("images", [])

    for i, url in enumerate(images):
        caption = f"Магазин Fortnite — {date}" if i == 0 else None
        post("sendPhoto", {
            "chat_id": CHAT_ID,
            "photo": url,
            **({"caption": caption} if caption else {})
        })

    lines = [f"Магазин Fortnite — {date}\n"]
    for section in shop.get("sections", []):
        lines.append(f"\n{section.get('title', 'Предметы')}:")
        for item in section.get("items", []):
            price = item.get("price", {})
            amount = price.get("amount", "?") if isinstance(price, dict) else price
            lines.append(f"• {item.get('name', 'Без названия')} — {amount} В-баксов")

    message = ""
    for line in lines:
        if len(message) + len(line) > 3500:
            post("sendMessage", {"chat_id": CHAT_ID, "text": message})
            message = ""
        message += line + "\n"

    if message:
        post("sendMessage", {"chat_id": CHAT_ID, "text": message})

if __name__ == "__main__":
    main()
