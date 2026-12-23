

import asyncio
import os
import random
import sqlite3
import json
import urllib.request
import urllib.parse
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "0") or 0)

ALLOWED_USER_IDS = {
    int(x.strip())
    for x in os.getenv("ALLOWED_USER_IDS", "").split(",")
    if x.strip().isdigit()
}

DB_PATH = Path(os.getenv("DB_PATH", "data/mono_closet.sqlite3"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

if not BOT_TOKEN:
    raise RuntimeError("Не указан BOT_TOKEN в Railway Variables.")

if OWNER_ID == 0:
    raise RuntimeError("Не указан OWNER_ID.")

if not ALLOWED_USER_IDS:
    raise RuntimeError("Не указан ALLOWED_USER_IDS.")

db = sqlite3.connect(DB_PATH)
db.row_factory = sqlite3.Row

db.execute("""
CREATE TABLE IF NOT EXISTS clothes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    category TEXT NOT NULL,
    file_id TEXT NOT NULL,
    caption TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
)
""")
db.commit()

dp = Dispatcher()

GIRL_ID = next(iter(ALLOWED_USER_IDS))

CATEGORIES = [
    "Верх",
    "Низ",
    "Обувь",
    "Верхняя одежда",
    "Платья",
    "Аксессуары"
]

OCCASIONS = [
    "🎓 Учёба",
    "💼 Работа",
    "❤️ Свидание",
    "🚶 Прогулка",
    "🍽 Ресторан",
    "🎉 Мероприятие",
    "🏠 Повседневный образ"
]

pending_category = {}
last_outfits = {}

MENU = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="👗 Мой гардероб"),
            KeyboardButton(text="➕ Добавить вещь")
        ],
        [
            KeyboardButton(text="✨ AI-стилист"),
            KeyboardButton(text="🌦 Подбор по погоде")
        ],
        [
            KeyboardButton(text="💌 Поделиться образом"),
            KeyboardButton(text="🆔 Мой ID")
        ],
        [KeyboardButton(text="ℹ️ Помощь")]
    ],
    resize_keyboard=True
)


def is_girl(user_id):
    return user_id == GIRL_ID


def is_owner(user_id):
    return user_id == OWNER_ID


def allowed(user_id):
    return is_girl(user_id) or is_owner(user_id)


def get_keyboard(items, back=True):
    keyboard = [
        [KeyboardButton(text=item)]
        for item in items
    ]

    if back:
        keyboard.append([KeyboardButton(text="Отмена")])

    return ReplyKeyboardMarkup(
        keyboard=keyboard,
        resize_keyboard=True
    )


def get_weather():
    url = (
        "https://api.open-meteo.com/v1/forecast?"
        + urllib.parse.urlencode({
            "latitude": 47.0945,
            "longitude": 51.9238,
            "current": (
                "temperature_2m,"
                "apparent_temperature,"
                "precipitation,"
                "rain,"
                "snowfall,"
                "wind_speed_10m"
            ),
            "timezone": "Asia/Almaty"
        })
    )

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "MONO-Closet/2.0"}
    )

    with urllib.request.urlopen(request, timeout=15) as response:
        data = json.loads(response.read().decode("utf-8"))

    current = data["current"]

    return {
        "temp": current["temperature_2m"],
        "feels": current["apparent_temperature"],
        "rain": current["rain"],
        "snow": current["snowfall"],
        "precipitation": current["precipitation"],
        "wind": current["wind_speed_10m"]
    }


def weather_description(weather):
    result = []

    result.append(f"Температура: {weather['temp']}°C")
    result.append(f"Ощущается как: {weather['feels']}°C")
    result.append(f"Ветер: {weather['wind']} км/ч")

    if weather["snow"] > 0:
        result.append("❄️ Сейчас снег.")

    elif weather["rain"] > 0:
        result.append("🌧 Сейчас дождь.")

    elif weather["precipitation"] > 0:
        result.append("🌧 Есть осадки.")

    else:
        result.append("☀️ Значительных осадков нет.")

    return "\n".join(result)


