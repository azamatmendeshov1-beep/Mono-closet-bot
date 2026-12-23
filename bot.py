
import asyncio
import os
import random
import sqlite3
from pathlib import Path

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    ReplyKeyboardMarkup,
    KeyboardButton
)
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
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "data/uploads"))

DB_PATH.parent.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

if not BOT_TOKEN:
    raise RuntimeError("Установите BOT_TOKEN в Railway Variables.")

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

db.execute("""
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
)
""")

db.commit()

dp = Dispatcher()

MENU = ReplyKeyboardMarkup(
    keyboard=[
        [
            KeyboardButton(text="👗 Мой гардероб"),
            KeyboardButton(text="➕ Добавить вещь")
        ],
        [
            KeyboardButton(text="✨ Собрать образ"),
            KeyboardButton(text="🆔 Мой ID")
        ],
        [KeyboardButton(text="ℹ️ Помощь")]
    ],
    resize_keyboard=True
)

CATEGORIES = [
    "Верх",
    "Низ",
    "Обувь",
    "Верхняя одежда",
    "Платья",
    "Аксессуары"
]

pending_category = {}


def allowed(user_id: int) -> bool:
    return user_id == OWNER_ID or user_id in ALLOWED_USER_IDS


def get_setting(key: str):
    row = db.execute(
        "SELECT value FROM settings WHERE key=?",
        (key,)
    ).fetchone()

    return row["value"] if row else None


def save_setting(key: str, value: str):
    db.execute(
        """
        INSERT INTO settings(key, value)
        VALUES(?, ?)
        ON CONFLICT(key)
        DO UPDATE SET value=excluded.value
        """,
        (key, value)
    )
    db.commit()


def get_channel_id():
    value = get_setting("channel_id")
    return int(value) if value else None


def save_channel_id(chat_id: int):
    save_setting("channel_id", str(chat_id))


def get_group_id():
    value = get_setting("group_id")
    return int(value) if value else None


def save_group_id(chat_id: int):
    save_setting("group_id", str(chat_id))


# ПОДКЛЮЧЕНИЕ ГРУППЫ

@dp.message(Command("setgroup"))
async def set_group(message: Message):
    if not message.from_user or message.from_user.id != OWNER_ID:
        await message.answer("Нет доступа.")
        return

    if message.chat.type not in ("group", "supergroup"):
        await message.answer("Отправь эту команду в группе.")
        return

    save_group_id(message.chat.id)

    await message.answer(
        "Группа MONO Closet подключена! ✨"
    )


# ПРОВЕРКА РАБОТЫ В ГРУППЕ

@dp.message(Command("testgroup"))
async def test_group(message: Message):
    await message.answer(
        "MONO Closet работает в этой группе! ✨"
    )


# TELEGRAM ID

@dp.message(Command("id"))
async def show_id(message: Message):
    await message.answer(
        f"Твой Telegram ID: <code>{message.from_user.id}</code>",
        parse_mode="HTML"
    )


# ЗАПОМИНАНИЕ КАНАЛА

@dp.channel_post()
async def remember_channel(message: Message):
    save_channel_id(message.chat.id)


# СТАРТ

@dp.message(Command("start"))
async def start(message: Message):
    if not allowed(message.from_user.id):
        await message.answer(
            "Привет! Это MONO Closet.\n"
            "Доступ пока не открыт. Отправь владельцу свой ID командой /id."
        )
        return

    await message.answer(
        "Добро пожаловать в MONO Closet ✨\n"
        "Твой личный гардероб и AI-стилист в Telegram.\n\n"
        "Чтобы добавить вещь, нажми «➕ Добавить вещь».",
        reply_markup=MENU
    )


# ДОБАВЛЕНИЕ ПОЛЬЗОВАТЕЛЯ

@dp.message(Command("allow"))
async def allow_user(message: Message):
    if message.from_user.id != OWNER_ID:
        await message.answer("Команда доступна только владельцу.")
        return

    parts = (message.text or "").split()

    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /allow TELEGRAM_ID")
        return

    user_id = int(parts[1])
    ALLOWED_USER_IDS.add(user_id)

    await message.answer(
        f"Пользователь {user_id} получил доступ до перезапуска бота."
    )


# МОЙ ID

@dp.message(F.text == "🆔 Мой ID")
async def my_id(message: Message):
    await show_id(message)


# ПОМОЩЬ

@dp.message(F.text == "ℹ️ Помощь")
async def help_message(message: Message):
    await message.answer(
        "MONO Closet — личный гардероб.\n\n"
        "/id — узнать свой ID\n"
        "/wardrobe — список вещей\n"
        "/suggest — подбор образа\n"
        "/publish ID — публикация в канал\n"
        "/setgroup — подключить группу\n"
        "/testgroup — проверить работу в группе"
    )


# ГАРДЕРОБ

