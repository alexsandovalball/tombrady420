"""Track only bot-created, transient private-chat navigation screens."""
import asyncio
import logging

from utils.safe_send import safe_send_message, safe_edit_message_text, safe_update_message

logger = logging.getLogger(__name__)
_STATE_KEY = "_navigation_screen"


class NavigationScreen:
    """Serialize screen changes; retire old messages only after a new screen works."""

    def __init__(self, update, context):
        self.bot = context.bot
        self.chat = update.effective_chat
        self.chat_id = getattr(self.chat, "id", None)
        self.state = None
        data = getattr(context, "chat_data", None)
        if getattr(self.chat, "type", None) == "private" and data is not None:
            self.state = data.setdefault(_STATE_KEY, {"lock": asyncio.Lock(), "ids": ()})
        self.view = None
        self.sent = []
        self.committed = False

    async def __aenter__(self):
        if self.state is not None:
            await self.state["lock"].acquire()
        return self

    async def __aexit__(self, exc_type, exc, tb):
        try:
            if self.state is not None and not self.committed:
                # A partial render must not replace a working navigation screen.
                await self._delete(self.sent)
        finally:
            if self.state is not None:
                self.state["lock"].release()

    async def _delete(self, message_ids):
        ids = list(dict.fromkeys(message_ids))
        for start in range(0, len(ids), 100):
            batch = ids[start:start + 100]
            try:
                if len(batch) == 1:
                    await self.bot.delete_message(chat_id=self.chat_id, message_id=batch[0])
                else:
                    await self.bot.delete_messages(chat_id=self.chat_id, message_ids=batch)
            except Exception as exc:
                # Telegram may reject deletion (e.g. message already gone or too old).
                logger.debug("Navigation cleanup skipped %s message(s): %s", len(batch), exc)

    def record(self, messages):
        """Remember successful send receipts, including every member of an album."""
        if isinstance(messages, (tuple, list)):
            for message in messages:
                self.record(message)
        elif self.state is not None:
            message_id = getattr(messages, "message_id", None)
            if isinstance(message_id, int) and message_id > 0:
                self.sent.append(message_id)
        return messages

    def source_view(self, update):
        """Read route metadata only from the exact active callback message."""
        message_id = getattr(getattr(update.callback_query, "message", None), "message_id", None)
        if self.state is not None and message_id in self.state["ids"]:
            return self.state.get("view") or {}
        return {}

    async def finish(self, result, *, edited_id=None):
        """Publish the new screen before retiring only our own previous screen."""
        if result is None or result is False:
            return result
        if self.state is not None:
            if edited_id is None:
                self.record(result)
            else:
                self.sent.append(edited_id)
            if self.sent:
                previous = self.state["ids"]
                self.state["ids"] = tuple(dict.fromkeys(self.sent))
                self.state["view"] = self.view
                self.committed = True
                await self._delete(mid for mid in previous if mid not in self.state["ids"])
        return result

    async def send_text(self, text, *, reply_markup=None, parse_mode=None):
        result = await safe_send_message(
            self.bot, chat_id=self.chat_id, text=text,
            reply_markup=reply_markup, parse_mode=parse_mode,
        )
        return await self.finish(result)


async def show_navigation_text(update, context, text, *, reply_markup=None, parse_mode=None, view=None):
    """Edit the known text screen in place, or send then retire the old screen."""
    async with NavigationScreen(update, context) as screen:
        screen.view = view
        if screen.state is None:
            result = await safe_update_message(update, context, text, reply_markup, parse_mode)
            if result is None and update.callback_query and screen.chat_id is not None:
                return await screen.send_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
            return result
        query = update.callback_query
        message = getattr(query, "message", None)
        message_id = getattr(message, "message_id", None)
        if message_id in screen.state["ids"] and getattr(message, "text", None) is not None:
            # A no-op update need not perform another Telegram API request.
            if parse_mode is None and message.text == text and message.reply_markup == reply_markup:
                return await screen.finish(message, edited_id=message_id)
            result = await safe_edit_message_text(
                context.bot, chat_id=screen.chat_id, message_id=message_id,
                text=text, reply_markup=reply_markup, parse_mode=parse_mode,
            )
            if result is not None and result is not False:
                return await screen.finish(result, edited_id=message_id)
        # Untracked callback messages may be real notifications; never delete them.
        return await screen.send_text(text, reply_markup=reply_markup, parse_mode=parse_mode)


async def preserve_navigation_message(update, context):
    """An administrative action may turn a screen into a persistent confirmation."""
    message_id = getattr(getattr(update.callback_query, "message", None), "message_id", None)
    async with NavigationScreen(update, context) as screen:
        if screen.state is not None and message_id in screen.state["ids"]:
            screen.state["ids"] = tuple(mid for mid in screen.state["ids"] if mid != message_id)
