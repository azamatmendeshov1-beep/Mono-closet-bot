import asyncio
import os
import random
import sqlite3
from pathlib import Path
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import Message, ReplyKeyboardMarkup, KeyboardButton
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
OWNER_ID = int(os.getenv("OWNER_ID", "0") or 0)
ALLOWED_USER_IDS = {
    int(x.strip()) for x in os.getenv("ALLOWED_USER_IDS", "").split(",")
    if x.strip().isdigit()
}
DB_PATH = Path(os.getenv("DB_PATH", "data/mono_closet.sqlite3"))
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", "data/uploads"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

if not BOT_TOKEN:
    raise RuntimeError("Set BOT_TOKEN in .env before starting the bot.")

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
        [KeyboardButton(text="👗 Мой гардероб"), KeyboardButton(text="➕ Добавить вещь")],
        [KeyboardButton(text="✨ Собрать образ"), KeyboardButton(text="🆔 Мой ID")],
        [KeyboardButton(text="ℹ️ Помощь")]
    ],
    resize_keyboard=True
)

CATEGORIES = ["Верх", "Низ", "Обувь", "Верхняя одежда", "Платья", "Аксессуары"]

# Temporary per-user state. For production, replace with persistent FSM storage.
pending_category = {}

def allowed(user_id: int) -> bool:
    return user_id == OWNER_ID or user_id in ALLOWED_USER_IDS
def get_channel_id():
    row = db.execute(
        "SELECT value FROM settings WHERE key='channel_id'"
    ).fetchone()
    return int(row["value"]) if row else None

def save_channel_id(chat_id: int):
    db.execute(
        "INSERT INTO settings(key,value) VALUES('channel_id',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(chat_id),)
    )
    db.commit()


def get_group_id():
    row = db.execute(
        "SELECT value FROM settings WHERE key='group_id'"
    ).fetchone()
    return int(row["value"]) if row else None
    
def save_group_id(chat_id: int):
    db.execute(
        "INSERT INTO settings(key,value) VALUES('group_id',?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(chat_id),)
    )
    db.commit()
@dp.message(Command("setgroup"))
async def set_group(message: Message):
    if message.from_user.id != OWNER_ID:
        await message.answer("Нет доступа.")
        return

    if message.chat.type not in ("group", "supergroup"):
        await message.answer("Отправь команду в группе.")
        return

    save_group_id(message.chat.id)
    await message.answer("Группа MONO Closet подключена! ✨")


@dp.message(Command("setgroup"))
async def set_group(message: Message):
    if message.from_user.id != OWNER_ID:
        return
    if message.chat.type not in ("group", "supergroup"):
        await message.answer("Эту команду нужно отправить в группе.")
        return
    save_group_id(message.chat.id)
    await message.answer("Группа MONO Closet подключена! ✨")

@dp.message(Command("id"))
async def show_id(message: Message):
    await message.answer(
        f"Твой Telegram ID: <code>{message.from_user.id}</code>\n"
        "Отправь этот номер владельцу MONO Closet для добавления доступа.",
        parse_mode="HTML"
    )

@dp.channel_post()
async def remember_channel(message: Message):
    # The bot must be an administrator in the channel.
    save_channel_id(message.chat.id)

@dp.message(Command("start"))
async def start(message: Message):
    if not allowed(message.from_user.id):
        await message.answer(
            "Привет! Это MONO Closet.\n"
            "Доступ пока не открыт. Отправь владельцу свой Telegram ID командой /id."
        )
        return
    await message.answer(
        "Добро пожаловать в MONO Closet ✨\n"
        "Твой личный гардероб и AI-стилист в Telegram.\n\n"
        "Чтобы добавить вещь, нажми «➕ Добавить вещь».",
        reply_markup=MENU
    )

@dp.message(Command("allow"))
async def allow_user(message: Message):
    if message.from_user.id != OWNER_ID:
        await message.answer("Эта команда доступна только владельцу бота.")
        return
    parts = (message.text or "").split()
    if len(parts) != 2 or not parts[1].isdigit():
        await message.answer("Формат: /allow TELEGRAM_ID")
        return
    user_id = int(parts[1])
    ALLOWED_USER_IDS.add(user_id)
    await message.answer(
        f"ID {user_id} добавлен в доступ до перезапуска. "
        "Для постоянного доступа добавь его в ALLOWED_USER_IDS в .env."
    )

@dp.message(F.text == "🆔 Мой ID")
async def my_id(message: Message):
    await show_id(message)

@dp.message(F.text == "ℹ️ Помощь")
async def help_message(message: Message):
    await message.answer(
        "MONO Closet — личный гардероб для двоих.\n"
        "• /id — узнать свой Telegram ID\n"
        "• /wardrobe — список сохранённых вещей\n"
        "• /suggest — простой подбор из сохранённых вещей\n"
        "• /publish ID — опубликовать вещь в общем канале\n\n"
        "AI-анализ фотографий и полноценная генерация образов подключаются отдельным этапом."
    )

