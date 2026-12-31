"""
Pagination utilities for catalog display.
"""
from typing import List, Dict, Any, Tuple
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from utils.categories import get_catalog_ui_text


def product_page_callback(product_id, return_callback, render_token=None):
    """Keep the actual origin on a button when it fits Telegram's byte limit."""
    base = f"product|{product_id}"
    suffix = f"|{render_token}" if render_token else ""
    parts = (return_callback or "").split("|")
    if parts[0] == "menu" and len(parts) == 2:
        compact = ["m", parts[1]]
    elif parts[0] == "category" and len(parts) == 3:
        compact = ["c", *parts[1:]]
    elif parts[0] == "subcategory" and len(parts) == 4:
        compact = ["s", *parts[1:]]
    elif parts[:2] == ["page", "searchref"] and len(parts) == 4:
        compact = ["q", *parts[2:]]
    else:
        compact = []
    if compact:
        candidate = base + "|" + "|".join(compact) + suffix
        if len(candidate.encode("utf-8")) <= 64:
            return candidate
    return base + suffix


def product_media_callback(product_id, return_callback, index):
    base = product_page_callback(product_id, return_callback)
    suffix = f"|a{index}"
    return base + suffix if len((base + suffix).encode("utf-8")) <= 64 else f"product|{product_id}{suffix}"


def product_media_index(data):
    last = (data or "").split("|")[-1]
    if last.startswith("a") and last[1:].isascii() and last[1:].isdigit() and len(last) <= 7:
        return int(last[1:])
    return None


def product_return_route(data, product_id):
    """Decode only well-formed catalog/search routes, including old view messages."""
    parts = (data or "").split("|")
    if product_media_index(data) is not None:
        parts.pop()
    if len(parts) < 4 or parts[0] != "product" or parts[1] != str(product_id):
        return None
    compact = parts[2:]
    if compact[-1].startswith("r") and len(compact[-1]) in (5, 9):
        compact = compact[:-1]
    if not compact or not compact[-1].isascii() or not compact[-1].isdigit():
        return None
    if not 1 <= int(compact[-1]) <= 1_000_000:
        return None
    if compact[0] == "m" and len(compact) == 2:
        route = ["menu", compact[-1]]
    elif compact[0] == "c" and len(compact) == 3 and compact[1]:
        route = ["category", *compact[1:]]
    elif compact[0] == "s" and len(compact) == 4 and all(compact[1:3]):
        route = ["subcategory", *compact[1:]]
    elif compact[0] == "q" and len(compact) == 3 and len(compact[1]) == 16 and all(c in "0123456789abcdef" for c in compact[1]):
        route = ["page", "searchref", *compact[1:]]
    else:
        return None
    result = "|".join(route)
    return result if len(result.encode("utf-8")) <= 64 else None


def create_pagination_keyboard(
    products: List[Dict[str, Any]],
    page: int,
    total_pages: int,
    callback_prefix: str,
    query: str = None,
    back_button_text: str = None,
    back_callback_data: str = None,
    product_render_token: str = None,
    product_return_callback: str = None,
    user_lang: str = "en",
) -> InlineKeyboardMarkup:
    """
    Create pagination keyboard with product buttons and navigation.
    
    Args:
        products: List of product dictionaries
        page: Current page number (1-indexed)
        total_pages: Total number of pages
        callback_prefix: Prefix for callback data (e.g., "catalog" or "search")
        query: Optional search query for search pagination
        back_button_text: Optional label for a final back/navigation button
        back_callback_data: Callback data for the final back/navigation button
    
    Returns:
        InlineKeyboardMarkup with product buttons and pagination controls
    """
    keyboard = []
    
    # Add product buttons (max 5 per page)
    for product in products:
        caption = product.get("caption", "No caption") or "No caption"
        # Trim caption to 50 chars max
        button_text = caption[:47] + "..." if len(caption) > 50 else caption
        if not button_text.strip():
            button_text = f"Product #{product['id']}"
        if str(product.get("stock_status") or "active").lower() == "out_of_stock":
            button_text = f"[SOLD OUT] {button_text}"
        
        callback_data = product_page_callback(product["id"], product_return_callback, product_render_token)
        keyboard.append([InlineKeyboardButton(button_text, callback_data=callback_data)])
    
    # Add pagination controls if more than 5 products
    if total_pages > 1:
        nav_buttons = []
        
        # Previous button
        if page > 1:
            if query:
                prev_data = f"page|{callback_prefix}|{query}|{page - 1}"
            else:
                prev_data = f"page|{callback_prefix}|{page - 1}"
            nav_buttons.append(InlineKeyboardButton(get_catalog_ui_text("button_previous_page", user_lang), callback_data=prev_data))
        
        # Page indicator
        nav_buttons.append(InlineKeyboardButton(get_catalog_ui_text("page_indicator", user_lang, page=page, total_pages=total_pages), callback_data="noop"))
        
        # Next button
        if page < total_pages:
            if query:
                next_data = f"page|{callback_prefix}|{query}|{page + 1}"
            else:
                next_data = f"page|{callback_prefix}|{page + 1}"
            nav_buttons.append(InlineKeyboardButton(get_catalog_ui_text("button_next_page", user_lang), callback_data=next_data))
        
        keyboard.append(nav_buttons)

    if back_button_text and back_callback_data:
        keyboard.append([InlineKeyboardButton(back_button_text, callback_data=back_callback_data)])
    
    return InlineKeyboardMarkup(keyboard)


def paginate_items(items: List[Any], page: int, per_page: int = 5) -> Tuple[List[Any], int]:
    """
    Paginate a list of items.
    
    Args:
        items: List of items to paginate
        page: Current page number (1-indexed)
        per_page: Number of items per page
    
    Returns:
        Tuple of (items_for_page, total_pages)
    """
    total_pages = (len(items) + per_page - 1) // per_page if items else 1
    page = max(1, min(page, total_pages))
    
    start_idx = (page - 1) * per_page
    end_idx = start_idx + per_page
    
    return items[start_idx:end_idx], total_pages