def generate_outfit(user_id, weather):
    rows = db.execute(
        """
        SELECT id, category, file_id, caption
        FROM clothes
        WHERE user_id=?
        """,
        (user_id,)
    ).fetchall()

    if len(rows) < 2:
        return None, "Добавь минимум две вещи в гардероб."

    by_category = {}

    for row in rows:
        by_category.setdefault(row["category"], []).append(row)

    chosen = []

    dresses = by_category.get("Платья", [])
    tops = by_category.get("Верх", [])
    bottoms = by_category.get("Низ", [])
    shoes = by_category.get("Обувь", [])

    # Платье или верх + низ
    if dresses and (not tops or not bottoms or random.random() < 0.4):
        chosen.append(random.choice(dresses))
    else:
        if tops:
            chosen.append(random.choice(tops))

        if bottoms:
            chosen.append(random.choice(bottoms))

    # Обувь
    if shoes:
        chosen.append(random.choice(shoes))

    # Погода
    cold = weather["feels"] <= 12
    bad_weather = (
        weather["rain"] > 0
        or weather["snow"] > 0
        or weather["precipitation"] > 0
    )
    windy = weather["wind"] >= 25

    outerwear = by_category.get("Верхняя одежда", [])

    if (cold or bad_weather or windy) and outerwear:
        chosen.append(random.choice(outerwear))

    # Аксессуары
    accessories = by_category.get("Аксессуары", [])

    if accessories and random.random() < 0.7:
        chosen.append(random.choice(accessories))

    if not chosen:
        return None, "Пока недостаточно вещей для образа."

    return chosen, None


async def send_outfit(message, occasion):
    user_id = message.from_user.id

    await message.answer("✨ MONO подбирает твой образ...")

    try:
        weather = await asyncio.to_thread(get_weather)
    except Exception as error:
        print("Weather error:", error)
        await message.answer(
            "Не удалось получить погоду. "
            "Попробуй ещё раз немного позже."
        )
        return

    chosen, error = generate_outfit(user_id, weather)

    if error:
        await message.answer(error, reply_markup=MENU)
        return

    last_outfits[user_id] = {
        "items": chosen,
        "occasion": occasion,
        "weather": weather
    }

    await message.answer(
        "✨ ТВОЙ ОБРАЗ ОТ MONO\n\n"
        f"📍 Город: Атырау\n"
        f"🎯 Повод: {occasion}\n\n"
        f"🌦 Погода:\n{weather_description(weather)}\n\n"
        "👗 Рекомендации:\n"
        "Подобраны вещи из твоего личного гардероба."
    )

    for item in chosen:
        caption = (
            f"#{item['id']} · {item['category']}"
        )

        if item["caption"]:
            caption += f"\n{item['caption']}"

        await message.bot.send_photo(
            message.chat.id,
            item["file_id"],
            caption=caption
        )

    advice = []

    if weather["feels"] <= 12:
        advice.append("Совет: не забудь тёплую верхнюю одежду.")

    if weather["rain"] > 0 or weather["precipitation"] > 0:
        advice.append("Совет: учитывай вероятность осадков.")

    if weather["wind"] >= 25:
        advice.append("Совет: лучше защититься от сильного ветра.")

    if not advice:
        advice.append("Погода подходит для выбранного образа!")

    await message.answer(
        "\n".join(advice)
        + "\n\nЕсли образ понравился, можешь поделиться им с Азаматом ❤️",
        reply_markup=MENU
    )


# START

@dp.message(Command("start"))
async def start(message: Message):
    user_id = message.from_user.id

    if is_girl(user_id):
        await message.answer(
            "Добро пожаловать в MONO ✨\n\n"
            "Твой личный гардероб и стилист.\n"
            "Добавляй одежду и создавай образы!",
            reply_markup=MENU
        )

    elif is_owner(user_id):
        await message.answer(
            "MONO подключён ❤️\n\n"
            "Ты будешь получать образы, "
            "которыми поделилась девушка."
        )

    else:
        await message.answer("Доступ закрыт.")


# ID

@dp.message(Command("id"))
@dp.message(F.text == "🆔 Мой ID")
async def show_id(message: Message):
    await message.answer(
        f"Твой Telegram ID: {message.from_user.id}"
    )


# ПОМОЩЬ

@dp.message(F.text == "ℹ️ Помощь")
async def help_message(message: Message):
    if not is_girl(message.from_user.id):
        await message.answer("Доступ закрыт.")
        return

    await message.answer(
        "MONO — твой личный стилист ✨\n\n"
        "➕ Добавить вещь — загрузить одежду\n"
        "👗 Мой гардероб — список одежды\n"
        "✨ AI-стилист — подбор по поводу\n"
        "🌦 Подбор по погоде — учёт погоды\n"
        "💌 Поделиться образом — отправить образ Азамату\n"
        "/id — узнать свой ID"
    )


# ГАРДЕРОБ

