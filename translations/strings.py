"""
Translatable strings for the bot.
All user-facing messages should be defined here.
"""

# Base strings in English - these will be translated on the fly
def get_strings():
    """Get translatable strings."""
    return {
        # Start command
        "welcome_with_contact": "👋 Welcome, {name}!\n\nI'm your media product catalog bot. I help you browse and search products from our catalog.\n\nUse /menu to view all products or simply type what you're looking for!\n\n💬 DM {contact} TO ORDER",
        "user_commands_info": "📋 Available Commands:\n• /menu - Browse the product catalog\n• /language - Change your language\n• /subscribe - Enable notifications\n• /unsubscribe - Disable notifications",
        "admin_commands_info": "👨‍💼 Admin Commands:\n• /start - Welcome message\n• /menu - View catalog\n• /language - Change bot language\n• /users - Manage users\n• /botusers - View users by bot instance\n• /send - Send message to user\n• /broadcast - Broadcast to all users\n• /block - Block a user\n• /unblock - Unblock a user\n• /setcontact - Set order contact\n• /setlink - Set contacts link\n• /recategorize - Recategorize products\n• /clearcache - Clear file ID cache\n• /prunebots - Prune inactive bot users\n• /reinitbots - Reinitialise all bot instances\n• /enable_broadcasts - Enable broadcasts in this group/channel\n• /disable_broadcasts - Disable broadcasts in this group/channel\n• /list_broadcasts - List all broadcast destinations\n• /nuke - Delete all products",
        "notifications_enabled": "🔔 **Notifications Enabled!**\n\nYou will now receive notifications when new products are added to the catalog.\n\nUse /unsubscribe to stop receiving notifications.",
        "notifications_disabled": "🔕 **Notifications Disabled**\n\nYou will no longer receive notifications about new products.\n\nUse /subscribe to enable notifications again.",
        
        # Menu
        "product_categories": "📂 **Product Categories**\n\nSelect a category to browse products:",
        "all_products": "📦 All Products",
        "view_catalog": "📋 View Catalog",
        "open_shop": "🛍️ Open Shop",
        "browse_in_bot": "📋 Browse in Bot",
        "resubscribe_notifications": "🔔 Resubscribe to Notifications",
        
        # Category names
        "category_cartridges": "🛒 Cartridges",
        "category_edibles": "🍫 Edibles",
        "category_concentrates": "💎 Concentrates",
        "category_prerolls": "🚬 Pre-Rolls",
        "category_shrooms": "🍄 Shrooms",
        "category_flower": "🌸 Flower",
        "category_datedproofs": "📅 Dated Proofs",
        "category_clienttouchdowns": "✈️ Client Touchdowns",
        "category_announcements": "📢 Announcements",
        
        # Subcategory names - CARTRIDGES
        "subcategory_authentics": "Authentics",
        "subcategory_replicas": "Replicas",
        
        # Subcategory names - EDIBLES
        "subcategory_flower_edibles": "Flower Edibles",
        "subcategory_shroom_edibles": "Shroom Edibles",
        
        # Subcategory names - CONCENTRATES
        "subcategory_solventless":              "🌿 Solventless",
        "subcategory_live_resin_and_extracts":  "🔥 Live Resin & Extracts",
        "subcategory_oils_and_isolates":        "💧 Oils & Isolates",
        "subcategory_hash_and_kief":            "Hashish",
        "subcategory_others":                   "📦 Others",
        
        # Subcategory names - PREROLLS
        "subcategory_flower_prerolls": "Flower Pre-Rolls",
        "subcategory_infused_flower_prerolls": "Infused Flower Pre-Rolls",
        
        # Subcategory names - FLOWER
        "subcategory_topshelfcandy": "Top Shelf Candy",
        "subcategory_exotics": "Exotics",
        "subcategory_lightdeps": "Light Deps",
        "subcategory_lightassist": "Light Assist",
        "subcategory_lows": "Lows",
        "subcategory_moonrocks_and_snowcaps": "🌙 Moonrocks/Snowcaps",
        
        # Buttons
        "button_back": "« Back",
        "button_next_page": "Next »",
        "button_previous_page": "« Previous",
        "button_back_to_categories": "« Back to Categories",
        "button_back_to_menu": "« Back to Menu",
        "button_back_to_subcategories": "🔙 Back to Subcategories",
        "button_view_product": "👁️ View",
        "change_language": "🌐 Change Language",
        "button_refresh": "🔄 Refresh",
        "button_all_in_category": "📦 All {category}",
        
        # Search
        "search_results": "🔍 **Search Results**\n\nFound {count} products matching \"{query}\":",
        "no_results": "No products found matching \"{query}\".",
        "search_prompt": "💬 Type what you're looking for to search the catalog!",
        "search_min_chars": "🔍 Please enter at least 2 characters to search.",
        "search_showing": "Showing {count} on this page",
        "translation_incomplete": "Some text may remain in its original language.",
        "catalog_empty": "📭 The catalog is empty. No products available yet.",
        "no_products_found": "❌ No products found for '{query}'. Try different keywords.",
        
        # Product view
        "product_info": "📦 **Product Details**\n\n{category}\n🆔 ID: {id}",
        "uncategorized": "Uncategorized",
        "dm_to_order": "👆 DM TO ORDER: {contact}",
        
        # Admin
        "product_deleted": "✅ Product deleted successfully.",
        "user_blocked": "🚫 User {user_id} has been blocked.",
        "user_unblocked": "✅ User {user_id} has been unblocked.",
        
        # Errors
        "error_occurred": "❌ An error occurred. Please try again.",
        "no_permission": "❌ You don't have permission to use this command.",
        "product_not_found": "❌ Product not found.",
        
        # Language settings
        "language_settings": "🌐 **Language Settings**\n\nSelect your preferred language:",
        "language_changed": "✅ Language changed to {language}",
        "current_language": "Current language: {language}",
        
        # Catalog/Menu strings
        "showing_products": "Showing {current} of {total} products",
        "no_products_in_category": "📭 No products in this {context}.",
        "page_indicator": "Page {page}/{total_pages}",
        "select_subcategory": "Select a subcategory to browse products:",
        
        # Admin categorization strings
        "select_subcategory_or_save": "Select a subcategory or save without one:",
        "save_without_subcategory": "✅ Save without subcategory",
        "confirm_categorization": "Confirm categorization?",
        "product_categorized_successfully": "✅ Product #{product_id} categorized successfully!",
        "category_label": "📂 Category: {category}",
        "subcategory_label": "📁 Subcategory: {subcategory}",
        
        # Broadcast strings
        "broadcast_enter_user_id": "📝 **Broadcast to Single User - Step 1 of 3**\n\nPlease enter the user ID:",
        "broadcast_enter_message": "📝 **Broadcast to Single User - Step 2 of 3**\n\nPlease enter the message you want to send:",
        "broadcast_all_enter_message": "📝 **Broadcast to All Users - Step 1 of 2**\n\nPlease enter the message you want to broadcast:",
        "broadcast_confirm_single": "✅ **Broadcast to Single User - Confirmation**\n\n🆔 User ID: {user_id}\n📝 Message: {message}\n\nDo you want to send this message?",
        "broadcast_confirm_all": "✅ **Broadcast to All Users - Confirmation**\n\n📝 Message: {message}\n📊 Recipients: {count} users\n\nDo you want to send this broadcast?",
        "broadcast_cancelled": "❌ Broadcast cancelled.",
        "broadcast_sent_single": "✅ Message sent to user {user_id}!",
        "broadcast_sent_all": "✅ Broadcast queued for {count} users!",
        "invalid_user_id": "❌ Invalid user ID. Please enter a valid number.",

        # Inline mode
        "inline_help_title": "💡 How to use inline mode",
        "inline_help_text": "Type @{bot_username} followed by a product name in any chat to search the catalog inline.",
        "inline_open_shop": "🛍️ Open Shop",
        "inline_no_results": "❌ No products found for \"{query}\".",
        "inline_product_label": "📦 {title}",
        "inline_new_arrivals_title": "✨ New Arrivals",
        "inline_new_arrivals_description": "Recently added products",
        "inline_popular_title": "🔥 Popular Products",
        "inline_popular_description": "Trending items",


        # Deep link start payloads
        "deeplink_product_not_found": "❌ Product not found. It may have been removed.",
        "deeplink_inline_help": "💡 *Inline Mode Help*\n\nType @{bot_username} followed by a product name in any chat to search inline.\n\nExample: `@{bot_username} cartridge`",
    }

