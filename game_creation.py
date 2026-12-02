"""Private form for creating a game."""

import logging
from datetime import datetime
from telegram.error import BadRequest, Forbidden, TelegramError
from config import MAX_ACTIVE_GAMES, KYIV_TZ
from game_db import get_active_games_count, add_game_with_limit, ActiveGameLimitReached
from private_state import (
    GAME_FORM, GAME_PENDING, FLOW_BUSY_TEXT, get_state, pop_state,
    start_game_form, stage_game_form, has_other_flow,
)
from telegram_delivery import send_text_to_chat
from game_views import (
    GAME_FIELDS, GAME_FORM_CONFIRM_CALLBACK, GAME_FORM_CANCEL_CALLBACK,
    GAME_FORM_BACK_PREFIX, _game_form_back_markup, _game_form_confirm_markup,
    _game_creation_preview, _game_creation_announcement, _game_creation_intro,
)
logger = logging.getLogger(__name__)


def parse_game_start_date(value):
    return datetime.strptime(
        value,
        "%d.%m.%Y",
    ).date()


async def start_game_creation(message, user, context, payload):
    if has_other_flow(context):
        await message.reply_text(FLOW_BUSY_TEXT)
        return

    try:
        raw = payload.removeprefix("gameadd_")

        if "_" in raw:
            chat_id_text, requester_id_text = raw.rsplit(
                "_",
                1,
            )
            chat_id = int(chat_id_text)
            requester_id = int(requester_id_text)

            if requester_id != user.id:
                await message.reply_text(
                    "Це посилання створене для іншої ціпочки."
                )
                return
        else:
            chat_id = int(raw)
    except (ValueError, TypeError):
        await message.reply_text(
            "Не вдалося прочитати посилання для додавання гри."
        )
        return

    try:
        member = await context.bot.get_chat_member(
            chat_id=chat_id,
            user_id=user.id,
        )
        if member.status in ("left", "kicked"):
            raise ValueError("not a member")
    except (Forbidden, BadRequest, TelegramError, ValueError):
        await message.reply_text(
            "Не вдалося підтвердити, що ти є в цьому чаті. "
            "Спробуй ще раз через /cipagames у групі."
        )
        return

    active_count = get_active_games_count(
        chat_id
    )

    if active_count >= MAX_ACTIVE_GAMES:
        await message.reply_text(
            "🎮 Поки ти йшла до курятника, місця закінчилися 😅\n\n"
            f"Зараз активних ігор: {active_count}/{MAX_ACTIVE_GAMES}. "
            "Спочатку потрібно завершити одну з активних ігор через /cipagames."
        )
        return

    author = (
        f"@{user.username}"
        if user.username
        else user.full_name
    )

    start_game_form(context, {
        "chat_id": chat_id,
        "field_index": 0,
        "data": {
            "author": author,
            "author_user_id": user.id,
        },
    })

    await message.reply_text(
        _game_creation_intro(author),
        reply_markup=_game_form_back_markup(0),
    )


async def handle_game_creation_message(message, context):
    form = get_state(context, GAME_FORM)
    if not form:
        return

    value = (message.text or "").strip()
    if not value:
        await message.reply_text("Поле не може бути порожнім. Спробуй ще раз.")
        return

    field_index = form["field_index"]
    field_name = GAME_FIELDS[field_index][0]

    if field_name == "start_at":
        try:
            parsed_start = parse_game_start_date(
                value
            )
        except ValueError:
            await message.reply_text(
                "Не вдалося прочитати дату старту. "
                "Використай формат ДД.ММ.РРРР, "
                "наприклад 05.11.2026."
            )
            return

        value = parsed_start.strftime(
            "%d.%m.%Y"
        )

    elif field_name == "finish_at":
        try:
            finish_date = parse_game_start_date(
                value
            )
        except ValueError:
            await message.reply_text(
                "Не вдалося прочитати дату фінішу. "
                "Використай формат ДД.ММ.РРРР, "
                "наприклад 05.12.2026."
            )
            return

        start_date = parse_game_start_date(
            form["data"]["start_at"]
        )
        if finish_date < start_date:
            await message.reply_text(
                "Фініш не може бути раніше за старт гри. "
                "Спробуй ще раз."
            )
            return

        if finish_date < datetime.now(KYIV_TZ).date():
            await message.reply_text(
                "Фініш гри не може бути в минулому. "
                "Спробуй ще раз."
            )
            return

        value = finish_date.strftime(
            "%d.%m.%Y"
        )

    form["data"][field_name] = value
    field_index += 1

    if field_index < len(GAME_FIELDS):
        form["field_index"] = field_index
        await message.reply_text(
            GAME_FIELDS[field_index][1],
            reply_markup=_game_form_back_markup(
                field_index
            ),
        )
        return

    data = form["data"]

    stage_game_form(context, {
        "chat_id": form["chat_id"],
        "data": dict(data),
    })

    preview = _game_creation_preview(data)

    await message.reply_text(
        preview,
        reply_markup=_game_form_confirm_markup(),
    )