@dp.message(Command("wardrobe"))
@dp.message(F.text == "👗 Мой гардероб")
async def wardrobe(message: Message):
    user_id = message.from_user.id

    if not is_girl(user_id):
        await message.answer("Доступ закрыт.")
        return

    rows = db.execute(
        """
        SELECT id, category, caption
        FROM clothes
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT 50
        """,
        (user_id,)
    ).fetchall()

    if not rows:
        await message.answer(
            "Твой гардероб пока пуст.",
            reply_markup=MENU
        )
        return

    lines = ["👗 ТВОЙ ГАРДЕРОБ\n"]

    for row in rows:
        caption = f" — {row['caption']}" if row["caption"] else ""
        lines.append(
            f"#{row['id']} · {row['category']}{caption}"
        )

    await message.answer("\n".join(lines))


# ДОБАВЛЕНИЕ

@dp.message(F.text == "➕ Добавить вещь")
async def add_clothes(message: Message):
    if not is_girl(message.from_user.id):
        await message.answer("Доступ закрыт.")
        return

    await message.answer(
        "Выбери категорию одежды:",
        reply_markup=get_keyboard(CATEGORIES)
    )


@dp.message(F.text.in_(CATEGORIES))
async def choose_category(message: Message):
    if not is_girl(message.from_user.id):
        return

    pending_category[message.from_user.id] = message.text

    await message.answer(
        f"Выбрана категория: {message.text}\n\n"
        "Теперь отправь фотографию вещи."
    )


@dp.message(F.text == "Отмена")
async def cancel(message: Message):
    pending_category.pop(message.from_user.id, None)

    await message.answer(
        "Действие отменено.",
        reply_markup=MENU
    )


# ФОТОГРАФИИ

@dp.message(F.photo)
async def receive_photo(message: Message):
    user_id = message.from_user.id

    if not is_girl(user_id):
        await message.answer("Доступ закрыт.")
        return

    category = pending_category.get(user_id)

    if not category:
        await message.answer(
            "Сначала нажми «➕ Добавить вещь»."
        )
        return

    photo = message.photo[-1]
    caption = (message.caption or "").strip()

    cur = db.execute(
        """
        INSERT INTO clothes(user_id, category, file_id, caption)
        VALUES(?, ?, ?, ?)
        """,
        (user_id, category, photo.file_id, caption)
    )

    db.commit()

    item_id = cur.lastrowid
    pending_category.pop(user_id, None)

    await message.answer(
        f"✨ Вещь добавлена!\n\n"
        f"Номер: #{item_id}\n"
        f"Категория: {category}",
        reply_markup=MENU
    )


# AI СТИЛИСТ

@dp.message(F.text == "✨ AI-стилист")
async def stylist(message: Message):
    if not is_girl(message.from_user.id):
        await message.answer("Доступ закрыт.")
        return

    await message.answer(
        "Куда ты сегодня собираешься? 💗",
        reply_markup=get_keyboard(OCCASIONS)
    )


@dp.message(F.text.in_(OCCASIONS))
async def choose_occasion(message: Message):
    if not is_girl(message.from_user.id):
        return

    await send_outfit(message, message.text)


# ПОГОДА

@dp.message(F.text == "🌦 Подбор по погоде")
async def weather_outfit(message: Message):
    if not is_girl(message.from_user.id):
        await message.answer("Доступ закрыт.")
        return

    await send_outfit(message, "На каждый день")


# ПОДЕЛИТЬСЯ ОБРАЗОМ

@dp.message(F.text == "💌 Поделиться образом")
async def share_outfit(message: Message, bot: Bot):
    user_id = message.from_user.id

    if not is_girl(user_id):
        await message.answer("Доступ закрыт.")
        return

    outfit = last_outfits.get(user_id)

    if not outfit:
        await message.answer(
            "Сначала создай образ с помощью стилиста."
        )
        return

    try:
        weather = outfit["weather"]

        await bot.send_message(
            OWNER_ID,
            "💌 Девушка поделилась образом!\n\n"
            f"🎯 Повод: {outfit['occasion']}\n"
            f"🌡 Температура: {weather['temp']}°C\n"
            f"🌬 Ощущается как: {weather['feels']}°C\n"
            "👗 Её выбранный комплект:"
        )

        for item in outfit["items"]:
            caption = f"#{item['id']} · {item['category']}"

            if item["caption"]:
                caption += f"\n{item['caption']}"

            await bot.send_photo(
                OWNER_ID,
                item["file_id"],
                caption=caption
            )

        await message.answer(
            "❤️ Готово! Образ отправлен Азамату."
        )

    except Exception as error:
        print("Share error:", error)

        await message.answer(
            "Не удалось отправить образ.\n"
            "Проверь, нажал ли Азамат /start в боте."
        )


# ЗАПУСК

async def main():
    bot = Bot(token=BOT_TOKEN)

    print("MONO 2.0 запущен!")

    try:
        await dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types()
        )
    finally:
        await bot.session.close()
        db.close()


if __name__ == "__main__":
    asyncio.run(main())
