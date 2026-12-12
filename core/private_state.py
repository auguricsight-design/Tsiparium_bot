"""Shared private conversation state and lifecycle helpers."""

SOURCE_CHAT = "cipagames_source_chat_id"
GAME_FORM = "game_form"
GAME_PENDING = "game_form_pending"
RULES_EDIT = "game_rules_edit"
DATES_EDIT = "game_dates_edit"
INFO_SECTION = "cipainfo_add_section"
INFO_NAME = "cipainfo_add_section_name"

FLOW_BUSY_TEXT = "🐔 Спочатку заверши або відміни поточну форму."


def get_state(context, key, default=None):
    return context.user_data.get(key, default)


def set_state(context, key, value):
    context.user_data[key] = value


def pop_state(context, key):
    return context.user_data.pop(key, None)


def clear_info(context):
    pop_state(context, INFO_SECTION)
    pop_state(context, INFO_NAME)


def start_info(context, section, name):
    set_state(context, INFO_SECTION, section)
    set_state(context, INFO_NAME, name)


def start_game_form(context, form):
    pop_state(context, GAME_PENDING)
    set_state(context, GAME_FORM, form)


def stage_game_form(context, pending):
    pop_state(context, GAME_FORM)
    set_state(context, GAME_PENDING, pending)


def has_other_flow(context, allowed=()):
    return any(
        get_state(context, key)
        for key in (GAME_FORM, GAME_PENDING, RULES_EDIT, DATES_EDIT, INFO_SECTION)
        if key not in allowed
    )
