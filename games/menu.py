"""Game menu, browsing, completion and limits."""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.error import TelegramError
from config import MAX_ACTIVE_GAMES
from core.private_state import SOURCE_CHAT, get_state, set_state
from database.game_db import (
    refresh_game_statuses, mark_game_completed, get_game_by_id,
    get_active_games_count, get_known_chat_ids, get_unfinished_games,
)
from core.telegram_helpers import is_chat_admin
from games.permissions import _can_manage_game, _get_group_member
from core.telegram_delivery import send_text_to_chat
from games.rules import _game_rules_edit_callback
from games.views import (
    CIPAGAMES_MENU_PREFIX, CIPAGAMES_GAME_PREFIX, CIPAGAMES_LIMIT_PREFIX,
    CIPAGAMES_FINISH_PREFIX, CIPAGAMES_ADMIN_LIST_PREFIX, CIPAGAMES_ADMIN_MENU_PREFIX,
    RULES_EDIT_PREFIX, _cipagames_markup, _cipagames_menu_text,
    _game_details_text,
    _game_back_markup, _game_detail_markup,
    _game_limit_text, _game_finished_text,
)


async def game_status_refresh_job(context):
    refresh_game_statuses()


async def send_cipagames_menu(
    bot,
    target_chat_id,
    source_chat_id,
):
    games_list = get_unfinished_games(source_chat_id)
    bot_info = await bot.get_me()

    await bot.send_message(
        chat_id=target_chat_id,
        text=_cipagames_menu_text(games_list),
        reply_markup=_cipagames_markup(
            games_list,
            source_chat_id,
            bot_info.username,
            private=target_chat_id != source_chat_id,
        ),
    )


async def cipagames(update, context):
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user

    if not message or not chat or not user:
        return

    if chat.type == ChatType.PRIVATE:
        source_chat_id = get_state(context, SOURCE_CHAT)

        if source_chat_id and not await _get_group_member(source_chat_id, user, context):
            source_chat_id = None
            set_state(context, SOURCE_CHAT, None)

        if not source_chat_id:
            accessible_chats = []

            for candidate_chat_id in get_known_chat_ids():
                if await _get_group_member(candidate_chat_id, user, context):
                    accessible_chats.append(candidate_chat_id)

            if len(accessible_chats) == 1:
                source_chat_id = accessible_chats[0]
                set_state(context, SOURCE_CHAT, source_chat_id)
            elif len(accessible_chats) > 1:
                rows = []

                for candidate_chat_id in accessible_chats:
                    try:
                        source_chat = await context.bot.get_chat(
                            candidate_chat_id
                        )
                        label = (
                            source_chat.title
                            or str(candidate_chat_id)
                        )
                    except TelegramError:
                        label = str(candidate_chat_id)

                    rows.append([
                        InlineKeyboardButton(
                            f"🎮 {label}",
                            callback_data=(
                                f"{CIPAGAMES_MENU_PREFIX}"
                                f"{candidate_chat_id}"
                            ),
                        )
                    ])

                await message.reply_text(
                    "🎮 Обери чат, для якого показати ігри:",
                    reply_markup=InlineKeyboardMarkup(rows),
                )
                return
            else:
                await message.reply_text(
                    "🐔 Я ще не знаю, до якого чату прив'язати "
                    "меню ігор. Відкрий /cipagames у групі "
                    "Ціпаріума один раз — після цього команда "
                    "працюватиме і тут."
                )
                return

        await send_cipagames_menu(
            context.bot,
            chat.id,
            source_chat_id,
        )
        return

    if chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return

    set_state(context, SOURCE_CHAT, chat.id)

    await send_cipagames_menu(
        context.bot,
        chat.id,
        chat.id,
    )


async def _private_game_details(context, source_chat_id, game_id, user):
    game = get_game_by_id(source_chat_id, game_id)
    if not game or game["status"] not in ("active", "pending"):
        return (
            "🐔 Ця гра вже завершена або не знайдена.",
            _game_back_markup(source_chat_id),
        )

    bot_username = None
    if await _can_manage_game(game, user, source_chat_id, context):
        bot_info = await context.bot.get_me()
        bot_username = bot_info.username

    return (
        _game_details_text(game, game["rules"]),
        _game_detail_markup(
            game, source_chat_id, game_id, bot_username,
            user.id if bot_username is not None else None,
        ),
    )


async def open_private_game_details(message, user, context, payload):
    try:
        chat_id_text, game_id_text = payload.removeprefix("gameview_").split("_", 1)
        source_chat_id = int(chat_id_text)
        game_id = int(game_id_text)
    except ValueError:
        await message.reply_text("Не вдалося прочитати посилання на гру.")
        return

    if not await _get_group_member(source_chat_id, user, context):
        await message.reply_text("Не вдалося підтвердити, що ти є в цьому чаті.")
        return

    set_state(context, SOURCE_CHAT, source_chat_id)
    text, markup = await _private_game_details(context, source_chat_id, game_id, user)
    await send_text_to_chat(
        context.bot, message.chat_id, text, reply_markup=markup,
    )


async def _menu_view(context, source_chat_id, private):
    games_list = get_unfinished_games(source_chat_id)
    bot_info = await context.bot.get_me()
    return (
        _cipagames_menu_text(games_list),
        _cipagames_markup(games_list, source_chat_id, bot_info.username, private=private),
    )


