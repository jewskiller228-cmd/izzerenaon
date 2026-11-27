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
        await message.answer("Нечего отменять.")


@dp.message(CommandStart(), F.chat.type == "private")
async def cmd_start(message: Message, command: CommandObject):
    args = command.args
    if args and args.startswith("reply_"):
        try:
            post_id = int(args.split("_")[1])
            reply_state[message.from_user.id] = post_id
            text = (
                f'↩️ Ты пишешь анонимный ответ на <a href="{post_link(post_id)}">пост #{post_id}</a>.\n\n'
                f"Отправь своё сообщение (или нажми /cancel для отмены):"
            )
            await message.answer(text, disable_web_page_preview=True)
            return
        except ValueError:
            pass

    reply_state.pop(message.from_user.id, None)
    await message.answer(WELCOME_TEXT)


@dp.message(F.chat.type == "private")
async def handle_suggestion(message: Message):
    user = message.from_user
    user_id = user.id

    if is_banned(user_id):
        await message.answer("🚫 Ты в бане и не можешь отправлять сообщения.")
        return

    now = time.time()
    if user_id in last_msg_time and (now - last_msg_time[user_id]) < COOLDOWN_SECONDS:
        left = int(COOLDOWN_SECONDS - (now - last_msg_time[user_id]))
        await message.answer(f"⏳ Не так быстро! Подожди ещё {left} сек.")
        return

    save_user(user_id, f"@{user.username}" if user.username else None, user.full_name)
    reply_post_id = reply_state.pop(user_id, 0)

    try:
        sent = await bot.copy_message(
            chat_id=ADMIN_GROUP_ID,
            from_chat_id=message.chat.id,
            message_id=message.message_id,
            reply_markup=mod_keyboard(user_id, reply_post_id),
        )
        save_msg_map(sent.message_id, user_id)
        last_msg_time[user_id] = now
        await message.answer("✅ Отправлено на модерацию!")
    except Exception as e:
        print(f"ОШИБКА ОТПРАВКИ В ГРУППУ: {e}")
        await message.answer("❌ Ошибка отправки, попробуй позже.")


@dp.message(F.chat.id == ADMIN_GROUP_ID, F.reply_to_message)
async def reply_to_author(message: Message):
    if message.text and message.text.startswith("/"):
        return

    target_user_id = get_author_by_msg(message.reply_to_message.message_id)
    if not target_user_id:
        return

    try:
        if message.text:
            await bot.send_message(
                chat_id=target_user_id,
                text=f"💬 <b>Ответ от админа:</b>\n\n{message.html_text}",
            )
        else:
            await bot.copy_message(
                chat_id=target_user_id,
                from_chat_id=message.chat.id,
                message_id=message.message_id,
            )
        await message.reply("✅ Ответ отправлен автору.")
    except Exception as e:
        await message.reply(f"❌ Не удалось отправить: {e}")


@dp.callback_query(F.data.startswith("info:"))
async def cb_info(callback: CallbackQuery):
    user_id = int(callback.data.split(":")[1])
    data = get_user(user_id)
    if data:
        username, full_name = data
        text = f"👤 Имя: {full_name}\n🔗 Юз: {username}\n🆔 ID: {user_id}"
    else:
        text = f"🆔 ID: {user_id}\n(данные не найдены)"
    await callback.answer(text, show_alert=True)


@dp.callback_query(F.data.startswith("pub:"))
async def cb_publish(callback: CallbackQuery):
    msg = callback.message
    reply_post_id = int(callback.data.split(":")[1])

    header = (
        f'↩️ <b>Ответ на <a href="{post_link(reply_post_id)}">пост #{reply_post_id}</a></b>\n\n'
        if reply_post_id
        else ""
    )

    try:
        if msg.text:
            sent = await bot.send_message(
                chat_id=CHANNEL_ID,
                text=header + msg.html_text + FOOTER,
                disable_web_page_preview=True,
            )
        elif msg.caption is not None:
            sent = await bot.copy_message(
                chat_id=CHANNEL_ID,
                from_chat_id=msg.chat.id,
                message_id=msg.message_id,
                caption=header + msg.html_text + FOOTER,
            )
        else:
            has_caption_support = bool(
                msg.photo or msg.video or msg.animation or msg.audio or msg.document
            )
            sent = await bot.copy_message(
                chat_id=CHANNEL_ID,
                from_chat_id=msg.chat.id,
                message_id=msg.message_id,
                caption=(header + FOOTER.strip()) if has_caption_support else None,
            )

        await bot.edit_message_reply_markup(
            chat_id=CHANNEL_ID,
            message_id=sent.message_id,
            reply_markup=channel_reply_keyboard(sent.message_id),
        )

        await msg.edit_reply_markup(reply_markup=None)
        await msg.reply(f"✅ Опубликовал: {callback.from_user.full_name}")
        await callback.answer("Опубликовано в канал!")
    except Exception as e:
        print(f"ОШИБКА ПУБЛИКАЦИИ В КАНАЛ: {e}")
        await callback.answer(f"Ошибка: {e}", show_alert=True)


@dp.callback_query(F.data == "del")
async def cb_delete(callback: CallbackQuery):
    await callback.message.delete()
    await callback.answer("Удалено")


@dp.callback_query(F.data.startswith("ban:"))
async def cb_ban(callback: CallbackQuery):
    user_id = int(callback.data.split(":")[1])
    ban_user(user_id)
    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.reply(
        f"🚫 Пользователь <code>{user_id}</code> забанен ({callback.from_user.full_name})."
    )
    await callback.answer("Автор забанен!")


async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    print("Бот запущен!")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
