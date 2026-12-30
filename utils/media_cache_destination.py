"""Explicit operator-authorized destination for temporary media cache copies."""
import asyncio
import logging

from configs.config import Config

logger = logging.getLogger(__name__)
_CACHE_SETTING = "media_cache_chat_id"
_checks = {}


def is_cache_group(chat):
    """Only non-public groups are eligible; never private DMs or source channels."""
    return (
        getattr(chat, "type", None) in ("group", "supergroup")
        and isinstance(getattr(chat, "id", None), int)
        and chat.id < 0
        and chat.id != Config.CHANNEL_ID
        and not getattr(chat, "username", None)
        and not getattr(chat, "active_usernames", None)
    )


async def get_media_cache_chat_id(db):
    value = await db.get_bot_setting(_CACHE_SETTING)
    try:
        chat_id = int(value)
    except (ValueError, TypeError):
        return None
    return chat_id if chat_id < 0 and chat_id != Config.CHANNEL_ID else None


async def _verify_group(bot, chat_id):
    try:
        chat = await bot.get_chat(chat_id)
        return chat.id == chat_id and is_cache_group(chat)
    except Exception:
        logger.warning("Media cache group unavailable for current bot; skipping refresh")
        return False


async def resolve_media_cache_destination(bot, db, source_chat_id):
    """No configured/accessible group means no temporary forwarding at all."""
    chat_id = await get_media_cache_chat_id(db)
    if chat_id is None or str(chat_id) == str(source_chat_id):
        logger.debug("Media cache group not configured or equals source; skipping refresh")
        return None

    # Coalesce only overlapping membership checks. Recheck after each batch so
    # revocation or conversion to a public group cannot silently redirect copies.
    key = (id(bot), chat_id)
    task = _checks.get(key)
    if task is None or task.done():
        task = asyncio.create_task(_verify_group(bot, chat_id))
        _checks[key] = task

        def forget(done):
            if _checks.get(key) is done:
                _checks.pop(key, None)

        task.add_done_callback(forget)
    if not await asyncio.shield(task):
        return None
    # A setup change during the membership check must not use the old group.
    return chat_id if await get_media_cache_chat_id(db) == chat_id else None
