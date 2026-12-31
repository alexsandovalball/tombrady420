"""
Search handlers.
"""
import logging
import hashlib
import secrets
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, MessageHandler, filters
from database import Database
from utils.pagination import create_pagination_keyboard, paginate_items
from utils.fuzzy_search import rank_products_for_query
from translations.translator import get_translated_string_async
from utils.safe_send import handle_handler_error
from utils.navigation_screen import show_navigation_text, NavigationScreen
from utils.helpers import get_user_lang_async

logger = logging.getLogger(__name__)
db = Database()

_BOT_SEARCH_SCORE_CUTOFF = 70
_BOT_SEARCH_MAX_RESULTS = 100


def search_reference(query: str) -> str:
    return hashlib.sha256(query.encode("utf-8")).hexdigest()[:16]


async def handle_search_reference(update, context, reference: str, page: int):
    """Resolve an exact query from the current view, or its existing saved record."""
    async with NavigationScreen(update, context) as screen:
        original = screen.source_view(update).get("search_query")
    if not isinstance(original, str) or search_reference(original) != reference:
        saved = await db.get_last_search(update.effective_user.id)
        original = (saved or {}).get("query")
    if not isinstance(original, str) or search_reference(original) != reference:
        await update.callback_query.answer("Search expired. Please enter your search again.", show_alert=True)
        return
    await handle_search_pagination(update, context, original, page, encoded_query=False)


async def _catalog_back_keyboard(user_lang: str) -> InlineKeyboardMarkup:
    back_text = await get_translated_string_async("button_back_to_categories", user_lang)
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(back_text, callback_data="categories")]
    ])


def _rank_bot_search_results(all_products: list, query: str) -> list:
    return rank_products_for_query(
        all_products,
        query,
        score_cutoff=_BOT_SEARCH_SCORE_CUTOFF,
        limit=_BOT_SEARCH_MAX_RESULTS,
    )


async def handle_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle natural language search."""
    query = update.message.text.strip()

    # Get user's language preference
    user_id = update.effective_user.id
    user_lang = await get_user_lang_async(user_id)

    if not query or len(query) < 2:
        search_min_chars_text = await get_translated_string_async("search_min_chars", user_lang)
        await show_navigation_text(update, context,
            search_min_chars_text,
            reply_markup=await _catalog_back_keyboard(user_lang),
        )
        return

    try:
        # Get all products for fuzzy search
        all_products = await db.get_all_products_for_search()

        if not all_products:
            catalog_empty_text = await get_translated_string_async("catalog_empty", user_lang)
            await show_navigation_text(update, context,
                catalog_empty_text,
                reply_markup=await _catalog_back_keyboard(user_lang),
            )
            return

        # Perform ranked fuzzy search using the same closeness-first behavior
        # as inline/WebApp search, without broad SEO expansion noise.
        matched_products = _rank_bot_search_results(all_products, query)

        if not matched_products:
            no_products_found_text = await get_translated_string_async("no_products_found", user_lang, query=query)
            await show_navigation_text(update, context,
                no_products_found_text,
                reply_markup=await _catalog_back_keyboard(user_lang),
            )
            return

        # Show first page of results
        await show_search_results(update, context, query, matched_products, page=1)

    except Exception as e:
        await handle_handler_error(update, user_id, e, "Error handling search", logger)


async def show_search_results(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    query: str,
    matched_products: list,
    page: int = 1
):
    """Show search results with pagination."""
    user_id = update.effective_user.id

    try:
        # Get user's language preference
        user_lang = await get_user_lang_async(user_id)

        # Paginate results
        products_page, total_pages = paginate_items(matched_products, page, per_page=5)
        page = max(1, min(page, total_pages))

        # Save pagination state
        await db.save_pagination_state(user_id, "search", query, page)
        await db.save_last_search(user_id, query, page)

        # Use a short reference rather than truncating a query or exceeding
        # Telegram's 64-byte callback limit (especially with non-ASCII text).
        reference = search_reference(query)
        render_token = "r" + secrets.token_hex(4)
        keyboard = create_pagination_keyboard(
            products_page,
            page,
            total_pages,
            "searchref",
            query=reference,
            product_render_token=render_token,
            product_return_callback=f"page|searchref|{reference}|{page}",
            back_button_text=await get_translated_string_async("button_back_to_categories", user_lang),
            back_callback_data="categories",
            user_lang=user_lang,
        )

        # Use translated search results text
        text = await get_translated_string_async("search_results", user_lang, count=len(matched_products), query=query)
        text += "\n" + await get_translated_string_async("search_showing", user_lang, count=len(products_page))

        # Replace the previous navigation screen.
        await show_navigation_text(update, context, text, reply_markup=keyboard, parse_mode="Markdown", view={
            "kind": "listing", "token": render_token, "search_query": query,
            "return_callback": f"page|searchref|{reference}|{page}",
        })

    except Exception as e:
        await handle_handler_error(update, user_id, e, "Error showing search results", logger)


async def handle_search_pagination(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    query: str,
    page: int,
    *, encoded_query: bool = True
):
    """Handle search pagination callback."""
    try:
        # Restore pipe characters in query
        original_query = query.replace("_PIPE_", "|") if encoded_query else query
        
        # Get all products and re-run search
        all_products = await db.get_all_products_for_search()
        matched_products = _rank_bot_search_results(all_products, original_query)
        
        if not matched_products:
            await update.callback_query.answer(
                "No products found for this query.",
                show_alert=True
            )
            return
        
        await show_search_results(update, context, original_query, matched_products, page)
        
    except Exception as e:
        logger.error(f"Error handling search pagination: {e}")
        await update.callback_query.answer(
            "An error occurred. Please try again.",
            show_alert=True
        )