@dp.message(Command("wardrobe"))
@dp.message(F.text == "👗 Мой гардероб")
async def wardrobe(message: Message):
    if not allowed(message.from_user.id):
        await message.answer("Доступ пока не открыт.")
        return

    rows = db.execute(
        """
        SELECT id, category, caption
        FROM clothes
        WHERE user_id=?
        ORDER BY id DESC
        LIMIT 50
        """,
        (message.from_user.id,)
    ).fetchall()

    if not rows:
        await message.answer(
            "Гардероб пока пуст. Нажми «➕ Добавить вещь»."
        )
        return

    lines = ["Твои вещи:"]

    for row in rows:
        extra = f" — {row['caption']}" if row["caption"] else ""
        lines.append(
            f"#{row['id']} · {row['category']}{extra}"
        )

    await message.answer("\n".join(lines))


# ДОБАВИТЬ ВЕЩЬ

@dp.message(F.text == "➕ Добавить вещь")
async def add_clothes(message: Message):
    if not allowed(message.from_user.id):
        await message.answer("Доступ пока не открыт.")
        return

    keyboard = ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=category)]
            for category in CATEGORIES
        ] + [[KeyboardButton(text="Отмена")]],
        resize_keyboard=True,
        one_time_keyboard=True
    )

    await message.answer(
        "Выбери категорию вещи:",
        reply_markup=keyboard
    )


# ВЫБОР КАТЕГОРИИ

@dp.message(F.text.in_(CATEGORIES))
async def choose_category(message: Message):
    if not allowed(message.from_user.id):
        await message.answer("Доступ пока не открыт.")
        return

    pending_category[message.from_user.id] = message.text

    await message.answer(
        f"Категория: {message.text}\n"
        "Теперь отправь фотографию этой вещи."
    )


# ОТМЕНА

@dp.message(F.text == "Отмена")
async def cancel(message: Message):
    pending_category.pop(message.from_user.id, None)

    await message.answer(
        "Добавление отменено.",
        reply_markup=MENU
    )


# ПРИЁМ ФОТОГРАФИЙ

@dp.message(F.photo)
async def receive_photo(message: Message, bot: Bot):
    user_id = message.from_user.id

    if not allowed(user_id):
        await message.answer("Доступ пока не открыт.")
        return

    category = pending_category.get(user_id)

    if not category:
        await message.answer(
            "Сначала нажми «➕ Добавить вещь» и выбери категорию."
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
        f"Добавлено в гардероб ✨\n"
        f"Номер вещи: #{item_id}\n"
        f"Категория: {category}",
        reply_markup=MENU
    )

    # УВЕДОМЛЕНИЕ В ГРУППУ

    group_id = get_group_id()

    if group_id:
        try:
            await bot.send_photo(
                group_id,
                photo.file_id,
                caption=(
                    "👗 Новая вещь добавлена в MONO Closet!\n"
                    f"Категория: {category}\n"
                    f"Номер вещи: #{item_id}"
                )
            )
        except Exception as error:
            print(f"Ошибка отправки в группу: {error}")


# ПОДБОР ОБРАЗА

@dp.message(Command("suggest"))
@dp.message(F.text == "✨ Собрать образ")
async def suggest(message: Message, bot: Bot):
    if not allowed(message.from_user.id):
        await message.answer("Доступ пока не открыт.")
        return

    rows = db.execute(
        """
        SELECT id, category, file_id, caption
        FROM clothes
        WHERE user_id=?
        """,
        (message.from_user.id,)
    ).fetchall()

    if len(rows) < 2:
        await message.answer(
            "Добавь хотя бы две вещи для подбора образа."
        )
        return

    chosen = []
    used_categories = set()

    for row in rows:
        if row["category"] not in used_categories:
            chosen.append(row)
            used_categories.add(row["category"])

    random.shuffle(chosen)
    chosen = chosen[:4]

    await message.answer(
        "Вот один из вариантов сочетания:"
    )

    for row in chosen:
        await bot.send_photo(
            message.chat.id,
            row["file_id"],
            caption=(
                f"#{row['id']} · {row['category']}"
                + (f"\n{row['caption']}" if row["caption"] else "")
            )
        )

    await message.answer(
        "Это базовый автоматический подбор образа ✨",
        reply_markup=MENU
    )


# ПУБЛИКАЦИЯ В КАНАЛ

@dp.message(Command("publish"))
async def publish(message: Message, bot: Bot):
    if not allowed(message.from_user.id):
        await message.answer("Доступ пока не открыт.")
        return

    parts = (message.text or "").split()

    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /publish ID_ВЕЩИ")
        return

    channel_id = get_channel_id()

    if not channel_id:
        await message.answer(
            "Сначала добавь бота администратором в канал "
            "и опубликуй там тестовое сообщение."
        )
        return

    row = db.execute(
        """
        SELECT category, file_id, caption
        FROM clothes
        WHERE id=? AND user_id=?
        """,
        (int(parts[1]), message.from_user.id)
    ).fetchone()

    if not row:
        await message.answer("Вещь не найдена.")
        return

    caption = f"MONO Closet ✨\n{row['category']}"

    if row["caption"]:
        caption += f"\n{row['caption']}"

    await bot.send_photo(
        channel_id,
        row["file_id"],
        caption=caption
    )

    await message.answer(
        "Опубликовано в канале MONO Closet ✨"
    )


# ЗАПУСК БОТА

async def main():
    bot = Bot(token=BOT_TOKEN)

    print("MONO Closet запущен!")

    try:
        await dp.start_polling(
            bot,
            allowed_updates=dp.resolve_used_update_types()
        )
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
