"""Shared game authorization rules."""

from core.telegram_helpers import is_chat_admin


async def _can_manage_game(
    game,
    user,
    source_chat_id,
    context,
):
    if not user:
        return False

    if await is_chat_admin(
        source_chat_id,
        user.id,
        context,
    ):
        return True

    if game["author_user_id"]:
        return (
            int(game["author_user_id"])
            == user.id
        )

    if user.username and game["author"]:
        return (
            game["author"].strip().lower()
            == f"@{user.username}".lower()
        )

    return False