@dp.message(Command("wardrobe"))
@dp.message(F.text == "👗 Мой гардероб")
async def wardrobe(message: Message):
    if not allowed(message.from_user.id):
        await message.answer("Доступ пока не открыт. Используй /id.")
        return
    rows = db.execute(
        "SELECT id, category, caption FROM clothes WHERE user_id=? ORDER BY id DESC LIMIT 50",
        (message.from_user.id,)
    ).fetchall()
    if not rows:
        await message.answer("Гардероб пока пуст. Нажми «➕ Добавить вещь».")
        return
    lines = ["Твои вещи:"]
    for r in rows:
        extra = f" — {r['caption']}" if r["caption"] else ""
        lines.append(f"#{r['id']} · {r['category']}{extra}")
    await message.answer("\n".join(lines))

@dp.message(F.text == "➕ Добавить вещь")
async def add_clothes(message: Message):
    if not allowed(message.from_user.id):
        await message.answer("Доступ пока не открыт. Используй /id.")
        return
    keyboard = ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=c)] for c in CATEGORIES] +
                 [[KeyboardButton(text="Отмена")]],
        resize_keyboard=True,
        one_time_keyboard=True
    )
    await message.answer("Выбери категорию вещи:", reply_markup=keyboard)

@dp.message(F.text.in_(CATEGORIES))
async def choose_category(message: Message):
    if not allowed(message.from_user.id):
        await message.answer("Доступ пока не открыт.")
        return
    pending_category[message.from_user.id] = message.text
    await message.answer(f"Категория: {message.text}\nТеперь отправь фотографию этой вещи.")

@dp.message(F.text == "Отмена")
async def cancel(message: Message):
    pending_category.pop(message.from_user.id, None)
    await message.answer("Добавление отменено.", reply_markup=MENU)

@dp.message(F.photo)
@dp.message(F.photo)
async def receive_photo(message: Message, bot: Bot):
    user_id = message.from_user.id

    if not allowed(user_id):
        await message.answer(
            "Доступ пока не открыт. Используй /id."
        )
        return

    category = pending_category.get(user_id)

    if not category:
        await message.answer(
            "Сначала нажми «➕ Добавить вещь» и выбери категорию."
        )
        return

    photo = message.photo[-1]

    file_info = await bot.get_file(photo.file_id)

    local_name = UPLOAD_DIR / (
        f"{user_id}_{photo.file_unique_id}.jpg"
    )

    await bot.download_file(
        file_info.file_path,
        destination=local_name
    )

    caption = (message.caption or "").strip()

    cur = db.execute(
        "INSERT INTO clothes(user_id,category,file_id,caption) "
        "VALUES(?,?,?,?)",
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

    group_id = get_group_id()

    if group_id:
        await bot.send_message(
            group_id,
            f"👗 Новая вещь добавлена!\n"
            f"Категория: {category}"
        )

@dp.message(Command("suggest"))
@dp.message(F.text == "✨ Собрать образ")
async def suggest(message: Message, bot: Bot):
    if not allowed(message.from_user.id):
        await message.answer("Доступ пока не открыт. Используй /id.")
        return
    rows = db.execute(
        "SELECT id, category, file_id, caption FROM clothes WHERE user_id=?",
        (message.from_user.id,)
    ).fetchall()
    if len(rows) < 2:
        await message.answer("Добавь хотя бы две вещи, чтобы попробовать собрать образ.")
        return
    chosen = []
    used_categories = set()
    for row in rows:
        if row["category"] not in used_categories:
            chosen.append(row)
            used_categories.add(row["category"])
    random.shuffle(chosen)
    chosen = chosen[:4]
    await message.answer("Вот один из вариантов сочетания из твоего гардероба:")
    for row in chosen:
        await bot.send_photo(
            message.chat.id,
            row["file_id"],
            caption=f"#{row['id']} · {row['category']}" +
                    (f"\n{row['caption']}" if row["caption"] else "")
        )
    await message.answer(
        "Это базовый автоматический подбор, не полноценный AI-стилист. "
        "Подключим анализ совместимости и персональные рекомендации следующим этапом.",
        reply_markup=MENU
    )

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
            "Пока не определён ID частного канала. Опубликуй любое тестовое сообщение "
            "в канале после добавления бота администратором, затем повтори команду."
        )
        return
    row = db.execute(
        "SELECT category, file_id, caption FROM clothes WHERE id=? AND user_id=?",
        (int(parts[1]), message.from_user.id)
    ).fetchone()
    if not row:
        await message.answer("Вещь не найдена в твоём гардеробе.")
        return
    caption = f"MONO Closet ✨\n{row['category']}"
    if row["caption"]:
        caption += f"\n{row['caption']}"
    await bot.send_photo(channel_id, row["file_id"], caption=caption)
    await message.answer("Опубликовано в канале MONO Closet ✨")

async def main():
    bot = Bot(BOT_TOKEN)
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types() + ["channel_post"])

if __name__ == "__main__":
    asyncio.run(main())
