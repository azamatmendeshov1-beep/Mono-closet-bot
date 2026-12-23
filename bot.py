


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

# ==========================================
# НАСТРОЙКИ
# ==========================================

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

GIRL_ID = next(iter(ALLOWED_USER_IDS))

# ==========================================
# БАЗА ДАННЫХ
# ==========================================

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

# ==========================================
# ДАННЫЕ СЕССИИ
# ==========================================

# Выбранная категория при массовой загрузке
pending_category = {}

# Сколько вещей добавлено за текущую загрузку
upload_added = {}

# Последний созданный образ
last_outfits = {}

# ==========================================
# КАТЕГОРИИ И ПОВОДЫ
# ==========================================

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

# ==========================================
# ГЛАВНОЕ МЕНЮ
# ==========================================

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
            KeyboardButton(text="📊 Статистика"),
            KeyboardButton(text="💌 Поделиться образом")
        ],
        [
            KeyboardButton(text="🆔 Мой ID"),
            KeyboardButton(text="ℹ️ Помощь")
        ]
    ],
    resize_keyboard=True
)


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


# ==========================================
# ПРОВЕРКА ДОСТУПА
# ==========================================

def is_girl(user_id):
    return user_id == GIRL_ID


def is_owner(user_id):
    return user_id == OWNER_ID


def allowed(user_id):
    return is_girl(user_id) or is_owner(user_id)


# ==========================================
# СТАТИСТИКА ГАРДЕРОБА
# ==========================================

def get_clothes_stats(user_id):
    total = db.execute(
        "SELECT COUNT(*) FROM clothes WHERE user_id=?",
        (user_id,)
    ).fetchone()[0]

    rows = db.execute(
        """
        SELECT category, COUNT(*) AS amount
        FROM clothes
        WHERE user_id=?
        GROUP BY category
        ORDER BY category
        """,
        (user_id,)
    ).fetchall()

    return total, rows


def make_stats_text(user_id):
    total, rows = get_clothes_stats(user_id)

    lines = [
        "MONO  |  МОЙ ГАРДЕРОБ",
        "",
        f"Всего вещей: {total}",
        "",
        "КОЛИЧЕСТВО ПО КАТЕГОРИЯМ"
    ]

    counts = {row["category"]: row["amount"] for row in rows}

    for category in CATEGORIES:
        lines.append(
            f"• {category}: {counts.get(category, 0)}"
        )

    return "\n".join(lines)


# ==========================================
# ПОГОДА В АТЫРАУ
# ==========================================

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
        headers={"User-Agent": "MONO-Closet/3.0"}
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
    result = [
        f"Температура: {weather['temp']}°C",
        f"Ощущается как: {weather['feels']}°C",
        f"Ветер: {weather['wind']} км/ч"
    ]

    if weather["snow"] > 0:
        result.append("❄️ Сейчас снег.")
    elif weather["rain"] > 0:
        result.append("🌧 Сейчас дождь.")
    elif weather["precipitation"] > 0:
        result.append("🌧 Есть осадки.")
    else:
        result.append("☀️ Значительных осадков нет.")

    return "\n".join(result)


# ==========================================
# ПОДБОР ОБРАЗА
# ==========================================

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

    # Платье или комплект верх + низ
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

    await message.answer(
        "MONO STUDIO\n\n"
        "Подбираю комплект из твоего гардероба..."
    )

    try:
        weather = await asyncio.to_thread(get_weather)
    except Exception as error:
        print("Weather error:", error)

        await message.answer(
            "Не удалось получить погоду. Попробуй позже.",
            reply_markup=MENU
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
        "MONO  |  YOUR LOOK\n\n"
        f"Город: Атырау\n"
        f"Повод: {occasion}\n\n"
        "ПОГОДА\n"
        f"{weather_description(weather)}\n\n"
        "ТВОЙ ОБРАЗ\n"
        "Вещи подобраны из твоего личного гардероба."
    )

    for item in chosen:
        caption = f"#{item['id']} · {item['category']}"

        if item["caption"]:
            caption += f"\n{item['caption']}"

        await message.bot.send_photo(
            message.chat.id,
            item["file_id"],
            caption=caption
        )

    advice = []

    if weather["feels"] <= 12:
        advice.append("• Рекомендуется тёплая верхняя одежда.")

    if weather["rain"] > 0 or weather["precipitation"] > 0:
        advice.append("• Учитывай вероятность осадков.")

    if weather["wind"] >= 25:
        advice.append("• Лучше защититься от сильного ветра.")

    if not advice:
        advice.append("• Погода подходит для выбранного образа.")

    await message.answer(
        "MONO NOTE\n\n"
        + "\n".join(advice)
        + "\n\nЕсли образ понравился, можешь поделиться им.",
        reply_markup=MENU
    )


# ==========================================
# START
# ==========================================

