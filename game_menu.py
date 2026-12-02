"""Game menu, browsing, completion and limits."""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ChatType
from telegram.error import TelegramError
from config import MAX_ACTIVE_GAMES
from private_state import SOURCE_CHAT, get_state, set_state
from game_db import (
    refresh_game_statuses, mark_game_completed, get_game_by_id,
    get_active_games_count, get_active_games, get_known_chat_ids, get_unfinished_games,
)
from telegram_helpers import is_chat_admin
from game_permissions import _can_manage_game
from game_rules import _game_rules_edit_callback
from game_views import (
    CIPAGAMES_MENU_PREFIX, CIPAGAMES_GAME_PREFIX, CIPAGAMES_LIMIT_PREFIX,
    CIPAGAMES_FINISH_PREFIX, CIPAGAMES_ADMIN_LIST_PREFIX, CIPAGAMES_ADMIN_MENU_PREFIX,
    RULES_EDIT_PREFIX, _cipagames_markup, _cipagames_menu_text,
    _format_cipagames_text, _game_details_text, _group_menu_markup,
    _game_back_button, _game_back_markup, _game_detail_markup,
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

        if not source_chat_id:
            accessible_chats = []

            for candidate_chat_id in get_known_chat_ids():
                try:
                    member = await context.bot.get_chat_member(
                        chat_id=candidate_chat_id,
                        user_id=user.id,
                    )
                    if member.status not in ("left", "kicked"):
                        accessible_chats.append(
                            candidate_chat_id
                        )
                except TelegramError:
                    continue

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

    set_state(context, SOURCE_CHAT, chat.id)

    await message.reply_text(
        "🎮 Що показати?",
        reply_markup=_group_menu_markup(chat.id),
    )


async def cipagames_callback(update, context):
    query = update.callback_query

    if not query:
        return

    data = query.data or ""
    if data.startswith(RULES_EDIT_PREFIX):
        await _game_rules_edit_callback(update, context)
        return

    await query.answer()

    if data.startswith(CIPAGAMES_ADMIN_LIST_PREFIX):
        try:
            source_chat_id = int(
                data.removeprefix(
                    CIPAGAMES_ADMIN_LIST_PREFIX
                )
            )
        except ValueError:
            return

        games_list = get_active_games(
            source_chat_id
        )

        await query.edit_message_text(
            _format_cipagames_text(
                games_list
            )
        )
        return

    if data.startswith(CIPAGAMES_ADMIN_MENU_PREFIX):
        try:
            source_chat_id = int(
                data.removeprefix(
                    CIPAGAMES_ADMIN_MENU_PREFIX
                )
            )
        except ValueError:
            return

        set_state(context, SOURCE_CHAT, source_chat_id)

        bot_info = await context.bot.get_me()
        games_list = get_unfinished_games(source_chat_id)

        await query.edit_message_text(
            text=_cipagames_menu_text(games_list),
            reply_markup=_cipagames_markup(
                games_list,
                source_chat_id,
                bot_info.username,
            ),
        )
        return

    if data.startswith(CIPAGAMES_MENU_PREFIX):
        try:
            source_chat_id = int(
                data.removeprefix(
                    CIPAGAMES_MENU_PREFIX
                )
            )
        except ValueError:
            return

        set_state(context, SOURCE_CHAT, source_chat_id)

        games_list = get_unfinished_games(source_chat_id)
        bot_info = await context.bot.get_me()

        await query.edit_message_text(
            text=_cipagames_menu_text(games_list),
            reply_markup=_cipagames_markup(
                games_list,
                source_chat_id,
                bot_info.username,
            ),
        )
        return

    if data.startswith(CIPAGAMES_LIMIT_PREFIX):
        try:
            source_chat_id = int(
                data.removeprefix(
                    CIPAGAMES_LIMIT_PREFIX
                )
            )
        except ValueError:
            return

        refresh_game_statuses(source_chat_id)
        active_count = get_active_games_count(
            source_chat_id
        )

        await query.edit_message_text(
            text=_game_limit_text(active_count),
            reply_markup=_game_back_markup(source_chat_id),
        )
        return

    if data.startswith(CIPAGAMES_FINISH_PREFIX):
        raw = data.removeprefix(
            CIPAGAMES_FINISH_PREFIX
        )

        try:
            chat_id_text, game_id_text = raw.split(
                ":",
                1,
            )
            source_chat_id = int(chat_id_text)
            game_id = int(game_id_text)
        except ValueError:
            return

        game = get_game_by_id(
            source_chat_id,
            game_id,
        )

        if not game:
            await query.edit_message_text(
                "🐔 Не знайшла цю гру."
            )
            return

        if game["status"] == "completed":
            await query.edit_message_text(
                "✅ Ця гра вже завершена.",
                reply_markup=_game_back_markup(source_chat_id),
            )
            return

        if not await _can_manage_game(
            game,
            update.effective_user,
            source_chat_id,
            context,
        ):
            await query.answer(
                "Цю гру може завершити лише її автор або адмін.",
                show_alert=True,
            )
            return

        if mark_game_completed(
            source_chat_id,
            game_id,
        ):
            await query.edit_message_text(
                _game_finished_text(game),
                reply_markup=_game_back_markup(source_chat_id),
            )
        return

    if data.startswith(CIPAGAMES_GAME_PREFIX):
        raw = data.removeprefix(
            CIPAGAMES_GAME_PREFIX
        )

        try:
            chat_id_text, game_id_text = raw.split(
                ":",
                1,
            )
            source_chat_id = int(chat_id_text)
            game_id = int(game_id_text)
        except ValueError:
            return

        game = get_game_by_id(
            source_chat_id,
            game_id,
        )

        back_button = _game_back_button(source_chat_id)

        if not game or game["status"] not in ("active", "pending"):
            await query.edit_message_text(
                "🐔 Ця гра вже завершена або не знайдена.",
                reply_markup=InlineKeyboardMarkup([[
                    back_button
                ]]),
            )
            return

        bot_username = None
        if await _can_manage_game(
            game,
            update.effective_user,
            source_chat_id,
            context,
        ):
            bot_info = await context.bot.get_me()
            bot_username = bot_info.username

        details = _game_details_text(game, game["rules"])

        await query.edit_message_text(
            text=details,
            reply_markup=_game_detail_markup(
                game, source_chat_id, game_id, bot_username,
                update.effective_user.id if bot_username is not None else None,
            ),
        )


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
