"""Game entry points and private conversation routing."""

from telegram.constants import ChatType
from database.content_db import get_static_content
from features.cipainfo import send_cipainfo_menu
from core.telegram_helpers import send_long_message
from core.private_state import SOURCE_CHAT, RULES_EDIT, DATES_EDIT, get_state, set_state
from games.menu import (
    cipagames, cipagames_callback, cipagamelimit, game_status_refresh_job,
    send_cipagames_menu, open_private_game_details,
)
from games.creation import game_form_callback, start_game_creation, handle_game_creation_message, parse_game_start_date
from games.rules import start_rules_edit, handle_rules_edit_message
from games.permissions import _get_group_member
from games.date_edit import handle_date_edit_message


async def game_private_start(update, context):
    message = update.effective_message
    user = update.effective_user

    if not message or not user or message.chat.type != ChatType.PRIVATE:
        return

    if context.args and context.args[0] == "cipainfo":
        await send_cipainfo_menu(
            context.bot,
            message.chat_id,
        )
        return

    if (
        context.args
        and context.args[0].startswith(
            "cipagames_"
        )
    ):
        try:
            source_chat_id = int(
                context.args[0].removeprefix(
                    "cipagames_"
                )
            )
        except ValueError:
            await message.reply_text(
                "Не вдалося прочитати посилання на ігри."
            )
            return

        if not await _get_group_member(source_chat_id, user, context):
            await message.reply_text("Не вдалося підтвердити, що ти є в цьому чаті.")
            return

        set_state(context, SOURCE_CHAT, source_chat_id)

        await send_cipagames_menu(
            context.bot,
            message.chat_id,
            source_chat_id,
        )
        return

    if context.args and context.args[0] == "ciparules":
        rules_text = get_static_content(
            "ciparules"
        )
        if not rules_text:
            await message.reply_text(
                "🐔 Правила Ціпаріума поки недоступні."
            )
            return
        await send_long_message(
            message,
            rules_text,
        )
        return

    if not context.args:
        await message.reply_text(
            "Привіт! Відкрий /cipagames у групі Ціпаріума, щоб переглянути ігри або додати нову."
        )
        return

    payload = context.args[0]

    if payload.startswith("gameview_"):
        await open_private_game_details(message, user, context, payload)
        return

    if payload.startswith("gameeditrules_"):
        await start_rules_edit(message, user, context, payload)
        return

    if not payload.startswith("gameadd_"):
        await message.reply_text(
            "Це посилання не запускає форму додавання гри."
        )
        return

    await start_game_creation(message, user, context, payload)


async def game_private_message(update, context):
    message = update.effective_message
    if not message or message.chat.type != ChatType.PRIVATE:
        return

    rules_edit = get_state(context, RULES_EDIT)
    if rules_edit:
        await handle_rules_edit_message(update, context, message, rules_edit)
        return

    dates_edit = get_state(context, DATES_EDIT)
    if dates_edit:
        await handle_date_edit_message(update, context, message, dates_edit)
        return

    await handle_game_creation_message(message, context)