@dp.message(Command("start"))
async def start(message: Message):
    user_id = message.from_user.id

    if is_girl(user_id):
        await message.answer(
            "MONO\n"
            "PERSONAL WARDROBE STUDIO\n\n"
            "Твой гардероб. Твой стиль. Твои образы.\n\n"
            "Добавляй любимые вещи, собирай комплекты "
            "и получай рекомендации с учётом погоды.",
            reply_markup=MENU
        )

    elif is_owner(user_id):
        await message.answer(
            "MONO CONNECTED\n\n"
            "Ты будешь получать только те образы, "
            "которыми с тобой поделились."
        )

    else:
        await message.answer("Доступ закрыт.")


# ==========================================
# МОЙ ID
# ==========================================

@dp.message(Command("id"))
@dp.message(F.text == "🆔 Мой ID")
async def show_id(message: Message):
    await message.answer(
        f"Твой Telegram ID: {message.from_user.id}"
    )


# ==========================================
# ПОМОЩЬ
# ==========================================

@dp.message(F.text == "ℹ️ Помощь")
async def help_message(message: Message):
    if not is_girl(message.from_user.id):
        await message.answer("Доступ закрыт.")
        return

    await message.answer(
        "MONO STUDIO  |  HELP\n\n"
        "➕ Добавить вещь — загрузить одежду.\n"
        "👗 Мой гардероб — посмотреть список вещей.\n"
        "📊 Статистика — количество вещей по категориям.\n"
        "✨ AI-стилист — подбор образа по поводу.\n"
        "🌦 Подбор по погоде — комплект с учётом погоды.\n"
        "💌 Поделиться образом — отправить выбранный комплект.\n\n"
        "МАССОВАЯ ЗАГРУЗКА\n"
        "1. Нажми «Добавить вещь».\n"
        "2. Выбери категорию.\n"
        "3. Отправляй фотографии подряд.\n"
        "4. Когда закончишь, нажми «Готово».\n\n"
        "Для просмотра фотографии конкретной вещи:\n"
        "/item номер"
    )


# ==========================================
# СТАТИСТИКА
# ==========================================

@dp.message(Command("stats"))
@dp.message(F.text == "📊 Статистика")
async def statistics(message: Message):
    if not is_girl(message.from_user.id):
        await message.answer("Доступ закрыт.")
        return

    await message.answer(
        make_stats_text(message.from_user.id),
        reply_markup=MENU
    )


# ==========================================
# ГАРДЕРОБ
# ==========================================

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

    total = db.execute(
        "SELECT COUNT(*) FROM clothes WHERE user_id=?",
        (user_id,)
    ).fetchone()[0]

    if not rows:
        await message.answer(
            "ТВОЙ ГАРДЕРОБ\n\n"
            "Пока здесь нет вещей.\n"
            "Добавь первую вещь, чтобы начать.",
            reply_markup=MENU
        )
        return

    lines = [
        "MONO  |  MY CLOSET",
        "",
        f"Всего вещей: {total}",
        "",
        "ПОСЛЕДНИЕ ДОБАВЛЕННЫЕ"
    ]

    for row in rows:
        caption = f" — {row['caption']}" if row["caption"] else ""

        lines.append(
            f"#{row['id']} · {row['category']}{caption}"
        )

    if total > 50:
        lines.append("")
        lines.append("Показаны последние 50 вещей.")

    lines.append("")
    lines.append("Фото вещи: /item номер")

    await message.answer(
        "\n".join(lines),
        reply_markup=MENU
    )


# ==========================================
# ПРОСМОТР ФОТО ПО НОМЕРУ
# ==========================================

@dp.message(Command("item"))
async def view_item(message: Message):
    user_id = message.from_user.id

    if not is_girl(user_id):
        await message.answer("Доступ закрыт.")
        return

    parts = (message.text or "").split(maxsplit=1)

    if len(parts) < 2 or not parts[1].isdigit():
        await message.answer("Напиши номер вещи. Например: /item 15")
        return

    item_id = int(parts[1])

    item = db.execute(
        """
        SELECT id, category, file_id, caption
        FROM clothes
        WHERE id=? AND user_id=?
        """,
        (item_id, user_id)
    ).fetchone()

    if not item:
        await message.answer("Вещь не найдена.")
        return

    caption = f"#{item['id']} · {item['category']}"

    if item["caption"]:
        caption += f"\n{item['caption']}"

    await message.answer_photo(
        item["file_id"],
        caption=caption
    )


# ==========================================
# ДОБАВЛЕНИЕ ВЕЩЕЙ
# ==========================================

@dp.message(F.text == "➕ Добавить вещь")
async def add_clothes(message: Message):
    if not is_girl(message.from_user.id):
        await message.answer("Доступ закрыт.")
        return

    await message.answer(
        "MONO  |  ADD TO CLOSET\n\n"
        "Выбери категорию для загружаемых фотографий.\n"
        "Можно отправить несколько фотографий подряд.",
        reply_markup=get_keyboard(CATEGORIES)
    )


