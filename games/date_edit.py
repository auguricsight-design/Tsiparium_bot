"""Private game editing menu, name/date changes and planned game cancellation."""

import logging
import secrets
import sqlite3
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.error import TelegramError

from config import KYIV_TZ, MAX_ACTIVE_GAMES
from core.private_state import (
    DATES_EDIT, FLOW_BUSY_TEXT, get_state, set_state, pop_state, has_other_flow,
)
from core.telegram_delivery import send_text_to_chat
from database.game_db import (
    ActiveGameLimitReached, cancel_pending_game, get_game_by_id,
    parse_game_date, update_game_dates, update_game_name,
)
from games.permissions import _can_manage_game
from games.views import GAME_EDIT_PREFIX, CIPAGAMES_GAME_PREFIX, _game_back_markup


logger = logging.getLogger(__name__)
FIELDS = ("start_at", "finish_at")
LABELS = {"start_at": "старту", "finish_at": "фінішу"}
MAX_GAME_NAME_LENGTH = 100


def _button(label, action):
    return InlineKeyboardButton(label, callback_data=GAME_EDIT_PREFIX + action)


def _details_markup(chat_id, game_id):
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(
            "⬅️ До гри", callback_data=f"{CIPAGAMES_GAME_PREFIX}{chat_id}:{game_id}",
        )
    ]])


def _date_label(value):
    date = parse_game_date(value)
    return date.strftime("%d.%m.%Y") if date else str(value or "не вказано")


def _edit_menu(chat_id, game_id, username, user_id):
    rows = [
        [_button("✏️ Редагувати назву", f"name:{chat_id}:{game_id}")],
        [InlineKeyboardButton(
            "📜 Редагувати правила",
            url=f"https://t.me/{username}?start=gameeditrules_{chat_id}_{game_id}_{user_id}",
        )],
        [_button("📅 Редагувати дати", f"dates:{chat_id}:{game_id}")],
    ]
    rows.extend(_details_markup(chat_id, game_id).inline_keyboard)
    return InlineKeyboardMarkup(rows)


def _prompt(state):
    field = FIELDS[state["step"]]
    return (
        f"📅 Поточна дата {LABELS[field]}: {_date_label(state['previous'][field])}.\n"
        f"Вкажи нову дату {LABELS[field]} у форматі ДД.ММ.РРРР "
        "або залиш поточну."
    )


def _flow_markup(state, *, confirm=False, keep=False):
    token = state["token"]
    rows = []
    if keep:
        rows.append([_button("Залишити поточну", f"keep:{token}")])
    if confirm:
        rows.append([_button("✅ Підтвердити", f"confirm:{token}")])
    rows.append([_button("❌ Відмінити", f"discard:{token}")])
    return InlineKeyboardMarkup(rows)


def _cancel_markup(token, *, final=False):
    label = "Так, остаточно скасувати гру" if final else "Так, продовжити"
    action = "cancel_final" if final else "cancel_next"
    return InlineKeyboardMarkup([
        [_button(label, f"{action}:{token}")],
        [_button("Ні, залишити гру", f"discard:{token}")],
    ])


def _changes_text(state):
    lines = []
    for field in FIELDS:
        previous = state["previous"][field]
        new = state["values"][field]
        if parse_game_date(previous) != parse_game_date(new):
            lines.append(f"Дата {LABELS[field]}: {_date_label(previous)} → {_date_label(new)}.")
    return "\n".join(lines)


def _announcement(game, state):
    lines = []
    for field in FIELDS:
        previous = state["previous"][field]
        new = state["values"][field]
        date_text = _date_label(new)
        if parse_game_date(previous) != parse_game_date(new):
            date_text = f"{_date_label(previous)} → {date_text}"
        lines.append(f"Дата {LABELS[field]}: {date_text}.")
    return (
        f"Увага, ціпи! В нас зміни\n\nГра «{game['name']}»\n"
        + "\n".join(lines)
    )


