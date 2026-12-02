"""Scheduled group reminders one week before game starts."""

import logging
from datetime import datetime, timedelta
from itertools import groupby

from telegram.error import TelegramError

from config import KYIV_TZ
from database.game_db import get_pending_start_reminders, claim_game_start_reminders
from core.telegram_delivery import send_text_to_chat, send_photo_to_chat
from games.images import build_game_start_prompt
from services.illustrations import generate_cipa_style_image


logger = logging.getLogger(__name__)


def format_start_reminder(games):
    if len(games) == 1:
        subject = f"гру {games[0]['name']}"
    else:
        names = ", ".join(game["name"] for game in games)
        subject = f"ігри {names}"

    return (
        "Увага ціпочки!\n"
        f"Вже через тиждень стартуємо {subject}! "
        "Підчищаємо пір'ячко, гостримо голочки!"
    )


async def send_game_start_announcement(context, chat_id, games):
    caption = format_start_reminder(games)
    game_ids = [game["id"] for game in games]

    # Telegram photo captions are limited to 1024 characters. Do not
    # truncate game names or split the normal single announcement.
    if len(caption.encode("utf-16-le")) // 2 > 1024:
        logger.warning(
            "GAME START TEXT FALLBACK | caption too long | chat_id=%s | game_ids=%s",
            chat_id, game_ids,
        )
        await send_text_to_chat(context.bot, chat_id, caption)
        return "text"

    try:
        prompt = build_game_start_prompt(games)
        logger.info(
            "GAME START IMAGE PROMPT | chat_id=%s | game_ids=%s | prompt=%s",
            chat_id, game_ids, prompt,
        )
        image_file = await generate_cipa_style_image(
            prompt,
            filename="ciparium_game_start.png",
            log_label="Game start",
            log=logger,
        )
        logger.info(
            "GAME START IMAGE GENERATED | chat_id=%s | game_ids=%s",
            chat_id, game_ids,
        )
    except Exception:
        logger.exception(
            "GAME START IMAGE GENERATION ERROR | chat_id=%s | game_ids=%s",
            chat_id, game_ids,
        )
        logger.info(
            "GAME START TEXT FALLBACK | chat_id=%s | game_ids=%s",
            chat_id, game_ids,
        )
        await send_text_to_chat(context.bot, chat_id, caption)
        return "text"

    # Keep delivery outside the generation try block: an uncertain photo
    # send must not trigger a second, potentially duplicate announcement.
    with image_file:
        await send_photo_to_chat(
            context.bot, chat_id, photo=image_file, caption=caption,
        )
    return "photo"


async def game_start_reminder_job(context):
    start_date = datetime.now(KYIV_TZ).date() + timedelta(days=7)
    games = get_pending_start_reminders(start_date)

    # The database returns rows ordered by chat_id, then game id.
    for chat_id, chat_games in groupby(games, key=lambda game: game["chat_id"]):
        claimed = claim_game_start_reminders(chat_id, chat_games)
        if not claimed:
            continue

        game_ids = [game["id"] for game in claimed]

        try:
            # One announcement per group, without a reply target or topic ID.
            delivery = await send_game_start_announcement(
                context, chat_id, claimed
            )
        except TelegramError:
            # Do not repeat uncertain sends: Telegram may have accepted them.
            logger.exception(
                "GAME START REMINDER ERROR | chat_id=%s | game_ids=%s",
                chat_id,
                game_ids,
            )
            continue

        logger.info(
            "GAME START REMINDER SENT | chat_id=%s | game_ids=%s | start_date=%s | delivery=%s",
            chat_id,
            game_ids,
            start_date,
            delivery,
        )
