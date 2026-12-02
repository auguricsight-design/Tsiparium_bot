"""Private editing, confirmation and publication of game rules."""

import logging
import secrets
import sqlite3
from telegram.constants import ChatType
from telegram.error import TelegramError
from database.game_db import get_game_by_id, update_game_rules
from games.permissions import _can_manage_game
from core.private_state import RULES_EDIT, FLOW_BUSY_TEXT, get_state, set_state, pop_state, has_other_flow
from core.telegram_delivery import send_text_to_chat
from games.views import (
    RULES_EDIT_PREFIX, _game_details_text, _rules_announcement,
    _rules_preview, _rules_edit_markup, _rules_edit_intro,
)
logger = logging.getLogger(__name__)


async def _game_rules_edit_callback(update, context):
    query = update.callback_query
    if not query.message or query.message.chat.type != ChatType.PRIVATE:
        await query.answer("Редагування доступне в приваті.", show_alert=True)
        return

    state = get_state(context, RULES_EDIT)
    try:
        action, token = query.data.removeprefix(RULES_EDIT_PREFIX).split(":", 1)
    except ValueError:
        await query.answer()
        return

    if not state or state["token"] != token:
        await query.answer("Ця форма вже неактивна.", show_alert=True)
        return

    if action == "cancel":
        pop_state(context, RULES_EDIT)
        await query.answer()
        await query.edit_message_text("❌ Редагування правил відмінено.")
        return

    if action != "confirm" or "new_rules" not in state:
        await query.answer()
        return

    await query.answer()
    chat_id = state["chat_id"]
    game_id = state["game_id"]
    rules = state["new_rules"]
    game = get_game_by_id(chat_id, game_id)

    if not game or game["status"] not in ("active", "pending"):
        pop_state(context, RULES_EDIT)
        await query.edit_message_text("🐔 Ця гра вже завершена або не знайдена.")
        return

    try:
        allowed = await _can_manage_game(
            game, update.effective_user, chat_id, context
        )
    except TelegramError:
        allowed = False

    if not allowed:
        pop_state(context, RULES_EDIT)
        await query.edit_message_text(
            "🐔 Редагувати правила може лише автор гри або адмін."
        )
        return

    if rules == game["rules"]:
        pop_state(context, RULES_EDIT)
        await query.edit_message_text("🐔 Правила не змінилися.")
        return

    try:
        updated = update_game_rules(
            chat_id, game_id, rules, state["previous_rules"]
        )
    except sqlite3.Error:
        logger.exception("GAME RULES UPDATE ERROR | chat_id=%s | game_id=%s", chat_id, game_id)
        await send_text_to_chat(
            context.bot, query.message.chat_id,
            "🐔 Не вдалося зберегти правила. Спробуй підтвердити ще раз."
        )
        return

    pop_state(context, RULES_EDIT)
    if not updated:
        await query.edit_message_text(
            "🐔 Гру завершено або правила вже змінилися. Відкрий редагування ще раз."
        )
        return

    try:
        await send_text_to_chat(
            context.bot, chat_id, _rules_announcement(game, rules), max_length=4096
        )
    except TelegramError:
        logger.exception("GAME RULES ANNOUNCEMENT ERROR | chat_id=%s | game_id=%s", chat_id, game_id)
        await query.edit_message_text(
            "✅ Правила збережено, але не вдалося опублікувати їх у групі."
        )
        return

    await query.edit_message_text(
        f"✅ Правила гри «{game['name']}» оновлено й опубліковано в чаті."
    )


async def start_rules_edit(message, user, context, payload):
    try:
        raw = payload.removeprefix(
            "gameeditrules_"
        )
        chat_id_text, game_id_text, requester_id_text = raw.rsplit(
            "_",
            2,
        )
        chat_id = int(chat_id_text)
        game_id = int(game_id_text)
        requester_id = int(requester_id_text)
    except (ValueError, TypeError):
        await message.reply_text(
            "Не вдалося прочитати посилання для редагування правил."
        )
        return

    if requester_id != user.id:
        await message.reply_text(
            "Це посилання створене для іншої ціпочки."
        )
        return

    game = get_game_by_id(
        chat_id,
        game_id,
    )
    if not game or game["status"] not in ("active", "pending"):
        await message.reply_text(
            "🐔 Ця гра вже завершена або не знайдена."
        )
        return

    try:
        allowed = await _can_manage_game(
            game,
            user,
            chat_id,
            context,
        )
    except TelegramError:
        allowed = False

    if not allowed:
        await message.reply_text(
            "🐔 Редагувати правила може лише автор гри або адмін."
        )
        return

    if has_other_flow(context):
        await message.reply_text(FLOW_BUSY_TEXT)
        return

    token = secrets.token_hex(8)
    await send_text_to_chat(
        context.bot, message.chat_id,
        _rules_edit_intro(game),
    )
    await message.reply_text(
        "Надішли нові правила одним повідомленням.",
        reply_markup=_rules_edit_markup(token),
    )
    set_state(context, RULES_EDIT, {
        "chat_id": chat_id,
        "game_id": game_id,
        "previous_rules": game["rules"],
        "token": token,
    })
    return


async def handle_rules_edit_message(update, context, message, rules_edit):
    if "new_rules" in rules_edit:
        await message.reply_text(
            "🐔 Підтвердь або відміни зміни в попередньому повідомленні."
        )
        return

    value = (message.text or "").strip()
    if not value:
        await message.reply_text(
            "Правила не можуть бути порожніми. Спробуй ще раз."
        )
        return

    chat_id = rules_edit["chat_id"]
    game_id = rules_edit["game_id"]
    game = get_game_by_id(chat_id, game_id)
    if not game or game["status"] not in ("active", "pending"):
        pop_state(context, RULES_EDIT)
        await message.reply_text("🐔 Ця гра вже завершена або не знайдена.")
        return

    try:
        allowed = await _can_manage_game(
            game, update.effective_user, chat_id, context
        )
    except TelegramError:
        allowed = False
    if not allowed:
        pop_state(context, RULES_EDIT)
        await message.reply_text(
            "🐔 Редагувати правила може лише автор гри або адмін."
        )
        return

    if value == game["rules"]:
        await message.reply_text(
            "🐔 Правила не змінилися. Надішли новий текст або відміни редагування."
        )
        return

    texts = (
        _game_details_text(game, value),
        _rules_preview(game, value),
        _rules_announcement(game, value),
    )
    if any(len(text.encode("utf-16-le")) // 2 > 4096 for text in texts):
        await message.reply_text(
            "🐔 Правила задовгі для одного повідомлення. Скороти текст і спробуй ще раз."
        )
        return

    token = secrets.token_hex(8)
    await message.reply_text(
        _rules_preview(game, value),
        reply_markup=_rules_edit_markup(token, confirm=True),
    )
    rules_edit["token"] = token
    rules_edit["new_rules"] = value
    return
