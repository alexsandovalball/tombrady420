"""Track only bot-created, transient private-chat navigation screens."""
import asyncio
import logging
import re
import secrets
from pathlib import Path

from telegram import InputMediaPhoto, InputMediaVideo, InputMediaAnimation, InputMediaDocument, InputMediaAudio, InputFile
from telegram.error import BadRequest, TelegramError

from utils.safe_send import safe_send_message, safe_update_message

logger = logging.getLogger(__name__)
_STATE_KEY = "_navigation_screen"
_PANEL_PATH = Path(__file__).resolve().parents[1] / "webapp" / "assets" / "site-icon-emoji.png"
_MEDIA_TYPES = {
    "photo": InputMediaPhoto, "video": InputMediaVideo,
    "animation": InputMediaAnimation, "document": InputMediaDocument,
    "audio": InputMediaAudio,
}
_REPLACE = object()
_REJECTED = object()



class NavigationScreen:
    """Serialize screen changes; retire old messages only after a new screen works."""

    def __init__(self, update, context):
        self.bot = context.bot
        self.update = update
        self.chat = update.effective_chat
        self.chat_id = getattr(self.chat, "id", None)
        self.state = None
        data = getattr(context, "chat_data", None)
        if getattr(self.chat, "type", None) == "private" and data is not None:
            self.state = data.setdefault(_STATE_KEY, {"lock": asyncio.Lock(), "ids": ()})
        self.view = None
        self.kind = None
        self.sent = []
        self.committed = False

    async def __aenter__(self):
        if self.state is not None:
            await self.state["lock"].acquire()
            if not self.state["ids"]:
                self._recover_marked_callback()
        return self

    def _recover_marked_callback(self):
        # On a restart, adopt only a bot-authored, non-album message whose
        # inline controls identify it as a navigation screen. A notification's
        # plain product link is not sufficient.
        message = getattr(self.update.callback_query, "message", None)
        author = getattr(message, "from_user", None)
        if not message or getattr(author, "id", None) is None or getattr(author, "id", None) != getattr(self.bot, "id", None) or getattr(message, "media_group_id", None):
            return
        markup = getattr(message, "reply_markup", None)
        for row in getattr(markup, "inline_keyboard", ()):
            for button in row:
                data = button.callback_data or ""
                parts = data.split("|")
                if parts[0] in ("menu", "category", "subcategory", "browse_category", "categories", "page", "product") and re.fullmatch(r"r[0-9a-f]{4}|r[0-9a-f]{8}|a[0-9]{1,6}", parts[-1]):
                    self.state["ids"] = (message.message_id,)
                    self.state["kind"] = "text" if getattr(message, "text", None) is not None else "media"
                    return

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
                logger.warning("Navigation cleanup skipped %s message(s): %s", len(batch), type(exc).__name__)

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
                self.state["kind"] = self.kind
                if edited_id is None or "trace" not in self.state:
                    self.state["trace"] = secrets.token_hex(6)
                logger.info("Navigation screen %s trace=%s tracked_messages=%d kind=%s",
                            "edited" if edited_id is not None else "created",
                            self.state["trace"], len(self.state["ids"]), self.kind or "legacy")
                self.committed = True
                await self._delete(mid for mid in previous if mid not in self.state["ids"])
        return result

    async def send_text(self, text, *, reply_markup=None, parse_mode=None):
        self.kind = "album" if self.sent else "text"
        result = await safe_send_message(
            self.bot, chat_id=self.chat_id, text=text,
            reply_markup=reply_markup, parse_mode=parse_mode,
        )
        return await self.finish(result)

    def anchor(self):
        if self.state is not None and self.state["ids"]:
            if self.state.get("kind") == "album":
                return self.state["ids"][-1]  # The control message after the album.
            if len(self.state["ids"]) == 1:
                return self.state["ids"][0]
        return None

    async def _edit(self, method, message_id, **kwargs):
        """Only replace after a definitive rejection; ambiguous failures leave the screen intact."""
        try:
            return await method(chat_id=self.chat_id, message_id=message_id, **kwargs)
        except BadRequest as exc:
            error = str(exc).lower()
            if "message is not modified" in error:
                return True
            if any(reason in error for reason in (
                "message to edit not found", "message can't be edited",
                "message cannot be edited", "message_id_invalid",
            )):
                return _REPLACE
            reason = (
                "formatting" if "parse entities" in error or "end of the entity" in error else
                "media" if any(word in error for word in ("media", "photo", "file", "image")) else
                "text_limit" if "too long" in error else
                "unsupported_transition" if "no text" in error or "can't edit" in error else
                "other"
            )
            logger.warning("Navigation edit rejected method=%s reason=%s",
                           getattr(method, "__name__", "edit"), reason)
            return _REJECTED
        except TelegramError as exc:
            logger.warning("Navigation edit deferred: %s", type(exc).__name__)
        return None

    def _panel(self, text, parse_mode):
        media = InputFile(_PANEL_PATH.read_bytes(), filename="menu.png")
        return InputMediaPhoto(media=media, caption=text, parse_mode=parse_mode)

    async def render_text(self, text, *, reply_markup=None, parse_mode=None):
        """Reuse the anchor for commands and callbacks, including media-to-menu transitions."""
        message_id = self.anchor()
        kind = self.state.get("kind") if self.state is not None else None
        if not message_id or kind not in ("text", "media", "panel", "album"):
            return await self.send_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        # Telegram cannot remove media from a message using editMessageText.
        # Replace the product media with a neutral menu icon, never leave the
        # previous product image beneath another page's controls.
        if kind not in ("text", "album") and len(text.encode("utf-16-le")) // 2 > 1024:
            return await self.send_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        for mode in (parse_mode, None) if parse_mode else (None,):
            if kind in ("text", "album"):
                self.kind = "text"
                result = await self._edit(self.bot.edit_message_text, message_id,
                                          text=text, parse_mode=mode, reply_markup=reply_markup)
            elif kind == "panel":
                self.kind = "panel"
                result = await self._edit(self.bot.edit_message_caption, message_id,
                                          caption=text, parse_mode=mode, reply_markup=reply_markup)
            else:
                self.kind = "panel"
                result = await self._edit(self.bot.edit_message_media, message_id,
                                          media=self._panel(text, mode), reply_markup=reply_markup)
            if result is _REPLACE:
                return await self.send_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
            if result is _REJECTED:
                continue
            if result:
                return await self.finish(result, edited_id=message_id)
            # An ambiguous network failure must not create another message.
            return None
        # Telegram definitely rejected the edits. Publish one replacement
        # before retiring the old screen so Back never silently stalls.
        return await self.send_text(text, reply_markup=reply_markup, parse_mode=parse_mode)

    async def render_media(self, file_id, file_type, caption, reply_markup):
        """One file and its controls in one message; never send an album for private navigation."""
        media_class = _MEDIA_TYPES.get(file_type)
        if media_class is None and file_type not in ("voice", "video_note"):
            return None
        message_id = self.anchor()
        if message_id and media_class is not None and self.state.get("kind") != "uneditable":
            result = await self._edit(
                self.bot.edit_message_media, message_id,
                media=media_class(media=file_id, caption=caption, parse_mode=None),
                reply_markup=reply_markup,
            )
            if result is not _REPLACE:
                if result is _REJECTED:
                    return None
                if result:
                    self.kind = "media"
                    return await self.finish(result, edited_id=message_id)
                return None
        try:
            params = {file_type: file_id, "reply_markup": reply_markup}
            if file_type != "video_note":
                params.update(caption=caption, parse_mode=None)
            result = await getattr(self.bot, "send_" + file_type)(chat_id=self.chat_id, **params)
        except TelegramError as exc:
            logger.warning("Navigation media send rejected: %s", type(exc).__name__)
            return None
        self.kind = "media" if media_class is not None else "uneditable"
        return await self.finish(result)


async def show_navigation_text(update, context, text, *, reply_markup=None, parse_mode=None, view=None):
    async with NavigationScreen(update, context) as screen:
        screen.view = view
        if screen.state is None:
            result = await safe_update_message(update, context, text, reply_markup, parse_mode)
            if result is None and update.callback_query and screen.chat_id is not None:
                return await screen.send_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
            return result
        return await screen.render_text(text, reply_markup=reply_markup, parse_mode=parse_mode)


async def preserve_navigation_message(update, context):
    """An administrative action may turn a screen into a persistent confirmation."""
    message_id = getattr(getattr(update.callback_query, "message", None), "message_id", None)
    async with NavigationScreen(update, context) as screen:
        if screen.state is not None and message_id in screen.state["ids"]:
            screen.state["ids"] = tuple(mid for mid in screen.state["ids"] if mid != message_id)
            if screen.state.get("kind") == "album":
                screen.state["kind"] = "legacy"
