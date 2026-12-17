"""Game text formatting, keyboards and callback identifiers."""

from calendar import monthrange
from datetime import datetime

from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from config import KYIV_TZ, MAX_ACTIVE_GAMES
from database.game_db import parse_game_date


CIPAGAMES_MENU_PREFIX = "cipagames:menu:"
CIPAGAMES_GAME_PREFIX = "cipagames:game:"
CIPAGAMES_LIMIT_PREFIX = "cipagames:limit:"
CIPAGAMES_FINISH_PREFIX = "cipagames:finish:"
CIPAGAMES_ADMIN_LIST_PREFIX = "cipagames:admin_list:"
CIPAGAMES_ADMIN_MENU_PREFIX = "cipagames:admin_menu:"
GAME_FORM_CONFIRM_CALLBACK = "gameform:confirm"
GAME_FORM_CANCEL_CALLBACK = "gameform:cancel"
GAME_FORM_BACK_PREFIX = "gameform:back:"
GAME_FORM_RECOVER_PREFIX = "gameform:recover:"
RULES_EDIT_PREFIX = "cipagames:rules_edit:"
GAME_EDIT_PREFIX = "cipagames:edit:"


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


def _game_details_url(bot_username, source_chat_id, game_id):
    return f"https://t.me/{bot_username}?start=gameview_{source_chat_id}_{game_id}"


def _cipagames_markup(
    games_list,
    source_chat_id,
    bot_username,
    *,
    private=False,
):
    rows = []

    for game in games_list:
        prefix = "🕒 Запланована: " if game["status"] == "pending" else "🎮 "
        label = f"{prefix}{game['name']}"
        if len(label) > 52:
            label = label[:49] + "..."

        if private:
            button = InlineKeyboardButton(
                label,
                callback_data=f"{CIPAGAMES_GAME_PREFIX}{source_chat_id}:{game['id']}",
            )
        else:
            button = InlineKeyboardButton(
                label,
                url=_game_details_url(bot_username, source_chat_id, game["id"]),
            )
        rows.append([button])

    rows.append([
        InlineKeyboardButton(
            "📊 Ліміт активних ігор",
            callback_data=(
                f"{CIPAGAMES_LIMIT_PREFIX}"
                f"{source_chat_id}"
            ),
        )
    ])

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


def _next_month_date(today):
    year = today.year + (today.month == 12)
    month = today.month % 12 + 1
    day = min(today.day, monthrange(year, month)[1])
    return today.replace(year=year, month=month, day=day)


def _format_upcoming_games(events, date_label):
    return ", ".join(
        f'гра "{game["name"]}" ({date_label} {date:%d.%m.%Y})'
        for date, game in events
    )


def _upcoming_games_text(games_list, today):
    end = _next_month_date(today)
    starts = []
    finishes = []

    for game in games_list:
        if game["status"] not in ("active", "pending"):
            continue

        start = parse_game_date(game["start_at"])
        finish = parse_game_date(game["finish_at"])

        if game["status"] == "pending" and start and today < start <= end:
            starts.append((start, game))

        if finish and today <= finish <= end:
            finishes.append((finish, game))

    starts.sort(key=lambda event: event[0])
    finishes.sort(key=lambda event: event[0])

    if starts:
        start_text = _format_upcoming_games(starts, "старт")
        start_verb = "стартує" if len(starts) == 1 else "стартують"
        text = f"Найближчим часом {start_verb} {start_text}"
        if finishes:
            finish_text = _format_upcoming_games(finishes, "фініш")
            finish_verb = "закінчується" if len(finishes) == 1 else "закінчуються"
            text += f", але {finish_verb} {finish_text}"
        return text

    if finishes:
        finish_text = _format_upcoming_games(finishes, "фініш")
        return (
            "Найближчим часом нового не починаєм, "
            f"але завершуємо грати в {finish_text}"
        )

    return "Найближчим часом нові ігри не стартують і не закінчуються"


def _cipagames_menu_text(games_list, today=None):
    today = today if today is not None else datetime.now(KYIV_TZ).date()
    active_games = [game for game in games_list if game["status"] == "active"]
    sections = [
        "🎮 Активні ігри Ціпаріума",
        f"Зараз активних ігор: {len(active_games)}/{MAX_ACTIVE_GAMES}",
    ]
    sections.extend(game["name"] for game in active_games)
    sections.extend([
        _upcoming_games_text(games_list, today),
        "Обери гру, щоб переглянути деталі та правила.",
    ])
    return "\n\n".join(sections)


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


def _game_form_recovery_markup(token, *, can_confirm=True, editing=False):
    def button(label, action):
        return InlineKeyboardButton(
            label, callback_data=f"{GAME_FORM_RECOVER_PREFIX}{action}:{token}",
        )

    if editing:
        rows = [[button("⬅️ Назад до дат", "back")]]
    else:
        rows = [
            [button("🟢 Змінити дату старту", "start")],
            [button("🏁 Змінити дату фінішу", "finish")],
        ]
        if can_confirm:
            rows.append([button("✅ Додати", "confirm")])
    rows.append([button("❌ Відмінити", "cancel")])
    return InlineKeyboardMarkup(rows)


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


def _game_back_button(source_chat_id):
    return InlineKeyboardButton(
        "⬅️ Назад до ігор",
        callback_data=f"{CIPAGAMES_MENU_PREFIX}{source_chat_id}",
    )


def _game_back_markup(source_chat_id):
    return InlineKeyboardMarkup([[_game_back_button(source_chat_id)]])


def _game_detail_markup(game, source_chat_id, game_id, can_manage=False):
    buttons = [[_game_back_button(source_chat_id)]]
    if can_manage:
        buttons.insert(0, [
            InlineKeyboardButton(
                "✏️ Редагувати",
                callback_data=f"{GAME_EDIT_PREFIX}menu:{source_chat_id}:{game_id}",
            )
        ])
        if game["status"] == "pending":
            buttons.insert(1, [
                InlineKeyboardButton(
                    "❌ Скасувати заплановану гру",
                    callback_data=f"{GAME_EDIT_PREFIX}cancelgame:{source_chat_id}:{game_id}",
                )
            ])
        elif game["status"] == "active":
            buttons.insert(1, [
                InlineKeyboardButton(
                    "🏁 Завершити гру",
                    callback_data=f"{CIPAGAMES_FINISH_PREFIX}{source_chat_id}:{game_id}",
                )
            ])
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
