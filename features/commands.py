"""General bot commands, welcome and chat rules."""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.error import BadRequest, Forbidden, TelegramError
from database.content_db import get_static_content
from core.telegram_helpers import is_chat_admin, is_private_chat, require_group_chat, human_log_time, GROUP_ONLY_MESSAGE
from core.telegram_delivery import send_long_message, send_long_message_to_chat
# Keep old imports working while callers use the dedicated modules.
from features.cipainfo import cipainfo, cipainfo_callback, cipainfo_add_message, send_cipainfo_menu


async def cipahow(
    update,
    context,
):
    message = update.effective_message

    if not message:
        return

    text = (
        "🐔 Команди Ціпаріума\n\n"
        "Загальнодоступні:\n"
        "• /zvit — короткий звіт за останні 24 години.\n"
        "• /zvit 2d — звіт за 2 дні.\n"
        "• /zvit 3d — звіт за 3 дні.\n"
        "• /zvit 4d — звіт за 4 дні.\n"
        "• /zvit 5d — звіт за 5 днів.\n"
        "• /zvit 24h, /zvit 48h, /zvit 72h, /zvit 96h, /zvit 120h — "
        "ті самі періоди у годинах.\n"
        "• /zvit N — звіт за останні N повідомлень, максимум 1000 "
        "і не старіше 5 днів.\n"
        "• /portrait cipa @nickname — персональний портрет-курочка "
        "за темами цієї ціпочки за останні 5 днів.\n"
        "• /lastcipawhy — пояснює ключові елементи останнього "
        "персонального портрета.\n"
        "• /cipahow — показує цей список команд.\n"
        "• /cipainfo — корисна інформація Ціпаріуму.\n"
        "• /cipagames — активні ігри, їхні правила та додавання нової гри.\n"
        ""
        "• /cipagamelimit — показує кількість активних ігор і ліміт у чаті.\n\n"
        "Тільки для адмінів чату:\n"
        "• /dailycipa — вручну запускає Daily Cipa: картинка за темами "
        "останніх 24 годин + топ-3 активних ціпочок у випадковому порядку.\n"
        "• /dailycipawhy — пояснює походження ключових елементів "
        "останньої Daily Cipa-картинки.\n\n"
        "Автоматично щодня о 23:00 за Києвом запускається Daily Cipa."
    )

    await send_long_message(
        message,
        text,
    )


async def welcome_new_members(
    update,
    context,
):
    message = update.effective_message

    if not message or not message.new_chat_members:
        return

    for member in message.new_chat_members:
        if member.is_bot:
            continue

        if member.username:
            member_name = f"@{member.username}"
        else:
            member_name = member.full_name

        welcome_text = (
            f"{member_name}, вітаю в Ціпаріумі!\n\n"
            "У нас тут багато кіпішу й приємна тепла атмосфера. "
            "Щоб вона лишалася такою ж — ознайомся з правилами чату, будь ласка. "
            "Знайти їх можна за командою /ciparules.\n\n"
            "А ще ми постійно граємо в щось цікаве. "
            "Актуальні ігри доступні за командою /cipagames.\n\n"
            "Також у чаті працює бот для зручності та веселощів. "
            "Усі його команди та корисну інформацію можна переглянути за командою "
            "/cipahow або в закріпленому повідомленні.\n\n"
            "А загалом — шалом та велкам! Показуй котів/собак, їжу чи вишивку — "
            "ми раді всьому :)"
        )

        await message.reply_text(
            welcome_text
        )


async def ciparules(
    update,
    context,
):
    message = update.effective_message
    chat = update.effective_chat
    user = update.effective_user

    if not message or not chat or not user:
        return

    rules_text = get_static_content(
        "ciparules"
    )

    if not rules_text:
        await message.reply_text(
            "🐔 Правила Ціпаріума поки недоступні."
        )
        return

    if chat.type == "private":
        await send_long_message(
            message,
            rules_text,
        )
        return

    if await is_chat_admin(
        chat.id,
        user.id,
        context,
    ):
        await send_long_message(
            message,
            rules_text,
        )
        return

    try:
        chunks = []
        current = ""
        for paragraph in rules_text.split("\n\n"):
            candidate = (
                current
                + ("\n\n" if current else "")
                + paragraph
            )
            if len(candidate) <= 3900:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                while len(paragraph) > 3900:
                    chunks.append(paragraph[:3900])
                    paragraph = paragraph[3900:]
                current = paragraph
        if current:
            chunks.append(current)

        for chunk in chunks:
            await context.bot.send_message(
                chat_id=user.id,
                text=chunk,
            )

        await message.reply_text(
            "🐔 Правила вже полетіли тобі в особисті."
        )
    except (Forbidden, BadRequest, TelegramError):
        bot_info = await context.bot.get_me()
        keyboard = InlineKeyboardMarkup([[
            InlineKeyboardButton(
                "📜 Відкрити правила в приваті",
                url=(
                    f"https://t.me/{bot_info.username}"
                    "?start=ciparules"
                ),
            )
        ]])
        await message.reply_text(
            "🐔 Я ще не можу написати тобі в особисті. "
            "Відкрий приватний чат із ботом — там покажу правила.",
            reply_markup=keyboard,
        )