async def _authorized_game(state, user, context):
    game = get_game_by_id(state["chat_id"], state["game_id"])
    if not game or game["status"] not in ("active", "pending"):
        return None
    if not await _can_manage_game(game, user, state["chat_id"], context):
        return None
    return game


async def _advance(message, context, state, value):
    field = FIELDS[state["step"]]
    state["values"][field] = value
    if state["step"] == 0:
        state["step"] = 1
        state["token"] = secrets.token_hex(8)
        await message.reply_text(_prompt(state), reply_markup=_flow_markup(state, keep=True))
        return

    start = parse_game_date(state["values"]["start_at"])
    finish = parse_game_date(state["values"]["finish_at"])
    if not start or not finish or finish < start or finish < datetime.now(KYIV_TZ).date():
        await message.reply_text(
            "🐔 Фініш не може бути раніше старту або в минулому. "
            "Вкажи іншу дату фінішу.",
            reply_markup=_flow_markup(state, keep=True),
        )
        return

    changes = _changes_text(state)
    if not changes:
        pop_state(context, DATES_EDIT)
        await message.reply_text(
            "🐔 Дати не змінилися.",
            reply_markup=_details_markup(state["chat_id"], state["game_id"]),
        )
        return

    state["step"] = 2
    state["token"] = secrets.token_hex(8)
    await send_text_to_chat(
        context.bot, message.chat_id,
        f"📅 Перевір зміни дат гри «{state['name']}»:\n\n{changes}",
        reply_markup=_flow_markup(state, confirm=True),
    )


async def handle_date_edit_message(update, context, message, state):
    if state["action"] not in ("dates", "name") or state["step"] >= 2:
        await message.reply_text("🐔 Підтвердь або відміни зміни в попередньому повідомленні.")
        return
    if not await _authorized_game(state, update.effective_user, context):
        pop_state(context, DATES_EDIT)
        await message.reply_text("🐔 Гра недоступна або ти більше не маєш права її редагувати.")
        return

    if state["action"] == "name":
        value = (message.text or "").strip()
        if not value or len(value.splitlines()) != 1:
            await message.reply_text("🐔 Вкажи непорожню назву гри одним рядком.")
            return
        if len(value.encode("utf-16-le")) // 2 > MAX_GAME_NAME_LENGTH:
            await message.reply_text(
                f"🐔 Назва задовга. Використай не більше {MAX_GAME_NAME_LENGTH} символів."
            )
            return
        if value == state["name"]:
            await message.reply_text("🐔 Назва не змінилася. Вкажи нову назву або відміни редагування.")
            return

        token = secrets.token_hex(8)
        preview_state = dict(state, new_name=value, step=2, token=token)
        await send_text_to_chat(
            context.bot, message.chat_id,
            f"✏️ Перевір зміну назви гри:\n\n«{state['name']}» → «{value}»",
            reply_markup=_flow_markup(preview_state, confirm=True),
        )
        state.update(preview_state)
        return

    try:
        value = datetime.strptime((message.text or "").strip(), "%d.%m.%Y").strftime("%d.%m.%Y")
    except ValueError:
        await message.reply_text("🐔 Використай формат ДД.ММ.РРРР, наприклад 25.12.2026.")
        return
    await _advance(message, context, state, value)


