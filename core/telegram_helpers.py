"""Common Telegram chat and permission helpers."""

from datetime import datetime
from telegram.constants import ChatMemberStatus
from telegram.ext import ContextTypes
from config import KYIV_TZ
from core.telegram_delivery import send_long_message, send_long_message_to_chat


GROUP_ONLY_MESSAGE = (
    "🐔 Цю команду потрібно викликати в групі Ціпаріума."
)


def is_private_chat(update):
    chat = update.effective_chat
    return bool(chat and chat.type == "private")


async def require_group_chat(update):
    if is_private_chat(update):
        if update.effective_message:
            await update.effective_message.reply_text(
                GROUP_ONLY_MESSAGE
            )
        return False
    return True


def human_log_time():
    return datetime.now(
        KYIV_TZ
    ).strftime("%d.%m.%Y %H:%M:%S")


async def is_chat_admin(
    chat_id,
    user_id,
    context: ContextTypes.DEFAULT_TYPE,
):
    member = await context.bot.get_chat_member(
        chat_id=chat_id,
        user_id=user_id,
    )

    return member.status in (
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.OWNER,
    )
