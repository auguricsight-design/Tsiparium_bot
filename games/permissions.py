"""Shared game authorization rules."""

from telegram.constants import ChatMemberStatus
from telegram.error import TelegramError


async def _get_group_member(source_chat_id, user, context):
    """Return a current group member, or None when access cannot be verified."""
    if not user or source_chat_id >= 0:
        return None
    try:
        member = await context.bot.get_chat_member(
            chat_id=source_chat_id, user_id=user.id,
        )
    except TelegramError:
        return None

    if member.status in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED):
        return None
    if member.status == ChatMemberStatus.RESTRICTED and not member.is_member:
        return None
    return member


async def _can_manage_game(game, user, source_chat_id, context):
    member = await _get_group_member(source_chat_id, user, context)
    if member is None:
        return False

    if member.status in (ChatMemberStatus.ADMINISTRATOR, ChatMemberStatus.OWNER):
        return True

    if game["author_user_id"]:
        return int(game["author_user_id"]) == user.id

    if user.username and game["author"]:
        return game["author"].strip().lower() == f"@{user.username}".lower()

    return False