async def _confirm(query, user, context, state):
    game = await _authorized_game(state, user, context)
    if not game:
        pop_state(context, DATES_EDIT)
        await query.answer("🐔 Гра недоступна або ти більше не маєш права її редагувати.", show_alert=True)
        return

    chat_id, game_id = state["chat_id"], state["game_id"]
    cancelling = state["action"] == "cancelgame"
    renaming = state["action"] == "name"
    if cancelling and (
        state["step"] != 2 or game["status"] != "pending"
        or any(game[field] != state["previous"][field] for field in FIELDS)
    ):
        pop_state(context, DATES_EDIT)
        await query.answer("🐔 Гра або її дати вже змінилися. Відкрий гру ще раз.", show_alert=True)
        return
    await query.answer()
    try:
        if cancelling:
            updated = cancel_pending_game(
                chat_id, game_id, state["previous"]["start_at"], state["previous"]["finish_at"],
            )
        elif renaming:
            updated = update_game_name(chat_id, game_id, state["new_name"], state["name"])
        else:
            updated = update_game_dates(
                chat_id, game_id, state["values"]["start_at"], state["values"]["finish_at"],
                state["previous"]["start_at"], state["previous"]["finish_at"],
            )
    except ActiveGameLimitReached as exc:
        # Keep the original dates and allow editing them again without touching the game.
        state["step"] = 0
        state["values"] = dict(state["previous"])
        state["token"] = secrets.token_hex(8)
        await query.edit_message_text(
            f"🐔 На {exc.check_date:%d.%m.%Y} вже зайнято "
            f"{exc.active_count}/{MAX_ACTIVE_GAMES} місць. Обери інші дати.\n\n"
            + _prompt(state), reply_markup=_flow_markup(state, keep=True),
        )
        return
    except ValueError:
        state["step"] = 1
        state["token"] = secrets.token_hex(8)
        await query.edit_message_text(
            "🐔 Дата фінішу вже в минулому або раніше старту.\n\n" + _prompt(state),
            reply_markup=_flow_markup(state, keep=True),
        )
        return
    except sqlite3.Error:
        logger.exception("GAME EDIT SAVE ERROR | chat_id=%s | game_id=%s", chat_id, game_id)
        await query.message.reply_text("🐔 Не вдалося зберегти зміни. Спробуй підтвердити ще раз.")
        return

    pop_state(context, DATES_EDIT)
    markup = _game_back_markup(chat_id) if cancelling else _details_markup(chat_id, game_id)
    if not updated:
        await query.edit_message_text(
            "🐔 Гра або її назва вже змінилися. Відкрий гру ще раз."
            if renaming else "🐔 Гра або її дати вже змінилися. Відкрий гру ще раз.",
            reply_markup=markup,
        )
        return

    if renaming:
        announcement = (
            f"Увага, ціпи! В нас зміни\n\n"
            f"Назва гри: «{state['name']}» → «{state['new_name']}»."
        )
        success = "✅ Назву гри оновлено."
    else:
        announcement = (
            f"Увага, ціпи! В нас зміни\n\nЗаплановану гру «{game['name']}» скасовано."
            if cancelling else _announcement(game, state)
        )
        success = "✅ Гру скасовано." if cancelling else "✅ Дати гри оновлено."
    try:
        await send_text_to_chat(context.bot, chat_id, announcement)
    except TelegramError:
        logger.exception("GAME EDIT ANNOUNCEMENT ERROR | chat_id=%s | game_id=%s", chat_id, game_id)
        await query.edit_message_text(
            success + " Але не вдалося опублікувати повідомлення у групі.", reply_markup=markup,
        )
        return
    await query.edit_message_text(success + " Повідомлення опубліковано в чаті.", reply_markup=markup)