async def game_form_callback(update, context):
    query = update.callback_query

    if not query:
        return

    await query.answer()

    data = query.data or ""

    if data == GAME_FORM_CANCEL_CALLBACK and get_state(context, GAME_FORM):
        pop_state(context, GAME_FORM)
        await query.edit_message_text("❌ Додавання гри відмінено.")
        return

    if data.startswith(GAME_FORM_BACK_PREFIX):
        back_target = data.removeprefix(
            GAME_FORM_BACK_PREFIX
        )

        if back_target == "preview":
            pending = pop_state(context, GAME_PENDING)
            if not pending:
                await query.edit_message_text(
                    "🐔 Ця форма вже неактивна."
                )
                return

            field_index = len(GAME_FIELDS) - 1
            start_game_form(context, {
                "chat_id": pending["chat_id"],
                "field_index": field_index,
                "data": dict(pending["data"]),
            })

            await query.edit_message_text(
                GAME_FIELDS[field_index][1],
                reply_markup=_game_form_back_markup(
                    field_index
                ),
            )
            return

        try:
            current_index = int(back_target)
        except ValueError:
            return

        form = get_state(context, GAME_FORM)
        if (
            not form
            or current_index <= 0
            or form.get("field_index") != current_index
        ):
            return

        previous_index = current_index - 1
        form["field_index"] = previous_index

        await query.edit_message_text(
            GAME_FIELDS[previous_index][1],
            reply_markup=_game_form_back_markup(
                previous_index
            ),
        )
        return

    pending = get_state(context, GAME_PENDING)

    if not pending:
        await query.edit_message_text(
            "🐔 Ця форма вже неактивна."
        )
        return

    if query.data == GAME_FORM_CANCEL_CALLBACK:
        pop_state(context, GAME_PENDING)
        await query.edit_message_text(
            "❌ Додавання гри відмінено."
        )
        return

    if query.data != GAME_FORM_CONFIRM_CALLBACK:
        return

    data = pending["data"]
    chat_id = pending["chat_id"]

    try:
        game_id, status = add_game_with_limit(
            chat_id=chat_id,
            name=data["name"],
            rules=data["rules"],
            start_at=data["start_at"],
            finish_at=data["finish_at"],
            author=data["author"],
            author_user_id=data["author_user_id"],
            prizes=data["prizes"],
            hashtag=data["hashtag"],
        )
    except ActiveGameLimitReached as exc:
        pop_state(context, GAME_PENDING)
        await query.edit_message_text(
            "🐔 Усі щаблі насісту зайняті :(\n\n"
            "Поки ти заповнювала форму, активних ігор "
            f"стало {exc.active_count}/{MAX_ACTIVE_GAMES}. "
            "Цю гру не активовано й не додано."
        )
        return
    except Exception:
        logger.exception(
            "GAME CREATE ERROR | "
            "chat_id=%s | game_name=%r | author=%r | "
            "start_at=%r | finish_at=%r | hashtag=%r",
            chat_id,
            data["name"],
            data["author"],
            data["start_at"],
            data["finish_at"],
            data["hashtag"],
        )
        await query.edit_message_text(
            "🐔 Ой-ой, щось пішло не так!\n\n"
            "Напиши @shalkara — нехай-но загляне в курятник 🛠️"
        )
        return

    group_announcement = _game_creation_announcement(data)

    announcement_sent = True
    try:
        await send_text_to_chat(
            context.bot, chat_id, group_announcement
        )
    except TelegramError:
        announcement_sent = False
        logger.exception(
            "GAME ANNOUNCEMENT ERROR | "
            "chat_id=%s | game_id=%s | game_name=%r | "
            "author=%r | start_at=%r | finish_at=%r | hashtag=%r",
            chat_id,
            game_id,
            data["name"],
            data["author"],
            data["start_at"],
            data["finish_at"],
            data["hashtag"],
        )

    pop_state(context, GAME_PENDING)

    if announcement_sent:
        await query.edit_message_text(
            "✅ Гру додано."
        )
    else:
        await query.edit_message_text(
            "🐔 Ой-ой, щось пішло не так!\n\n"
            "Напиши @shalkara — нехай-но загляне в курятник 🛠️"
        )
