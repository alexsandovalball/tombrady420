"""
Product view handler.
"""
import asyncio
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto, InputMediaVideo, InputMediaAnimation, InputMediaDocument
from telegram.ext import ContextTypes
from database import Database
from utils.helpers import send_media_message, is_admin, get_user_lang_async
from utils.navigation_screen import NavigationScreen
from utils.media_resolver import MediaResolver, collect_product_media
from utils.pagination import product_return_route, product_media_callback, product_media_index
from utils.categories import canonicalize_subcategory, format_category_info, get_catalog_ui_text
from translations.translator import translate_text_async

logger = logging.getLogger(__name__)
db = Database()

_DM_TO_ORDER_TEXT = {
    "en": "👆 DM TO ORDER: {contact}",
    "en-US": "👆 DM TO ORDER: {contact}",
    "de": "👆 Per DM bestellen: {contact}",
    "nl": "👆 DM om te bestellen: {contact}",
    "it": "👆 Scrivi in DM per ordinare: {contact}",
    "es": "👆 Envia DM para ordenar: {contact}",
    "fr": "👆 Envoyez un DM pour commander: {contact}",
}


def _build_dm_to_order_text(user_lang: str, order_contact: str) -> str:
    """Keep the order contact literal; usernames should never pass through translation."""
    lang = (user_lang or "en").strip()
    template = _DM_TO_ORDER_TEXT.get(lang) or _DM_TO_ORDER_TEXT.get(lang.split("-", 1)[0]) or _DM_TO_ORDER_TEXT["en"]
    return template.format(contact=order_contact or "")


def _build_media_unavailable_text(product: dict, caption: str) -> str:
    title = (caption or product.get("caption") or f"Product #{product.get('id')}").strip()
    snippet = title[:240] + ("..." if len(title) > 240 else "")
    return (
        "⚠️ Media temporarily unavailable for this bot.\n\n"
        f"Product: {snippet}\n"
        "You can still open this item from the shop or try again."
    )


def _build_media_caption(
    caption: str,
    category_info: str,
    *,
    stock_status: str = "active",
    failure_count: int = 0,
    total_media: int = 0,
) -> str:
    """Build a Telegram-safe media caption while preserving key context."""
    max_length = 1024
    normalized_caption = (caption or "No description").strip()
    extra_parts = [f"📂 {category_info}"]
    if stock_status == "out_of_stock":
        extra_parts.append("Sold out for now. Check related items or ask about restock.")
    if failure_count:
        extra_parts.append(
            f"⚠️ {failure_count} of {total_media} media file(s) could not be delivered by this bot."
        )

    suffix = "\n\n".join(part for part in extra_parts if part)
    if not suffix:
        return normalized_caption[:max_length]

    # Product copy is more important than repeated navigation context. If the
    # description itself fits Telegram's hard media-caption limit, keep it
    # complete and omit the suffix instead of trimming the product text.
    if len(normalized_caption) <= max_length and len(normalized_caption) + len(suffix) + 2 > max_length:
        return normalized_caption

    reserve = len(suffix) + 2
    if reserve >= max_length:
        return suffix[:max_length]

    available_for_caption = max_length - reserve
    if len(normalized_caption) > available_for_caption:
        trimmed = max(0, available_for_caption - 3)
        normalized_caption = normalized_caption[:trimmed].rstrip()
        if trimmed:
            normalized_caption += "..."

    return f"{normalized_caption}\n\n{suffix}"


def _build_admin_action_buttons(
    product_id: int,
    user_id: int,
    stock_status: str = "active",
) -> list[list[InlineKeyboardButton]]:
    if not is_admin(user_id):
        return []
    normalized_stock_status = (stock_status or "active").strip().lower()
    if normalized_stock_status == "out_of_stock":
        stock_button = InlineKeyboardButton("Restocked", callback_data=f"stock|{product_id}|active")
    else:
        stock_button = InlineKeyboardButton("Sold out", callback_data=f"stock|{product_id}|out_of_stock")
    return [
        [stock_button],
        [
            InlineKeyboardButton(
                "🔄 Recategorize",
                callback_data=f"recategorize|{product_id}"
            ),
            InlineKeyboardButton(
                "🗑 Delete this product",
                callback_data=f"delete|{product_id}"
            ),
        ],
    ]