async def game_edit_callback(update, context):
    query = update.callback_query
    if not query.message or query.message.chat.type != ChatType.PRIVATE:
        await query.answer("Редагування доступне в приваті.", show_alert=True)
        return

    user = update.effective_user
    raw = (query.data or "").removeprefix(GAME_EDIT_PREFIX)
    parts = raw.split(":")
    action = parts[0]

    if action in ("menu", "name", "dates", "cancelgame") and len(parts) == 3:
        try:
            chat_id, game_id = int(parts[1]), int(parts[2])
        except ValueError:
            await query.answer()
            return
        if has_other_flow(context):
            await query.answer(FLOW_BUSY_TEXT, show_alert=True)
            return
        game = await _authorized_game({"chat_id": chat_id, "game_id": game_id}, user, context)
        if not game:
            await query.answer("🐔 Редагувати гру може лише її автор або адмін.", show_alert=True)
            return
        if action == "cancelgame" and game["status"] != "pending":
            await query.answer("🐔 Скасувати можна лише заплановану гру.", show_alert=True)
            return
        await query.answer()

        if action == "menu":
            bot_info = await context.bot.get_me()
            await send_text_to_chat(
                context.bot, query.message.chat_id,
                f"✏️ Редагування гри «{game['name']}»",
                reply_markup=_edit_menu(chat_id, game_id, bot_info.username, user.id),
            )
            return

        previous = {field: game[field] for field in FIELDS}
        state = {
            "action": action, "chat_id": chat_id, "game_id": game_id, "name": game["name"],
            "previous": previous, "values": dict(previous),
            "step": 1 if action == "cancelgame" else 0, "token": secrets.token_hex(8),
        }
        if action == "cancelgame":
            await send_text_to_chat(
                context.bot, query.message.chat_id,
                f"⚠️ Підтвердження 1/2\n\nСкасувати заплановану гру «{game['name']}»?",
                reply_markup=_cancel_markup(state["token"]),
            )
        elif action == "name":
            await send_text_to_chat(
                context.bot, query.message.chat_id,
                f"✏️ Поточна назва гри: «{game['name']}».\n\nВкажи нову назву гри.",
                reply_markup=_flow_markup(state),
            )
        else:
            await query.message.reply_text(_prompt(state), reply_markup=_flow_markup(state, keep=True))
        set_state(context, DATES_EDIT, state)
        return

    state = get_state(context, DATES_EDIT)
    if len(parts) != 2 or not state or parts[1] != state["token"]:
        await query.answer("Ця форма вже неактивна.", show_alert=True)
        return

    if action == "discard":
        pop_state(context, DATES_EDIT)
        await query.answer()
        await query.edit_message_text(
            "🐔 Гру залишено без змін." if state["action"] == "cancelgame" else "❌ Зміни відмінено.",
            reply_markup=_details_markup(state["chat_id"], state["game_id"]),
        )
        return

    if action == "cancel_next" and state["action"] == "cancelgame" and state["step"] == 1:
        game = await _authorized_game(state, user, context)
        if (
            not game or game["status"] != "pending"
            or any(game[field] != state["previous"][field] for field in FIELDS)
        ):
            pop_state(context, DATES_EDIT)
            await query.answer("🐔 Гра недоступна або вже змінилася. Відкрий гру ще раз.", show_alert=True)
            return

        await query.answer()
        # Issue a new token only after the second confirmation screen is sent.
        # A replay of the first confirmation can never commit cancellation.
        token = secrets.token_hex(8)
        await send_text_to_chat(
            context.bot, query.message.chat_id,
            f"⚠️ Підтвердження 2/2\n\nТочно скасувати гру «{game['name']}»?\n"
            "Гра зникне з меню ігор, а в загальному чаті з'явиться повідомлення про скасування.",
            reply_markup=_cancel_markup(token, final=True),
        )
        state["step"] = 2
        state["token"] = token
        return

    if action == "cancel_final" and state["action"] == "cancelgame" and state["step"] == 2:
        await _confirm(query, user, context, state)
        return

    if action == "confirm" and state["action"] in ("dates", "name") and state["step"] == 2:
        await _confirm(query, user, context, state)
        return

    if action == "keep" and state["action"] == "dates" and state["step"] < 2:
        if not await _authorized_game(state, user, context):
            pop_state(context, DATES_EDIT)
            await query.answer("🐔 Гра недоступна або ти більше не маєш права її редагувати.", show_alert=True)
            return
        await query.answer()
        await _advance(query.message, context, state, state["previous"][FIELDS[state["step"]]])
        return

    await query.answer("Ця дія вже неактивна.", show_alert=True)