async def cipagames_callback(update, context):
    query = update.callback_query
    if not query:
        return

    data = query.data or ""
    if data.startswith(RULES_EDIT_PREFIX):
        await _game_rules_edit_callback(update, context)
        return

    if not query.message:
        await query.answer("🐔 Відкрий /cipagames ще раз.", show_alert=True)
        return

    private = query.message.chat.type == ChatType.PRIVATE
    group = query.message.chat.type in (ChatType.GROUP, ChatType.SUPERGROUP)

    prefix = next(
        (value for value in (
            CIPAGAMES_ADMIN_LIST_PREFIX, CIPAGAMES_ADMIN_MENU_PREFIX,
            CIPAGAMES_MENU_PREFIX, CIPAGAMES_LIMIT_PREFIX,
            CIPAGAMES_FINISH_PREFIX, CIPAGAMES_GAME_PREFIX,
        ) if data.startswith(value)),
        None,
    )
    if not prefix:
        await query.answer()
        return

    game_id = None
    try:
        raw = data.removeprefix(prefix)
        if prefix in (CIPAGAMES_GAME_PREFIX, CIPAGAMES_FINISH_PREFIX):
            chat_text, game_text = raw.split(":", 1)
            source_chat_id, game_id = int(chat_text), int(game_text)
        else:
            source_chat_id = int(raw)
    except ValueError:
        await query.answer()
        return

    user = update.effective_user
    if private:
        if not await _get_group_member(source_chat_id, user, context):
            await query.answer(
                "Не вдалося підтвердити, що ти є в цьому чаті.", show_alert=True,
            )
            return
    elif not group or query.message.chat_id != source_chat_id:
        await query.answer("🐔 Відкрий /cipagames у потрібній групі.", show_alert=True)
        return

    # Legacy shared game/finish buttons must never disclose management
    # controls or complete a game. Replace the old screen with the safe menu.
    if group and prefix in (CIPAGAMES_GAME_PREFIX, CIPAGAMES_FINISH_PREFIX):
        await query.answer("🐔 Обери гру в оновленому меню, щоб відкрити її в приваті.", show_alert=True)
        text, markup = await _menu_view(context, source_chat_id, private=False)
        await query.edit_message_text(text=text, reply_markup=markup)
        return

    if prefix in (CIPAGAMES_ADMIN_LIST_PREFIX, CIPAGAMES_ADMIN_MENU_PREFIX, CIPAGAMES_MENU_PREFIX):
        await query.answer()
        set_state(context, SOURCE_CHAT, source_chat_id)
        text, markup = await _menu_view(context, source_chat_id, private=private)
        await query.edit_message_text(text=text, reply_markup=markup)
        return

    if prefix == CIPAGAMES_LIMIT_PREFIX:
        await query.answer()
        active_count = get_active_games_count(source_chat_id)
        await query.edit_message_text(
            text=_game_limit_text(active_count),
            reply_markup=_game_back_markup(source_chat_id),
        )
        return

    if prefix == CIPAGAMES_FINISH_PREFIX:
        # Only private chats can reach this branch.
        game = get_game_by_id(source_chat_id, game_id)
        if not game:
            await query.answer()
            await query.edit_message_text("🐔 Не знайшла цю гру.")
            return
        if game["status"] == "completed":
            await query.answer()
            await query.edit_message_text(
                "✅ Ця гра вже завершена.",
                reply_markup=_game_back_markup(source_chat_id),
            )
            return
        if game["status"] != "active":
            await query.answer("🐔 Гра ще не стартувала.", show_alert=True)
            return
        if not await _can_manage_game(game, user, source_chat_id, context):
            await query.answer(
                "Цю гру може завершити лише її автор або адмін.", show_alert=True,
            )
            return

        await query.answer()
        if mark_game_completed(source_chat_id, game_id):
            await query.edit_message_text(
                _game_finished_text(game),
                reply_markup=_game_back_markup(source_chat_id),
            )
        return

    if prefix == CIPAGAMES_GAME_PREFIX:
        await query.answer()
        set_state(context, SOURCE_CHAT, source_chat_id)
        text, markup = await _private_game_details(context, source_chat_id, game_id, user)
        if len(text.encode("utf-16-le")) // 2 > 4096:
            await send_text_to_chat(context.bot, query.message.chat_id, text, reply_markup=markup)
        else:
            await query.edit_message_text(text=text, reply_markup=markup)


async def cipagamelimit(update, context):
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user

    if not message or not chat or not user:
        return

    if chat.type == ChatType.PRIVATE:
        await message.reply_text(
            "🐔 Ліміт активних ігор можна переглянути "
            "через меню /cipagames."
        )
        return

    if not await is_chat_admin(
        chat.id,
        user.id,
        context,
    ):
        await message.reply_text(
            "🐔 Ця команда доступна лише адмінам. "
            "Ліміт активних ігор можна переглянути "
            "через меню /cipagames у приваті."
        )
        return

    refresh_game_statuses(chat.id)
    active_count = get_active_games_count(
        chat.id
    )

    await message.reply_text(
        "📊 Ліміт активних ігор: "
        f"{active_count}/{MAX_ACTIVE_GAMES}."
    )
