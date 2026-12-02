"""Cipainfo menus and private content additions."""

import logging
import re
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, TelegramError
from database.content_db import get_static_content, append_static_content
from core.private_state import (
    INFO_SECTION, INFO_NAME, FLOW_BUSY_TEXT, get_state, clear_info,
    start_info, has_other_flow,
)
from core.telegram_delivery import send_long_message
logger = logging.getLogger(__name__)


CIPAINFO_ADD_ERROR_MESSAGE = (
    "🐔 Ой-ой, щось пішло не так із додаванням свіженького!\n\n"
    "Напиши @shalkara — нехай-но загляне в курятник 🛠️"
)


async def handle_cipainfo_add_error(
    update,
    section=None,
    submitted_text=None,
):
    user = update.effective_user
    chat = update.effective_chat

    logger.exception(
        "CIPAINFO ADD ERROR | section=%s | user_id=%s | "
        "username=%s | chat_id=%s | text=%r",
        section,
        getattr(user, "id", None),
        getattr(user, "username", None),
        getattr(chat, "id", None),
        submitted_text,
    )

    message = update.effective_message
    if message:
        await message.reply_text(
            CIPAINFO_ADD_ERROR_MESSAGE
        )


CIPAINFO_MENU_CALLBACK = "cipainfo:menu"
CIPAINFO_WISHLIST_CALLBACK = "cipainfo:wishlist"
CIPAINFO_YOUTUBE_CALLBACK = "cipainfo:youtube"
CIPAINFO_THREADS_CALLBACK = "cipainfo:threads"
CIPAINFO_RULES_CALLBACK = "cipainfo:rules"
CIPAINFO_DESIGNERS_CALLBACK = "cipainfo:designers"
CIPAINFO_ADD_FRESH_CALLBACK = "cipainfo:addfresh"
CIPAINFO_ADD_YOUTUBE_CALLBACK = "cipainfo:add:youtube"
CIPAINFO_ADD_THREADS_CALLBACK = "cipainfo:add:threads"
CIPAINFO_ADD_DESIGNERS_CALLBACK = "cipainfo:add:designers"
CIPAINFO_ADD_SECTION_KEYS = {
    CIPAINFO_ADD_YOUTUBE_CALLBACK: "cipainfo_youtube",
    CIPAINFO_ADD_THREADS_CALLBACK: "cipainfo_threads",
    CIPAINFO_ADD_DESIGNERS_CALLBACK: "cipainfo_designers",
}




def cipainfo_menu_markup():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🎁 Вішліст чату",
                callback_data=CIPAINFO_WISHLIST_CALLBACK,
            )
        ],
        [
            InlineKeyboardButton(
                "▶️ YouTube-канали учасників",
                callback_data=CIPAINFO_YOUTUBE_CALLBACK,
            )
        ],
        [
            InlineKeyboardButton(
                "🧵 Тематичні гілки чату",
                callback_data=CIPAINFO_THREADS_CALLBACK,
            )
        ],
        [
            InlineKeyboardButton(
                "🎨 Ціпи-дизайнери",
                callback_data=CIPAINFO_DESIGNERS_CALLBACK,
            )
        ],
        [
            InlineKeyboardButton(
                "📜 Правила чату",
                callback_data=CIPAINFO_RULES_CALLBACK,
            )
        ],
        [
            InlineKeyboardButton(
                "➕ Додати свіженьке",
                callback_data=CIPAINFO_ADD_FRESH_CALLBACK,
            )
        ],
    ])


def cipainfo_add_fresh_markup():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "▶️ YouTube-канали",
                callback_data=CIPAINFO_ADD_YOUTUBE_CALLBACK,
            )
        ],
        [
            InlineKeyboardButton(
                "🧵 Тематичні гілки",
                callback_data=CIPAINFO_ADD_THREADS_CALLBACK,
            )
        ],
        [
            InlineKeyboardButton(
                "🎨 Ціпи-дизайнери",
                callback_data=CIPAINFO_ADD_DESIGNERS_CALLBACK,
            )
        ],
        [
            InlineKeyboardButton(
                "⬅️ Назад до меню",
                callback_data=CIPAINFO_MENU_CALLBACK,
            )
        ],
    ])



def cipainfo_add_back_markup():
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "⬅️ Назад",
            callback_data=CIPAINFO_ADD_FRESH_CALLBACK,
        )
    ]])


def cipainfo_back_markup():
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "⬅️ Назад до меню",
            callback_data=CIPAINFO_MENU_CALLBACK,
        )
    ]])


async def cipainfo(
    update,
    context,
):
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user

    if not message or not chat or not user:
        return

    if chat.type == "private":
        await send_cipainfo_menu(
            context.bot,
            chat.id,
        )
        return

    try:
        await send_cipainfo_menu(
            context.bot,
            user.id,
        )
        await message.reply_text(
            "🐔 Надіслала корисну інформацію в особисті."
        )
    except Exception:
        bot_info = await context.bot.get_me()
        url = f"https://t.me/{bot_info.username}?start=cipainfo"
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(
                "🐔 Відкрити інформацію в приваті",
                url=url,
            )
        ]])
        await message.reply_text(
            "🐔 Щоб показати інформацію в приваті, спочатку відкрий діалог із ботом.",
            reply_markup=keyboard,
        )

