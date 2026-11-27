import asyncio
import os
import sqlite3
import time
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

BOT_TOKEN = os.getenv("BOT_TOKEN")
BOT_USERNAME = "panchekibasbot"
ADMIN_GROUP_ID = -1005606285141
CHANNEL_ID = -1006091570416
CHANNEL_LINK_ID = "6091570416"
COOLDOWN_SECONDS = 60

WELCOME_TEXT = (
    "Салам! Пиши сюда свой анонимный панч или послание жителям Экибастуза.\n"
    "Всё пройдёт модерацию и залетит в канал полностью анонимно 👇"
)
FOOTER = f'\n\n📩 <a href="https://t.me/{BOT_USERNAME}">Написать панч</a>'

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

conn = sqlite3.connect("bans.db")
cur = conn.cursor()
cur.execute("CREATE TABLE IF NOT EXISTS banned (user_id INTEGER PRIMARY KEY)")
cur.execute(
    "CREATE TABLE IF NOT EXISTS users "
    "(user_id INTEGER PRIMARY KEY, username TEXT, full_name TEXT)"
)
cur.execute(
    "CREATE TABLE IF NOT EXISTS msg_map "
    "(admin_msg_id INTEGER PRIMARY KEY, user_id INTEGER)"
)
conn.commit()

last_msg_time: dict[int, float] = {}
reply_state: dict[int, int] = {}


def post_link(post_id: int) -> str:
    return f"https://t.me/c/{CHANNEL_LINK_ID}/{post_id}"


def is_banned(user_id: int) -> bool:
    cur.execute("SELECT 1 FROM banned WHERE user_id = ?", (user_id,))
    return cur.fetchone() is not None


def ban_user(user_id: int) -> None:
    cur.execute("INSERT OR IGNORE INTO banned (user_id) VALUES (?)", (user_id,))
    conn.commit()


def save_user(user_id: int, username: str | None, full_name: str) -> None:
    cur.execute(
        "INSERT OR REPLACE INTO users (user_id, username, full_name) VALUES (?, ?, ?)",
        (user_id, username or "нет юзернейма", full_name),
    )
    conn.commit()


def get_user(user_id: int) -> tuple[str, str] | None:
    cur.execute("SELECT username, full_name FROM users WHERE user_id = ?", (user_id,))
    return cur.fetchone()


def save_msg_map(admin_msg_id: int, user_id: int) -> None:
    cur.execute(
        "INSERT OR REPLACE INTO msg_map (admin_msg_id, user_id) VALUES (?, ?)",
        (admin_msg_id, user_id),
    )
    conn.commit()


def get_author_by_msg(admin_msg_id: int) -> int | None:
    cur.execute("SELECT user_id FROM msg_map WHERE admin_msg_id = ?", (admin_msg_id,))
    row = cur.fetchone()
    return row[0] if row else None


def mod_keyboard(user_id: int, reply_post_id: int = 0) -> InlineKeyboardMarkup:
    pub_text = f"✅ Опубликовать (ответ #{reply_post_id})" if reply_post_id else "✅ Опубликовать"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=pub_text, callback_data=f"pub:{reply_post_id}"),
                InlineKeyboardButton(text="❌ Удалить", callback_data="del"),
            ],
            [
                InlineKeyboardButton(text="👤 Кто автор?", callback_data=f"info:{user_id}"),
                InlineKeyboardButton(text="🚫 В бан", callback_data=f"ban:{user_id}"),
            ],
        ]
    )


def channel_reply_keyboard(post_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="💬 Ответить на этот панч",
                    url=f"https://t.me/{BOT_USERNAME}?start=reply_{post_id}",
                )
            ]
        ]
    )


@dp.message(Command("id"))
async def get_chat_id(message: Message):
    await message.reply(f"ID этого чата: <code>{message.chat.id}</code>")


@dp.channel_post(Command("id"))
async def get_channel_id(message: Message):
    await message.reply(f"ID этого канала: <code>{message.chat.id}</code>")


@dp.message(Command("cancel"), F.chat.type == "private")
async def cmd_cancel(message: Message):
    if reply_state.pop(message.from_user.id, None):
        await message.answer("❌ Ответ на пост отменён. Можешь просто написать обычный панч.")
    else:
        await message.answer("