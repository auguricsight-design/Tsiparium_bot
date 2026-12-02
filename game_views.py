"""Game text formatting, keyboards and callback identifiers."""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from config import MAX_ACTIVE_GAMES


CIPAGAMES_MENU_PREFIX = "cipagames:menu:"
CIPAGAMES_GAME_PREFIX = "cipagames:game:"
CIPAGAMES_LIMIT_PREFIX = "cipagames:limit:"
CIPAGAMES_FINISH_PREFIX = "cipagames:finish:"
CIPAGAMES_ADMIN_LIST_PREFIX = "cipagames:admin_list:"
CIPAGAMES_ADMIN_MENU_PREFIX = "cipagames:admin_menu:"
GAME_FORM_CONFIRM_CALLBACK = "gameform:confirm"
GAME_FORM_CANCEL_CALLBACK = "gameform:cancel"
GAME_FORM_BACK_PREFIX = "gameform:back:"
RULES_EDIT_PREFIX = "cipagames:rules_edit:"


GAME_FIELDS = [
    ("name", "🎮 Як називається гра?"),
    ("rules", "📜 Напиши правила гри."),
    ("start_at", "🟢 Коли стартує гра? Вкажи дату у форматі ДД.ММ.РРРР."),
    ("finish_at", "🏁 Коли фінішує гра? Вкажи дату у форматі ДД.ММ.РРРР."),
    ("prizes", "🏆 Які призи передбачені? Якщо призів немає — напиши «немає»."),
    ("hashtag", "#️⃣ Вкажи хештег гри, наприклад #моягра."),
]


def _game_form_back_markup(field_index):
    buttons = []
    if field_index > 0:
        buttons.append(InlineKeyboardButton(
            "⬅️ Назад",
            callback_data=f"{GAME_FORM_BACK_PREFIX}{field_index}",
        ))
    buttons.append(InlineKeyboardButton(
        "❌ Відмінити", callback_data=GAME_FORM_CANCEL_CALLBACK
    ))
    return InlineKeyboardMarkup([buttons])


def _cipagames_markup(
    games_list,
    source_chat_id,
    bot_username,
):
    rows = []

    for game in games_list:
        prefix = "🕒 Запланована: " if game["status"] == "pending" else "🎮 "
        label = f"{prefix}{game['name']}"
        if len(label) > 52:
            label = label[:49] + "..."

        rows.append([
            InlineKeyboardButton(
                label,
                callback_data=(
                    f"{CIPAGAMES_GAME_PREFIX}"
                    f"{source_chat_id}:{game['id']}"
                ),
            )
        ])

    rows.append([
        InlineKeyboardButton(
            "📊 Ліміт активних ігор",
            callback_data=(
                f"{CIPAGAMES_LIMIT_PREFIX}"
                f"{source_chat_id}"
            ),
        )
    ])

    if sum(game['status'] == 'active' for game in games_list) < MAX_ACTIVE_GAMES:
        rows.append([
            InlineKeyboardButton(
                "➕ Додати гру",
                url=(
                    f"https://t.me/{bot_username}"
                    f"?start=gameadd_{source_chat_id}"
                ),
            )
        ])

    return InlineKeyboardMarkup(rows)


def _cipagames_menu_text(games_list):
    active_count = sum(game["status"] == "active" for game in games_list)
    pending_count = sum(game["status"] == "pending" for game in games_list)

    if active_count:
        text = (
            "🎮 Активні ігри Ціпаріума\n\n"
            f"Зараз активних ігор: "
            f"{active_count}/{MAX_ACTIVE_GAMES}.\n\n"
            "Обери гру, щоб переглянути деталі та правила."
        )
    else:
        text = (
            "🎮 Активні ігри Ціпаріума\n\n"
            "Зараз активних ігор немає."
        )

    if pending_count:
        text += f"\n\nЗапланованих ігор: {pending_count}. Обери гру, щоб переглянути деталі."

    if active_count >= MAX_ACTIVE_GAMES:
        text += (
            "\n\n🐔 Усі щаблі насісту зайняті — "
            "нову гру можна буде додати після завершення "
            "однієї з активних."
        )

    return text


def _format_cipagames_text(games_list):
    if not games_list:
        return (
            "🎮 Активних ігор зараз немає.\n\n"
            "Правила гри можна почитати, викликавши /cipagames."
        )

    blocks = []

    for game in games_list:
        blocks.append(
            f"{game['name']}\n\n"
            f"Організатор: {game['author']}\n"
            f"Хештег: {game['hashtag']}\n"
            f"{game['start_at']}–{game['finish_at']}"
        )

    return (
        "\n\n".join(blocks)
        + "\n\n"
        + "Правила гри можна почитати, викликавши /cipagames."
    )


def _game_details_text(game, rules):
    status_line = "Статус: запланована\n" if game["status"] == "pending" else ""
    return (
        f"🎮 {game['name']}\n\n"
        f"ID: {game['id']}\n"
        f"{status_line}"
        f"Автор: {game['author']}\n"
        f"Старт: {game['start_at']}\n"
        f"Фініш: {game['finish_at']}\n"
        f"Призи: {game['prizes']}\n"
        f"Хештег: {game['hashtag']}\n\n"
        f"📜 Правила гри:\n{rules}"
    )