async def send_cipainfo_menu(bot, chat_id):
    await bot.send_message(
        chat_id=chat_id,
        text=(
            "🐔 Корисна інформація Ціпаріуму\n\n"
            "Що саме хочеш переглянути?"
        ),
        reply_markup=cipainfo_menu_markup(),
    )


async def cipainfo_callback(update, context):
    query = update.callback_query
    if not query:
        return

    await query.answer()

    if query.data == CIPAINFO_ADD_FRESH_CALLBACK:
        clear_info(context)
        await query.edit_message_text(
            "➕ Що хочеш додати свіженького?",
            reply_markup=cipainfo_add_fresh_markup(),
        )
        return

    if query.data in {
        CIPAINFO_ADD_YOUTUBE_CALLBACK,
        CIPAINFO_ADD_THREADS_CALLBACK,
        CIPAINFO_ADD_DESIGNERS_CALLBACK,
    }:
        section_names = {
            CIPAINFO_ADD_YOUTUBE_CALLBACK: "YouTube-канали",
            CIPAINFO_ADD_THREADS_CALLBACK: "тематичні гілки",
            CIPAINFO_ADD_DESIGNERS_CALLBACK: "ціпи-дизайнери",
        }

        if has_other_flow(context, allowed=(INFO_SECTION,)):
            await query.message.reply_text(FLOW_BUSY_TEXT)
            return

        start_info(
            context, CIPAINFO_ADD_SECTION_KEYS[query.data],
            section_names[query.data],
        )

        await query.edit_message_text(
            "➕ Напишіть, що саме ви хочете додати, "
            "у такому ж стилі, як уже наявна інформація "
            f"в розділі «{section_names[query.data]}».\n\n"
            "Будь ласка, вкажіть назву або ім’я, "
            "а також посилання. Якщо потрібно — додайте "
            "короткий опис. Один новий запис краще надсилати "
            "одним повідомленням.",
            reply_markup=cipainfo_add_back_markup(),
        )
        return


    if query.data == CIPAINFO_MENU_CALLBACK:
        clear_info(context)
        await query.edit_message_text(
            "🐔 Корисна інформація Ціпаріуму\n\nЩо саме хочеш переглянути?",
            reply_markup=cipainfo_menu_markup(),
        )
        return

    mapping = {
        CIPAINFO_WISHLIST_CALLBACK: "cipainfo_wishlist",
        CIPAINFO_YOUTUBE_CALLBACK: "cipainfo_youtube",
        CIPAINFO_THREADS_CALLBACK: "cipainfo_threads",
        CIPAINFO_RULES_CALLBACK: "ciparules",
        CIPAINFO_DESIGNERS_CALLBACK: "cipainfo_designers",
    }
    key = mapping.get(query.data)
    if not key:
        return

    content = get_static_content(key) or "🐔 Цей розділ поки порожній."

    if key == "ciparules" and len(content) > 3900:
        await query.edit_message_text(
            "📜 Правила чату"
        )
        await send_long_message(
            query.message,
            content,
        )
        await query.message.reply_text(
            "⬅️ Повернутися до меню:",
            reply_markup=cipainfo_back_markup(),
        )
        return

    await query.edit_message_text(
        content,
        reply_markup=cipainfo_back_markup(),
    )


async def cipainfo_add_message(update, context):
    pending_section = get_state(context, INFO_SECTION)

    if not pending_section:
        return

    message = update.effective_message
    submitted_text = (
        message.text
        if message
        else None
    )

    try:
        if not submitted_text or not submitted_text.strip():
            await message.reply_text(
                "🐔 Тут поки нічого додавати. "
                "Надішли текст нового запису одним повідомленням."
            )
            return

        if not re.search(
            r"https?://\S+",
            submitted_text,
            flags=re.IGNORECASE,
        ):
            await message.reply_text(
                "🐔 Не бачу посилання в цьому записі.\n\n"
                "Додай, будь ласка, назву або ім’я та "
                "повне посилання, що починається з "
                "http:// або https://."
            )
            return

        section_name = get_state(context, INFO_NAME, pending_section)

        append_static_content(
            pending_section,
            submitted_text.strip(),
        )

        user = update.effective_user
        logger.info(
            "CIPAINFO ADD SUCCESS | section=%s | "
            "user_id=%s | username=%s | text=%r",
            pending_section,
            getattr(user, "id", None),
            getattr(user, "username", None),
            submitted_text.strip(),
        )

        clear_info(context)

        await message.reply_text(
            "🐔 Свіженьке додано!\n\n"
            f"Розділ: «{section_name}».",
            reply_markup=cipainfo_menu_markup(),
        )

    except (BadRequest, Forbidden, TelegramError, ValueError):
        await handle_cipainfo_add_error(
            update,
            section=pending_section,
            submitted_text=submitted_text,
        )