def _build_navigation_buttons(back_callback: str, back_label: str) -> list[list[InlineKeyboardButton]]:
    return [[InlineKeyboardButton(back_label, callback_data=back_callback)]]


def _is_multi_video_album(media_list: list[tuple[str, str]]) -> bool:
    return sum(1 for _file_id, file_type in media_list if file_type == "video") > 1


def _has_duplicate_file_ids(media_list: list[tuple[str, str]]) -> bool:
    file_ids = [file_id for file_id, _file_type in media_list if file_id]
    return len(file_ids) != len(set(file_ids))


def _start_product_loading_action(context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> asyncio.Task:
    """Keep Telegram showing activity while a product album is being prepared."""
    async def _runner() -> None:
        while True:
            try:
                await context.bot.send_chat_action(chat_id=chat_id, action="upload_photo")
            except Exception:
                logger.debug("Unable to send product loading chat action", exc_info=True)
                return
            await asyncio.sleep(4)

    return asyncio.create_task(_runner(), name=f"product_loading_action:{chat_id}")


def _build_media_fallback_keyboard(
    product_id: int,
    bot_username: str,
    navigation_buttons: list[list[InlineKeyboardButton]],
    user_id: int,
    stock_status: str = "active",
):
    buttons = []
    if bot_username:
        buttons.append([InlineKeyboardButton("Open inline search", switch_inline_query_current_chat=str(product_id))])
    buttons.append([InlineKeyboardButton("Retry media", callback_data=f"product|{product_id}")])
    buttons.extend(_build_admin_action_buttons(product_id, user_id, stock_status))
    buttons.extend(navigation_buttons)
    return InlineKeyboardMarkup(buttons)


async def show_product_media(update: Update, context: ContextTypes.DEFAULT_TYPE, product_id: int, media_index: int | None = None):
    """Keep all media for the active view together; retire it on navigation."""
    async with NavigationScreen(update, context) as screen:
        await _show_product_media(update, context, product_id, screen, media_index)


async def _show_product_media(update, context, product_id, screen, media_index=None):
    loading_action_task: asyncio.Task | None = None
    try:
        product = await db.get_product(product_id)
        
        if not product:
            if update.callback_query:
                await update.callback_query.answer(
                    "❌ Product not found.",
                    show_alert=True
                )
            return
        
        # Get user's pagination state to determine back button behavior
        user_id = update.effective_user.id
        
        # Get user's language preference
        user_lang = await get_user_lang_async(user_id)
        back_to_catalog_label = get_catalog_ui_text("button_back_to_categories", user_lang)
        back_to_subcategory_label = get_catalog_ui_text("button_back_to_subcategories", user_lang)

        # An exact route from the active screen takes precedence over taxonomy.
        # An untracked notification/deep link has no verified originating page.
        source_view = screen.source_view(update)
        callback_parts = (getattr(update.callback_query, "data", "") or "").split("|")
        if media_index is not None and screen.state is not None:
            if source_view and (source_view.get("kind") != "product" or source_view.get("product_id") != product_id):
                return
        exact_origin = (
            source_view.get("kind") == "listing"
            and len(callback_parts) >= 3
            and callback_parts[0] == "product"
            and callback_parts[-1] == source_view.get("token")
        ) or (
            source_view.get("kind") == "product"
            and source_view.get("product_id") == product_id
        )
        product_category = str(product.get("category") or "").strip()
        product_subcategory = str(product.get("subcategory") or "").strip()
        if product_category and product_subcategory:
            product_subcategory = canonicalize_subcategory(product_category, product_subcategory)
        back_callback = "menu|1"  # Default fallback
        back_label = back_to_catalog_label

        if product_category and product_subcategory:
            back_callback = f"subcategory|{product_category}|{product_subcategory}|1"
            back_label = back_to_subcategory_label
        elif product_category:
            back_callback = f"category|{product_category}|1"
            back_label = back_to_catalog_label
        # The compact route on a listing button also survives process restarts.
        # Active view state is needed only for long origins and full search text.
        route = product_return_route(getattr(update.callback_query, "data", None), product_id)
        search_query = None
        if exact_origin:
            route = source_view.get("return_callback") or route
            search_query = source_view.get("search_query")
        if route and len(route.encode("utf-8")) <= 64:
            back_callback = route
            back_label = get_catalog_ui_text("button_back", user_lang)

        # Commit the route only after this media screen successfully renders.
        screen.view = {
            "kind": "product", "product_id": product_id,
            "return_callback": back_callback, "search_query": search_query,
        }
        marked_back = back_callback + "|r00000000"
        navigation_buttons = _build_navigation_buttons(
            marked_back if screen.state is not None and len(marked_back.encode("utf-8")) <= 64 else back_callback,
            back_label,
        )
        if media_index is None and exact_origin and source_view.get("kind") == "product":
            media_index = source_view.get("media_index", 0)
        if media_index is None:
            media_index = 0
        
        # Get caption and translate it
        original_caption = product.get("caption") or "No description"
        caption = original_caption
        
        # Translate caption if user language is not English
        if user_lang and user_lang not in ["en", "en-US"]:
            try:
                translated_caption = await translate_text_async(original_caption, user_lang)
                if len(translated_caption) <= 1024 or len(original_caption) > 1024:
                    caption = translated_caption
                else:
                    logger.info(
                        "Translated caption exceeds Telegram limit; using complete original "
                        "product_id=%s language=%s translated_length=%s original_length=%s",
                        product_id,
                        user_lang,
                        len(translated_caption),
                        len(original_caption),
                    )
            except Exception as e:
                logger.error(f"Error translating caption: {e}")
                # Keep original caption if translation fails
        
        category_info = format_category_info(product.get("category"), product.get("subcategory"), user_lang)
        
        # Collect all media information using the shared parser so historical
        # products and newer media-group products resolve the same way.
        media_list = collect_product_media(product)
        if not media_list:
            logger.warning("Product %s has no deliverable media entries", product_id)
            await screen.render_text(
                _build_media_unavailable_text(product, caption),
                parse_mode=None,
                reply_markup=_build_media_fallback_keyboard(
                    product_id,
                    context.bot.username or "",
                    navigation_buttons,
                    user_id,
                    product.get("stock_status") or "active",
                ),
            )
            return
        
        total_media = len(media_list)
        media_group_id = product.get("media_group_id")
        logger.info(
            f"show_product_media: product_id={product_id}, "
            f"raw_media_count={total_media}, "
            f"media_group_id={media_group_id}"
        )
        loading_action_task = _start_product_loading_action(context, update.effective_chat.id)
        
        product_bot = (product.get("bot_username") or "").lower()
        current_bot = (context.bot.username or "").lower()
        resolver = MediaResolver(context.bot, db)
        force_media_refresh = _is_multi_video_album(media_list) and bool(product_bot and current_bot and product_bot != current_bot)
        if screen.state is not None:
            # Only resolve the selected file, not an entire album. Each arrow
            # updates the same message and keeps the original listing route.
            index = max(0, min(media_index, total_media - 1))
            screen.view["media_index"] = index
            stock_status = str(product.get("stock_status") or "active").lower()
            carousel = []
            if total_media > 1:
                carousel.append([
                    InlineKeyboardButton("‹", callback_data=product_media_callback(product_id, back_callback, (index - 1) % total_media)),
                    InlineKeyboardButton(f"{index + 1}/{total_media}", callback_data="noop"),
                    InlineKeyboardButton("›", callback_data=product_media_callback(product_id, back_callback, (index + 1) % total_media)),
                ])
            buttons = carousel + navigation_buttons + _build_admin_action_buttons(product_id, user_id, stock_status)
            result = await resolver.resolve_media_for_bot(product, current_bot, index)
            if result.success and result.file_id:
                # The caption and existing navigation controls share the media message.
                contact = _build_dm_to_order_text(user_lang, await db.get_order_contact())
                detail = _build_media_caption(caption, category_info, stock_status=stock_status)
                if len(detail) + len(contact) + 2 <= 1024:
                    detail += "\n\n" + contact
                if await screen.render_media(result.file_id, media_list[index][1], detail, InlineKeyboardMarkup(buttons)):
                    return
            retry = [InlineKeyboardButton("Retry media", callback_data=product_media_callback(product_id, back_callback, index))]
            await screen.render_text(
                _build_media_unavailable_text(product, caption),
                reply_markup=InlineKeyboardMarkup([retry] + buttons),
            )
            return
        resolution_results = await asyncio.gather(*[
            resolver.resolve_media_for_bot(product, current_bot, idx, force_rehydrate=force_media_refresh)
            for idx, _media in enumerate(media_list)
        ], return_exceptions=True)

        def unpack_resolution_results(results):
            resolved = []
            failures = []
            for result, (_file_id, file_type) in zip(results, media_list):
                if isinstance(result, Exception):
                    failures.append(result)
                elif result.success and result.file_id:
                    resolved.append((result.file_id, file_type))
                else:
                    failures.append(result)
            return resolved, failures

        resolved_media_list, resolution_failures = unpack_resolution_results(resolution_results)

        if (
            len(resolved_media_list) == len(media_list)
            and len(media_list) > 1
            and _has_duplicate_file_ids(resolved_media_list)
        ):
            logger.warning(
                "Duplicate resolved media file_ids detected; forcing media refresh before album send",
                extra={"product_id": product_id, "media_count": len(media_list)},
            )
            resolution_results = await asyncio.gather(*[
                resolver.resolve_media_for_bot(product, current_bot, idx, force_rehydrate=True)
                for idx, _media in enumerate(media_list)
            ], return_exceptions=True)
            resolved_media_list, resolution_failures = unpack_resolution_results(resolution_results)

        using_copy_path = bool(product_bot and current_bot and product_bot != current_bot)
        if resolution_failures:
            logger.warning(
                "Product media fallback used",
                extra={
                    "product_id": product_id,
                    "current_bot": current_bot,
                    "original_bot": product_bot,
                    "failures": [getattr(f, "error", str(f)) for f in resolution_failures],
                    "fallback_used": not resolved_media_list,
                    "partial_media_count": len(resolved_media_list),
                },
            )
            if not resolved_media_list:
                await screen.send_text(
                    _build_media_unavailable_text(product, caption),
                    parse_mode=None,
                    reply_markup=_build_media_fallback_keyboard(
                        product_id,
                        current_bot,
                        navigation_buttons,
                        user_id,
                        product.get("stock_status") or "active",
                    ),
                )
                return

        media_list = resolved_media_list
        resolved_unique_count = len({file_id for file_id, _file_type in media_list if file_id})
        
        logger.info(
            f"show_product_media: product_id={product_id}, "
            f"deduped_media_count={len(media_list)}, "
            f"unique_media_count={resolved_unique_count}, "
            f"copy_path={using_copy_path}, "
            f"forced_refresh={force_media_refresh}"
        )
        
        # Build full caption within Telegram's media caption limits.
        stock_status = str(product.get("stock_status") or "active").lower()
        full_caption = _build_media_caption(
            caption,
            category_info,
            stock_status=stock_status,
            failure_count=len(resolution_failures),
            total_media=total_media,
        )
        
        # Create keyboard with back button and admin buttons
        keyboard_buttons = []

        # Add navigation buttons
        keyboard_buttons.extend(navigation_buttons)
        
        # Add delete and recategorize buttons for admins
        keyboard_buttons.extend(_build_admin_action_buttons(product_id, user_id, stock_status))
        
        keyboard = InlineKeyboardMarkup(keyboard_buttons)
        
        async def send_media_items_individually(reason: str) -> None:
            logger.info(
                f"show_product_media: product_id={product_id}, "
                f"sending {len(media_list)} media item(s) individually reason={reason}"
            )
            for idx, (file_id, file_type) in enumerate(media_list):
                item_caption = full_caption if idx == 0 else None
                try:
                    screen.record(await send_media_message(
                        context,
                        update.effective_chat.id,
                        file_id,
                        file_type,
                        caption=item_caption,
                        reply_markup=None
                    ))
                except Exception as send_error:
                    logger.error(f"Failed to send media {idx + 1}/{total_media}: {send_error}", exc_info=True)

        # Send all media at once.
        if len(media_list) == 1:
            # Single media - send with caption
            file_id, file_type = media_list[0]
            screen.record(await send_media_message(
                context,
                update.effective_chat.id,
                file_id,
                file_type,
                caption=full_caption,
                reply_markup=None
            ))
        else:
            # Multiple media - send as media group
            try:
                media_group = []
                unsupported_media = []  # Track media that can't be in groups
                caption_used = False  # Track if caption has been added to any media
                
                # Helper to get caption (only for first media item)
                def get_caption():
                    nonlocal caption_used
                    if not caption_used:
                        caption_used = True
                        return full_caption
                    return None
                
                for idx, (file_id, file_type) in enumerate(media_list):
                    if file_type == "photo":
                        media_group.append(InputMediaPhoto(media=file_id, caption=get_caption(), parse_mode=None))
                    elif file_type == "video":
                        media_group.append(InputMediaVideo(media=file_id, caption=get_caption(), parse_mode=None))
                    elif file_type == "animation":
                        media_group.append(InputMediaAnimation(media=file_id, caption=get_caption(), parse_mode=None))
                    elif file_type == "document":
                        # Documents can be in media groups (unlike audio/voice/video_note)
                        media_group.append(InputMediaDocument(media=file_id, caption=get_caption(), parse_mode=None))
                    elif file_type in ["audio", "voice", "video_note"]:
                        # These types cannot be in media groups - send separately
                        # Caption will be added to first media item encountered
                        unsupported_media.append((file_id, file_type, get_caption()))
                    else:
                        # Unknown type - log and skip
                        logger.warning(f"Unknown media type '{file_type}' for product {product_id}, skipping")
                
                # Send media group if we have any supported media
                if media_group:
                    logger.info(
                        f"show_product_media: product_id={product_id}, "
                        f"sending media_group with {len(media_group)} items"
                    )
                    sent = await context.bot.send_media_group(
                        chat_id=update.effective_chat.id,
                        media=media_group
                    )
                    screen.record(sent)
                    sent_count = len(sent or [])
                    logger.info(
                        f"show_product_media: product_id={product_id}, "
                        f"media_group_sent requested={len(media_group)} returned={sent_count}"
                    )
                    if sent_count == 0:
                        raise RuntimeError(
                            f"send_media_group returned {sent_count}/{len(media_group)} messages"
                        )
                    if sent_count < len(media_group):
                        logger.warning(
                            "send_media_group delivered only %s/%s items; sending missing media individually",
                            sent_count,
                            len(media_group),
                        )
                        # Keep the product presentation coherent. If Telegram only
                        # accepts part of the album, do not dribble the remainder
                        # out as separate messages, because that breaks the album
                        # experience users expect. We log the short send and stop
                        # here so the delivered album stays visually grouped.
                        #
                        # The full individual fallback is still available if the
                        # album send raises and we never get a usable group at all.
                
                # Send unsupported media types individually
                for file_id, file_type, item_caption in unsupported_media:
                    screen.record(await send_media_message(
                        context,
                        update.effective_chat.id,
                        file_id,
                        file_type,
                        caption=item_caption,
                        reply_markup=None
                    ))
                    
            except Exception as e:
                logger.exception(f"Error sending media group: {e}")
                logger.info(
                    f"show_product_media: product_id={product_id}, "
                    f"using album fallback (individual send) for {len(media_list)} items"
                )
                await send_media_items_individually("album_exception")
        
        # Get order contact
        order_contact = await db.get_order_contact()

        dm_message = _build_dm_to_order_text(user_lang, order_contact)
        if stock_status == "out_of_stock":
            dm_message = f"Sold out for now. Ask about restock.\n\n{dm_message}"
        
        # Send DM message with keyboard separately
        await screen.send_text(
            dm_message,
            parse_mode=None,
            reply_markup=keyboard
        )

    except Exception as e:
        logger.exception(f"Error showing product media: {e}")
        if update.callback_query:
            try:
                await update.callback_query.answer(
                    "❌ An error occurred while loading the product.",
                    show_alert=True
                )
            except Exception:
                logger.debug("Unable to answer failed product callback", exc_info=True)
    finally:
        if loading_action_task:
            loading_action_task.cancel()

async def handle_product_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle product button callback."""
    callback_data = update.callback_query.data
    parts = callback_data.split("|")
    
    if len(parts) >= 2 and parts[0] == "product":
        product_id = int(parts[1])
        media_index = product_media_index(callback_data)
        await show_product_media(update, context, product_id, media_index)
    else:
        await update.callback_query.answer("Invalid callback data", show_alert=True)