def _rules_announcement(game, rules):
    return (
        f"Увага, ціпи! В грі {game['name']} зміна правил!\n\n"
        f"{rules}"
    )


def _rules_preview(game, rules):
    return f"✏️ Перевір нові правила гри «{game['name']}»:\n\n{rules}"


def _rules_edit_markup(token, confirm=False):
    buttons = []
    if confirm:
        buttons.append(InlineKeyboardButton(
            "✅ Підтвердити",
            callback_data=f"{RULES_EDIT_PREFIX}confirm:{token}",
        ))
    buttons.append(InlineKeyboardButton(
        "❌ Відмінити",
        callback_data=f"{RULES_EDIT_PREFIX}cancel:{token}",
    ))
    return InlineKeyboardMarkup([buttons])


def _game_creation_preview(data):
    return (
        "🎮 Перевір гру перед додаванням:\n\n"
        f"Назва: {data['name']}\n"
        f"Автор: {data['author']}\n"
        f"Старт: {data['start_at']}\n"
        f"Фініш: {data['finish_at']}\n"
        f"Призи: {data['prizes']}\n"
        f"Хештег: {data['hashtag']}\n\n"
        f"Правила гри:\n{data['rules']}"
    )


def _game_creation_announcement(data):
    return (
        "🎮 В Ціпаріумі нова гра!\n\n"
        f"Назва: {data['name']}\n"
        f"Автор: {data['author']}\n"
        f"Старт: {data['start_at']}\n"
        f"Фініш: {data['finish_at']}\n"
        f"Призи: {data['prizes']}\n"
        f"Хештег: {data['hashtag']}\n\n"
        f"Правила гри:\n{data['rules']}"
    )


def _game_form_confirm_markup():
    return InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "✅ Додати",
                    callback_data=GAME_FORM_CONFIRM_CALLBACK,
                ),
                InlineKeyboardButton(
                    "❌ Відмінити",
                    callback_data=GAME_FORM_CANCEL_CALLBACK,
                ),
            ],
            [
                InlineKeyboardButton(
                    "⬅️ Назад",
                    callback_data=(
                        f"{GAME_FORM_BACK_PREFIX}preview"
                    ),
                ),
            ],
        ])


def _group_menu_markup(chat_id):
    return InlineKeyboardMarkup([
            [
                InlineKeyboardButton(
                    "📋 Список активних ігор",
                    callback_data=(
                        f"{CIPAGAMES_ADMIN_LIST_PREFIX}"
                        f"{chat_id}"
                    ),
                )
            ],
            [
                InlineKeyboardButton(
                    "🎮 В меню",
                    callback_data=(
                        f"{CIPAGAMES_ADMIN_MENU_PREFIX}"
                        f"{chat_id}"
                    ),
                )
            ],
        ])


def _game_back_button(source_chat_id):
    return InlineKeyboardButton(
        "⬅️ Назад до ігор",
        callback_data=f"{CIPAGAMES_MENU_PREFIX}{source_chat_id}",
    )


def _game_back_markup(source_chat_id):
    return InlineKeyboardMarkup([[_game_back_button(source_chat_id)]])


def _game_detail_markup(game, source_chat_id, game_id, bot_username=None, user_id=None):
    buttons = [[_game_back_button(source_chat_id)]]
    if bot_username is not None:
        buttons.insert(
            0,
            [
                InlineKeyboardButton(
                    "✏️ Редагувати правила",
                    url=(
                        f"https://t.me/{bot_username}"
                        f"?start=gameeditrules_"
                        f"{source_chat_id}_{game_id}_"
                        f"{user_id}"
                    ),
                )
            ],
        )
        if game["status"] == "active":
            buttons.insert(
                1,
                [
                    InlineKeyboardButton(
                        "🏁 Завершити гру",
                        callback_data=(
                            f"{CIPAGAMES_FINISH_PREFIX}"
                            f"{source_chat_id}:{game_id}"
                        ),
                    )
                ],
            )
    return InlineKeyboardMarkup(buttons)


def _game_limit_text(active_count):
    return (
        "📊 Ліміт активних ігор\n\n"
        f"Зараз активних ігор: "
        f"{active_count}/{MAX_ACTIVE_GAMES}."
    )


def _game_finished_text(game):
    return (
        "🏁 Ну все, курочки — "
        "час розслабити хвостики! 🐔✨\n\n"
        f"Гру «{game['name']}» завершено. "
        "Дякую всім за кіпіш 💛"
    )


def _rules_edit_intro(game):
    return (
        f"✏️ Редагування правил гри «{game['name']}».\n\n"
        f"Поточні правила:\n{game['rules']}"
    )


def _game_creation_intro(author):
    return (
        "🎮 Починаємо додавання нової гри.\n\n"
        "Щоб запустити гру, потрібно буде заповнити такі поля:\n"
        "• назва гри;\n"
        "• правила;\n"
        "• старт;\n"
        "• фініш;\n"
        "• призи;\n"
        "• хештег гри.\n\n"
        f"Автор буде вказаний автоматично: {author}.\n\n"
        "Після заповнення всіх полів зможеш підтвердити або відмінити додавання гри.\n\n"
        f"{GAME_FIELDS[0][1]}"
    )
