"""Helpers for website links in Telegram keyboards."""

from __future__ import annotations

from typing import Optional

from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from configs.config import Config
from translations.translator import get_translated_string_async
from utils.deeplinks import build_webapp_product_url, normalize_webapp_url


def build_webapp_button(
    text: str,
    *,
    product_id: Optional[int] = None,
) -> Optional[InlineKeyboardButton]:
    """Return a public website link independent of the sending bot."""
    origin = Config.STOREFRONT_DOMAIN or Config.WEB_APP_URL
    url = normalize_webapp_url(origin) if product_id is None else build_webapp_product_url(origin, product_id)

    if not url:
        return None

    return InlineKeyboardButton(text, url=url)


async def build_welcome_keyboard(
    user_lang: str,
    *,
    is_subscribed: bool,
) -> InlineKeyboardMarkup:
    """Build the shared welcome keyboard with website and in-bot entry points."""
    open_shop_text = await get_translated_string_async("open_shop", user_lang)
    browse_in_bot_text = await get_translated_string_async("browse_in_bot", user_lang)
    change_language_text = await get_translated_string_async("change_language", user_lang)

    keyboard_buttons: list[list[InlineKeyboardButton]] = []
    webapp_button = build_webapp_button(open_shop_text)
    if webapp_button:
        keyboard_buttons.append([webapp_button])

    keyboard_buttons.append([
        InlineKeyboardButton(browse_in_bot_text, callback_data="categories")
    ])
    keyboard_buttons.append([
        InlineKeyboardButton(change_language_text, callback_data="open_language_settings")
    ])

    if not is_subscribed:
        resubscribe_text = await get_translated_string_async("resubscribe_notifications", user_lang)
        keyboard_buttons.append([
            InlineKeyboardButton(resubscribe_text, callback_data="toggle_notifications")
        ])

    return InlineKeyboardMarkup(keyboard_buttons)


async def build_catalog_keyboard(user_lang: str) -> InlineKeyboardMarkup:
    """Build a compact navigation keyboard with website access where available."""
    browse_in_bot_text = await get_translated_string_async("browse_in_bot", user_lang)
    keyboard_buttons: list[list[InlineKeyboardButton]] = []

    webapp_button = build_webapp_button(await get_translated_string_async("open_shop", user_lang))
    if webapp_button:
        keyboard_buttons.append([webapp_button])

    keyboard_buttons.append([
        InlineKeyboardButton(browse_in_bot_text, callback_data="categories")
    ])
    return InlineKeyboardMarkup(keyboard_buttons)