@dp.message(F.text.in_(CATEGORIES))
async def choose_category(message: Message):
    user_id = message.from_user.id

    if not is_girl(user_id):
        return

    pending_category[user_id] = message.text
    upload_added[user_id] = 0

    await message.answer(
        f"Категория: {message.text}\n\n"
        "Теперь отправляй фотографии вещей по одной "
        "или несколькими сообщениями.\n\n"
        "Когда закончишь, нажми «Готово»."
    )


# ==========================================
# ЗАВЕРШЕНИЕ МАССОВОЙ ЗАГРУЗКИ
# ==========================================

@dp.message(F.text == "Готово")
async def finish_upload(message: Message):
    user_id = message.from_user.id

    if not is_girl(user_id):
        await message.answer("Доступ закрыт.")
        return

    if user_id not in pending_category:
        await message.answer(
            "Сейчас нет активной загрузки.",
            reply_markup=MENU
        )
        return

    category = pending_category.pop(user_id)
    amount = upload_added.pop(user_id, 0)

    total, _ = get_clothes_stats(user_id)

    await message.answer(
        "MONO  |  UPLOAD COMPLETE\n\n"
        f"Категория: {category}\n"
        f"Добавлено за эту загрузку: {amount}\n"
        f"Всего вещей в гардеробе: {total}\n\n"
        "Твои вещи сохранены.",
        reply_markup=MENU
    )


# ==========================================
# ОТМЕНА
# ==========================================

@dp.message(F.text == "Отмена")
async def cancel(message: Message):
    user_id = message.from_user.id

    if not is_girl(user_id):
        await message.answer("Доступ закрыт.")
        return

    pending_category.pop(user_id, None)
    amount = upload_added.pop(user_id, 0)

    await message.answer(
        f"Загрузка завершена.\n"
        f"Добавлено вещей: {amount}",
        reply_markup=MENU
    )


# ==========================================
# ПРИЁМ ФОТОГРАФИЙ
# ==========================================

@dp.message(F.photo)
async def receive_photo(message: Message):
    user_id = message.from_user.id

    if not is_girl(user_id):
        await message.answer("Доступ закрыт.")
        return

    category = pending_category.get(user_id)

    if not category:
        await message.answer(
            "Сначала нажми «➕ Добавить вещь» "
            "и выбери категорию."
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

    upload_added[user_id] = upload_added.get(user_id, 0) + 1
    amount = upload_added[user_id]

    # Чтобы не отправлять сотни сообщений при загрузке
    if amount == 1 or amount % 10 == 0:
        await message.answer(
            f"Вещь сохранена: #{item_id}\n"
            f"Добавлено в этой загрузке: {amount}\n\n"
            "Можешь отправлять следующую фотографию.\n"
            "Для завершения нажми «Готово»."
        )


# ==========================================
# СТИЛИСТ
# ==========================================

@dp.message(F.text == "✨ AI-стилист")
async def stylist(message: Message):
    if not is_girl(message.from_user.id):
        await message.answer("Доступ закрыт.")
        return

    await message.answer(
        "MONO STYLIST\n\n"
        "Для какого случая создаём образ?",
        reply_markup=get_keyboard(OCCASIONS)
    )


@dp.message(F.text.in_(OCCASIONS))
async def choose_occasion(message: Message):
    if not is_girl(message.from_user.id):
        return

    await send_outfit(message, message.text)


# ==========================================
# ПОДБОР ПО ПОГОДЕ
# ==========================================

@dp.message(F.text == "🌦 Подбор по погоде")
async def weather_outfit(message: Message):
    if not is_girl(message.from_user.id):
        await message.answer("Доступ закрыт.")
        return

    await send_outfit(message, "На каждый день")


# ==========================================
# ПОДЕЛИТЬСЯ ОБРАЗОМ
# ==========================================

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
            "MONO  |  SHARED LOOK\n\n"
            "Девушка поделилась своим образом.\n\n"
            f"Повод: {outfit['occasion']}\n"
            f"Температура: {weather['temp']}°C\n"
            f"Ощущается как: {weather['feels']}°C\n\n"
            "Выбранный комплект:"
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
            "Образ отправлен Азамату.\n"
            "Спасибо, что поделилась!",
            reply_markup=MENU
        )

    except Exception as error:
        print("Share error:", error)

        await message.answer(
            "Не удалось отправить образ.\n\n"
            "Проверь, нажал ли Азамат /start в боте."
        )


# ==========================================
# НЕИЗВЕСТНЫЕ КОМАНДЫ
# ==========================================

@dp.message()
async def unknown_message(message: Message):
    if not allowed(message.from_user.id):
        await message.answer("Доступ закрыт.")
        return

    if is_owner(message.from_user.id):
        await message.answer(
            "MONO подключён.\n"
            "Образы появятся здесь, когда ими поделятся."
        )
        return

    await message.answer(
        "Не совсем понял команду.\n"
        "Используй кнопки главного меню.",
        reply_markup=MENU
    )


# ==========================================
# ЗАПУСК
# ==========================================

async def main():
    bot = Bot(token=BOT_TOKEN)

    print("MONO PREMIUM 3.0 запущен!")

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

