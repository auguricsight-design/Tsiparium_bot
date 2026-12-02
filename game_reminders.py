"""Scheduled reminders one week before a game's start."""

import logging
from datetime import datetime, timedelta

from telegram.error import TelegramError

from config import KYIV_TZ
from game_db import get_pending_start_reminders, claim_game_start_reminder
from telegram_delivery import send_text_to_chat


logger = logging.getLogger(__name__)


async def game_start_reminder_job(context):
    start_date = datetime.now(KYIV_TZ).date() + timedelta(days=7)

    for game in get_pending_start_reminders(start_date):
        chat_id = game["chat_id"]
        game_id = game["id"]

        if not claim_game_start_reminder(chat_id, game_id, game["start_at"]):
            continue

        text = (
            "Увага ціпочки!\n"
            f"Вже через тиждень стартуємо гру {game['name']}! "
            "Підчищаємо пір'ячко, гостримо голочки!"
        )

        try:
            # No reply target or topic ID: send to the general group chat.
            await send_text_to_chat(context.bot, chat_id, text)
        except TelegramError:
            # Do not automatically repeat an uncertain send: Telegram
            # may have accepted it before the error was received.
            logger.exception(
                "GAME START REMINDER ERROR | chat_id=%s | game_id=%s",
                chat_id,
                game_id,
            )
            continue

        logger.info(
            "GAME START REMINDER SENT | chat_id=%s | game_id=%s | start_date=%s",
            chat_id,
            game_id,
            start_date,
        )