# Initialize strings
STRINGS = get_strings()


def get_string(key: str, **kwargs) -> str:
    """
    Get a string by key with optional formatting.
    
    Args:
        key: The string key
        **kwargs: Format arguments for the string
    
    Returns:
        Formatted string or key if not found
    """
    string = STRINGS.get(key, key)
    if kwargs:
        try:
            return string.format(**kwargs)
        except KeyError:
            return string
    return string


# Finite interface text must not depend on a network translation service.
# Order of values: German, Dutch, Italian, Spanish, French.
_LOCAL_LANGS = ("de", "nl", "it", "es", "fr")
_LOCAL_UI = {
    "welcome_with_contact": (
        "👋 Willkommen, {name}!\n\nIch bin dein Medienkatalog-Bot. Durchsuche den Katalog mit /menu oder gib einen Suchbegriff ein.\n\n💬 Bestellung per DM: {contact}",
        "👋 Welkom, {name}!\n\nIk ben je mediacatalogusbot. Blader door de catalogus met /menu of voer een zoekterm in.\n\n💬 Bestellen via DM: {contact}",
        "👋 Benvenuto, {name}!\n\nSono il tuo bot del catalogo multimediale. Sfoglia con /menu o inserisci un termine di ricerca.\n\n💬 Ordini via DM: {contact}",
        "👋 ¡Bienvenido, {name}!\n\nSoy tu bot del catálogo multimedia. Explora con /menu o escribe un término de búsqueda.\n\n💬 Pedidos por DM: {contact}",
        "👋 Bienvenue, {name} !\n\nJe suis ton bot de catalogue multimédia. Parcours le catalogue avec /menu ou saisis un terme de recherche.\n\n💬 Commandes par DM : {contact}",
    ),
    "notifications_enabled": ("🔔 Benachrichtigungen aktiviert. Mit /unsubscribe kannst du sie deaktivieren.", "🔔 Meldingen ingeschakeld. Gebruik /unsubscribe om ze uit te schakelen.", "🔔 Notifiche attivate. Usa /unsubscribe per disattivarle.", "🔔 Notificaciones activadas. Usa /unsubscribe para desactivarlas.", "🔔 Notifications activées. Utilise /unsubscribe pour les désactiver."),
    "notifications_disabled": ("🔕 Benachrichtigungen deaktiviert. Mit /subscribe kannst du sie wieder aktivieren.", "🔕 Meldingen uitgeschakeld. Gebruik /subscribe om ze weer in te schakelen.", "🔕 Notifiche disattivate. Usa /subscribe per riattivarle.", "🔕 Notificaciones desactivadas. Usa /subscribe para reactivarlas.", "🔕 Notifications désactivées. Utilise /subscribe pour les réactiver."),
    "language_settings": ("🌐 Spracheinstellungen\n\nWähle deine Sprache:", "🌐 Taalinstellingen\n\nKies je taal:", "🌐 Impostazioni lingua\n\nScegli la tua lingua:", "🌐 Configuración de idioma\n\nElige tu idioma:", "🌐 Paramètres de langue\n\nChoisis ta langue :"),
    "change_language": ("🌐 Sprache ändern", "🌐 Taal wijzigen", "🌐 Cambia lingua", "🌐 Cambiar idioma", "🌐 Changer de langue"),
    "current_language": ("Aktuelle Sprache: {language}", "Huidige taal: {language}", "Lingua attuale: {language}", "Idioma actual: {language}", "Langue actuelle : {language}"),
    "language_changed": ("✅ Sprache geändert: {language}", "✅ Taal gewijzigd naar {language}", "✅ Lingua impostata su {language}", "✅ Idioma cambiado a {language}", "✅ Langue changée : {language}"),
    "open_shop": ("🛍️ Shop öffnen", "🛍️ Winkel openen", "🛍️ Apri negozio", "🛍️ Abrir tienda", "🛍️ Ouvrir la boutique"),
    "browse_in_bot": ("📋 Im Bot stöbern", "📋 Bladeren in de bot", "📋 Sfoglia nel bot", "📋 Explorar en el bot", "📋 Parcourir dans le bot"),
    "resubscribe_notifications": ("🔔 Benachrichtigungen abonnieren", "🔔 Meldingen opnieuw inschakelen", "🔔 Riattiva notifiche", "🔔 Reactivar notificaciones", "🔔 Réactiver les notifications"),
    "search_results": ("🔍 Suchergebnisse\n\n{count} Treffer für „{query}“:", "🔍 Zoekresultaten\n\n{count} resultaten voor ‘{query}’:", "🔍 Risultati di ricerca\n\n{count} risultati per «{query}»:", "🔍 Resultados de búsqueda\n\n{count} resultados para «{query}»:", "🔍 Résultats de recherche\n\n{count} résultats pour « {query} » :"),
    "search_showing": ("{count} auf dieser Seite", "{count} op deze pagina", "{count} in questa pagina", "{count} en esta página", "{count} sur cette page"),
    "search_min_chars": ("🔍 Gib mindestens 2 Zeichen ein.", "🔍 Voer minstens 2 tekens in.", "🔍 Inserisci almeno 2 caratteri.", "🔍 Introduce al menos 2 caracteres.", "🔍 Saisis au moins 2 caractères."),
    "catalog_empty": ("📭 Der Katalog ist leer.", "📭 De catalogus is leeg.", "📭 Il catalogo è vuoto.", "📭 El catálogo está vacío.", "📭 Le catalogue est vide."),
    "no_products_found": ("❌ Keine Treffer für „{query}“. Versuche andere Suchbegriffe.", "❌ Geen resultaten voor ‘{query}’. Probeer andere zoekwoorden.", "❌ Nessun risultato per «{query}». Prova altri termini.", "❌ Sin resultados para «{query}». Prueba otros términos.", "❌ Aucun résultat pour « {query} ». Essaie d’autres termes."),
    "translation_incomplete": ("Ein Teil des Textes kann in der Originalsprache bleiben.", "Een deel van de tekst kan in de oorspronkelijke taal blijven.", "Parte del testo potrebbe rimanere nella lingua originale.", "Parte del texto puede permanecer en el idioma original.", "Une partie du texte peut rester dans la langue d’origine."),
    "deeplink_product_not_found": ("❌ Eintrag nicht gefunden. Er wurde möglicherweise entfernt.", "❌ Item niet gevonden. Mogelijk is het verwijderd.", "❌ Articolo non trovato. Potrebbe essere stato rimosso.", "❌ Elemento no encontrado. Puede haber sido eliminado.", "❌ Élément introuvable. Il a peut-être été supprimé."),
    "user_commands_info": ("📋 Befehle:\n• /menu – Katalog\n• /language – Sprache ändern\n• /subscribe – Benachrichtigungen aktivieren\n• /unsubscribe – Benachrichtigungen deaktivieren", "📋 Opdrachten:\n• /menu – Catalogus\n• /language – Taal wijzigen\n• /subscribe – Meldingen inschakelen\n• /unsubscribe – Meldingen uitschakelen", "📋 Comandi:\n• /menu – Catalogo\n• /language – Cambia lingua\n• /subscribe – Attiva notifiche\n• /unsubscribe – Disattiva notifiche", "📋 Comandos:\n• /menu – Catálogo\n• /language – Cambiar idioma\n• /subscribe – Activar notificaciones\n• /unsubscribe – Desactivar notificaciones", "📋 Commandes :\n• /menu – Catalogue\n• /language – Changer de langue\n• /subscribe – Activer les notifications\n• /unsubscribe – Désactiver les notifications"),
}


def get_local_string(key, lang):
    values = _LOCAL_UI.get(key)
    if values is None or lang not in _LOCAL_LANGS:
        return None
    return values[_LOCAL_LANGS.index(lang)]
