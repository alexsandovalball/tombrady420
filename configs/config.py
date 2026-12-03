"""
Configuration management using python-decouple for secure environment variable handling.
"""
import logging
import os
import urllib.parse
from pathlib import Path
from typing import List, Optional
from decouple import config, Csv, UndefinedValueError
from utils.deeplinks import normalize_webapp_url

logger = logging.getLogger(__name__)


class ConfigError(Exception):
    """Custom exception for configuration errors."""
    pass


class ConfigClass:
    """Centralized configuration class for the bot."""
    
    def __init__(self):
        """Initialize and load configuration from environment variables."""
        self._loaded = False
        self.BOT_TOKEN: Optional[str] = None
        # Runtime list derived only from BOT_TOKEN and contiguous BOT_TOKEN_N vars.
        self.BOT_TOKENS: List[str] = []
        self.BOT_TOKEN_CONFIG_ERRORS: List[str] = []
        self.ADMIN_IDS: List[int] = []
        self.CHANNEL_ID: Optional[int] = None
        self.CHANNEL_USERNAME: Optional[str] = None
        self.DB_PATH: str = 'catalog.db'
        self.USE_WEBHOOK: bool = False
        self.WEBHOOK_URL: Optional[str] = None
        self.WEB_APP_URL: Optional[str] = None
        self.TELEGRAM_WEBAPP_SHORT_NAME: Optional[str] = None
        self.STOREFRONT_DOMAIN: Optional[str] = None
        self.ORDER_CONTACT: Optional[str] = None  # Configurable order contact
        self.ADMIN_DASHBOARD_ENABLED: bool = False
        self.ADMIN_DASHBOARD_TOKEN: Optional[str] = None
        self.SEO_AUTO_LEARN_ENABLED: bool = True
        self.SEO_AUTO_LEARN_INTERVAL_SECONDS: int = 3600
        self.SEO_AUTO_LEARN_LOOKBACK_HOURS: int = 720
        self.SEO_AUTO_LEARN_MIN_COUNT: int = 1
        self.SEO_AUTO_LEARN_SCORE: int = 70
        self.SEO_AUTO_LEARN_MAX_PER_RUN: int = 60
        self.SEO_AUTO_LEARN_MAX_MATCHED_COUNT: int = 8
        self.SEO_AUTO_LEARN_SUPPRESSION_HOURS: int = 72
        self.SEO_EXTERNAL_SIGNAL_SCORE: int = 68
        self.SEO_SIDE_NOTE_LIMIT: int = 6
        self.SEO_TRENDS_ENABLED: bool = True
        self.SEO_TRENDS_INTERVAL_SECONDS: int = 43200
        self.SEO_TRENDS_LIMIT_PER_GEO: int = 15
        self.SEO_TRENDS_MAX_TERMS_PER_RUN: int = 80
        self.SEARCH_CONSOLE_ENABLED: bool = False
        self.SEARCH_CONSOLE_SITE_URL: Optional[str] = None
        self.SEARCH_CONSOLE_SERVICE_ACCOUNT_JSON: Optional[str] = None
        self.SEARCH_CONSOLE_SERVICE_ACCOUNT_FILE: Optional[str] = None
        self.SEARCH_CONSOLE_OAUTH_CLIENT_JSON: Optional[str] = None
        self.SEARCH_CONSOLE_OAUTH_CLIENT_FILE: Optional[str] = None
        self.SEARCH_CONSOLE_OAUTH_TOKEN_JSON: Optional[str] = None
        self.SEARCH_CONSOLE_OAUTH_TOKEN_FILE: Optional[str] = None
        self.SEARCH_CONSOLE_LOOKBACK_DAYS: int = 90
        self.SEARCH_CONSOLE_ROW_LIMIT: int = 5000
        self.SEARCH_CONSOLE_SITEMAP_SUBMIT_ENABLED: bool = False
        self.SEARCH_CONSOLE_SITEMAP_URL: Optional[str] = None
        self.SEARCH_CONSOLE_SITEMAP_INTERVAL_SECONDS: int = 21600
        self.SEARCH_CONSOLE_SITEMAP_SUBMIT_ON_STARTUP: bool = True
        self.EXTERNAL_SEO_SIGNALS_FILE: Optional[str] = None
        self.INDEXNOW_ENABLED: bool = True
        self.INDEXNOW_ENDPOINT: str = "https://api.indexnow.org/indexnow"
        self.INDEXNOW_KEY_FILE: Optional[str] = None
        self.INDEXNOW_INTERVAL_SECONDS: int = 900
        self.INDEXNOW_BATCH_SIZE: int = 100
        self.INDEXNOW_BOOTSTRAP_ON_STARTUP: bool = True
        self.INDEXNOW_BOOTSTRAP_LIMIT: int = 500
        self.INDEXNOW_CHANGE_LOOKBACK_HOURS: int = 48
        self._load_config()

    @staticmethod
    def _clean_url(value: Optional[str], *, strip_trailing_slash: bool = True) -> Optional[str]:
        """Trim deployment URLs so reused Render configs do not create // paths."""
        if not value:
            return None
        cleaned = str(value).strip()
        if not cleaned:
            return None
        return cleaned.rstrip('/') if strip_trailing_slash else cleaned
    
    def _load_config(self):
        """Load configuration from environment variables."""
        if self._loaded:
            return
        
        # Load BOT_TOKEN (primary bot)
        try:
            self.BOT_TOKEN = config('BOT_TOKEN')
            self.BOT_TOKEN = self.BOT_TOKEN.strip() if self.BOT_TOKEN else None
        except UndefinedValueError:
            self.BOT_TOKEN = None

        # Slot order is explicit: BOT_TOKEN is slot 0, BOT_TOKEN_1 slot 1, etc.
        # Never compact gaps or silently deduplicate tokens; either can route a
        # webhook to the wrong bot identity.
        token_slots = [self.BOT_TOKEN]
        first_gap = None
        for i in range(1, 11):
            try:
                token = config(f'BOT_TOKEN_{i}')
                token = token.strip() if token else None
            except UndefinedValueError:
                token = None
            if not token and first_gap is None:
                first_gap = i
            elif token and first_gap is not None:
                self.BOT_TOKEN_CONFIG_ERRORS.append(
                    f"BOT_TOKEN_{i} is set after missing BOT_TOKEN_{first_gap}; "
                    "numbered bot token variables must be contiguous."
                )
            if token:
                token_slots.append(token)
        try:
            extra_token = config('BOT_TOKEN_11')
        except UndefinedValueError:
            extra_token = None
        if extra_token:
            self.BOT_TOKEN_CONFIG_ERRORS.append(
                "Only BOT_TOKEN plus BOT_TOKEN_1 through BOT_TOKEN_10 are supported."
            )

        # Preserve positional slots only through the first gap. Validation below
        # prevents startup when a later slot exists beyond that gap.
        if first_gap is not None:
            token_slots = token_slots[:first_gap]
        self.BOT_TOKENS = [token for token in token_slots if token]
        if len(set(self.BOT_TOKENS)) != len(self.BOT_TOKENS):
            self.BOT_TOKEN_CONFIG_ERRORS.append("Each bot slot must have a unique Telegram token.")

        # BOT_TOKENS (comma-separated) and BOT_TOKEN_ (unnumbered) are no longer
        # accepted as environment variables. Detect them to prevent a confusing
        # deployment where old and new slot formats disagree.
        for obsolete in ('BOT_TOKENS', 'BOT_TOKEN_'):
            try:
                obsolete_value = config(obsolete)
            except UndefinedValueError:
                obsolete_value = None
            if obsolete_value:
                self.BOT_TOKEN_CONFIG_ERRORS.append(
                    f"{obsolete} is no longer supported; use BOT_TOKEN, BOT_TOKEN_1, "
                    "BOT_TOKEN_2, ... without gaps."
                )
        if not self.BOT_TOKEN and any(self.BOT_TOKENS):
            self.BOT_TOKEN_CONFIG_ERRORS.append(
                "BOT_TOKEN_1 and later cannot be used without BOT_TOKEN as slot 0."
            )

        self._load_remaining_config()

    def _load_remaining_config(self):
        """Load non-token configuration after the runtime token source is resolved."""
        # Load ADMIN_IDS
        try:
            self.ADMIN_IDS = config('ADMIN_IDS', cast=Csv(int))
        except (UndefinedValueError, ValueError):
            self.ADMIN_IDS = []
        
        # Load CHANNEL_ID
        try:
            self.CHANNEL_ID = config('CHANNEL_ID', default=None, cast=lambda x: int(x) if x else None)
        except (ValueError, TypeError):
            self.CHANNEL_ID = None
        
        # Load optional configurations
        self.CHANNEL_USERNAME = config('CHANNEL_USERNAME', default=None)
        default_db_path = '/data/catalog.db' if Path('/data').exists() else 'catalog.db'
        self.DB_PATH = config('DB_PATH', default=default_db_path)
        self.USE_WEBHOOK = config('USE_WEBHOOK', default=False, cast=bool)
        self.WEBHOOK_URL = self._clean_url(
            config('WEBHOOK_URL', default=None) or os.getenv('RENDER_EXTERNAL_URL')
        )
        self.ORDER_CONTACT = config('ORDER_CONTACT', default=None)
        self.TELEGRAM_WEBAPP_SHORT_NAME = (
            config('TELEGRAM_WEBAPP_SHORT_NAME', default=None)
            or config('WEBAPP_SHORT_NAME', default=None)
            or config('MINI_APP_SHORT_NAME', default=None)
        )
        self.ADMIN_DASHBOARD_ENABLED = config('ADMIN_DASHBOARD_ENABLED', default=False, cast=bool)
        self.ADMIN_DASHBOARD_TOKEN = config('ADMIN_DASHBOARD_TOKEN', default=None)
        self.SEO_AUTO_LEARN_ENABLED = config('SEO_AUTO_LEARN_ENABLED', default=True, cast=bool)
        self.SEO_AUTO_LEARN_INTERVAL_SECONDS = max(
            300,
            config('SEO_AUTO_LEARN_INTERVAL_SECONDS', default=3600, cast=int),
        )
        self.SEO_AUTO_LEARN_LOOKBACK_HOURS = max(
            1,
            config('SEO_AUTO_LEARN_LOOKBACK_HOURS', default=720, cast=int),
        )
        self.SEO_AUTO_LEARN_MIN_COUNT = max(
            1,
            config('SEO_AUTO_LEARN_MIN_COUNT', default=1, cast=int),
        )
        self.SEO_AUTO_LEARN_SCORE = max(
            70,
            min(100, config('SEO_AUTO_LEARN_SCORE', default=70, cast=int)),
        )
        self.SEO_AUTO_LEARN_MAX_PER_RUN = max(
            1,
            min(100, config('SEO_AUTO_LEARN_MAX_PER_RUN', default=60, cast=int)),
        )
        self.SEO_AUTO_LEARN_MAX_MATCHED_COUNT = max(
            0,
            min(25, config('SEO_AUTO_LEARN_MAX_MATCHED_COUNT', default=8, cast=int)),
        )
        self.SEO_AUTO_LEARN_SUPPRESSION_HOURS = max(
            1,
            min(24 * 30, config('SEO_AUTO_LEARN_SUPPRESSION_HOURS', default=72, cast=int)),
        )
        self.SEO_EXTERNAL_SIGNAL_SCORE = max(
            65,
            min(100, config('SEO_EXTERNAL_SIGNAL_SCORE', default=68, cast=int)),
        )
        self.SEO_SIDE_NOTE_LIMIT = max(
            3,
            min(12, config('SEO_SIDE_NOTE_LIMIT', default=6, cast=int)),
        )
        self.SEO_TRENDS_ENABLED = config('SEO_TRENDS_ENABLED', default=True, cast=bool)
        self.SEO_TRENDS_INTERVAL_SECONDS = max(
            21600,
            config('SEO_TRENDS_INTERVAL_SECONDS', default=43200, cast=int),
        )
        self.SEO_TRENDS_LIMIT_PER_GEO = max(
            3,
            min(25, config('SEO_TRENDS_LIMIT_PER_GEO', default=15, cast=int)),
        )
        self.SEO_TRENDS_MAX_TERMS_PER_RUN = max(
            10,
            min(200, config('SEO_TRENDS_MAX_TERMS_PER_RUN', default=80, cast=int)),
        )
        self.SEARCH_CONSOLE_SERVICE_ACCOUNT_JSON = config('SEARCH_CONSOLE_SERVICE_ACCOUNT_JSON', default=None)
        default_search_console_file = '/data/search-console-service-account.json'
        configured_search_console_file = config('SEARCH_CONSOLE_SERVICE_ACCOUNT_FILE', default=None)
        self.SEARCH_CONSOLE_SERVICE_ACCOUNT_FILE = (
            configured_search_console_file
            or (default_search_console_file if Path(default_search_console_file).exists() else None)
        )
        self.SEARCH_CONSOLE_OAUTH_CLIENT_JSON = config('SEARCH_CONSOLE_OAUTH_CLIENT_JSON', default=None)
        default_oauth_client_file = '/data/search-console-oauth-client.json'
        configured_oauth_client_file = config('SEARCH_CONSOLE_OAUTH_CLIENT_FILE', default=None)
        self.SEARCH_CONSOLE_OAUTH_CLIENT_FILE = (
            configured_oauth_client_file
            or (default_oauth_client_file if Path(default_oauth_client_file).exists() else None)
        )
        self.SEARCH_CONSOLE_OAUTH_TOKEN_JSON = config('SEARCH_CONSOLE_OAUTH_TOKEN_JSON', default=None)
        default_oauth_token_file = '/data/search-console-oauth-token.json'
        configured_oauth_token_file = config('SEARCH_CONSOLE_OAUTH_TOKEN_FILE', default=None)
        self.SEARCH_CONSOLE_OAUTH_TOKEN_FILE = (
            configured_oauth_token_file
            or (default_oauth_token_file if Path(default_oauth_token_file).exists() else None)
        )
        search_console_has_credentials = bool(
            self.SEARCH_CONSOLE_SERVICE_ACCOUNT_JSON
            or self.SEARCH_CONSOLE_SERVICE_ACCOUNT_FILE
            or (
                (self.SEARCH_CONSOLE_OAUTH_CLIENT_JSON or self.SEARCH_CONSOLE_OAUTH_CLIENT_FILE)
                and (self.SEARCH_CONSOLE_OAUTH_TOKEN_JSON or self.SEARCH_CONSOLE_OAUTH_TOKEN_FILE)
            )
        )
        self.SEARCH_CONSOLE_ENABLED = config(
            'SEARCH_CONSOLE_ENABLED',
            default=search_console_has_credentials,
            cast=bool,
        )
        self.SEARCH_CONSOLE_SITE_URL = config('SEARCH_CONSOLE_SITE_URL', default=None)
        self.SEARCH_CONSOLE_LOOKBACK_DAYS = max(
            1,
            min(90, config('SEARCH_CONSOLE_LOOKBACK_DAYS', default=90, cast=int)),
        )
        self.SEARCH_CONSOLE_ROW_LIMIT = max(
            10,
            min(25000, config('SEARCH_CONSOLE_ROW_LIMIT', default=5000, cast=int)),
        )
        self.EXTERNAL_SEO_SIGNALS_FILE = config('EXTERNAL_SEO_SIGNALS_FILE', default=None)
        
        # Load WEB_APP_URL - if not set, derive from WEBHOOK_URL (existing behaviour)
        self.WEB_APP_URL = normalize_webapp_url(
            self._clean_url(config('WEB_APP_URL', default=None), strip_trailing_slash=False)
        )
        if not self.WEB_APP_URL and self.WEBHOOK_URL:
            self.WEB_APP_URL = normalize_webapp_url(self.WEBHOOK_URL + '/webapp/index.html')

        # Load STOREFRONT_DOMAIN - canonical public origin for product deep links.
        # Falls back to CUSTOM_DOMAIN (legacy alias), then derives the origin
        # (scheme://host) from WEB_APP_URL or WEBHOOK_URL so that deployments
        # where only WEBHOOK_URL is set still get a correct storefront origin.
        self.STOREFRONT_DOMAIN = self._clean_url(
            config('STOREFRONT_DOMAIN', default=None)
            or config('CUSTOM_DOMAIN', default=None)
        )
        if not self.STOREFRONT_DOMAIN:
            derived: Optional[str] = None
            try:
                if self.WEB_APP_URL:
                    p = urllib.parse.urlparse(self.WEB_APP_URL)
                    if p.scheme and p.netloc:
                        derived = f"{p.scheme}://{p.netloc}"
                if not derived and self.WEBHOOK_URL:
                    p = urllib.parse.urlparse(self.WEBHOOK_URL)
                    if p.scheme and p.netloc:
                        derived = f"{p.scheme}://{p.netloc}"
            except Exception:  # urlparse is safe, but guard against unexpected input
                derived = None
            self.STOREFRONT_DOMAIN = derived

        if not self.SEARCH_CONSOLE_SITE_URL and self.STOREFRONT_DOMAIN:
            try:
                p = urllib.parse.urlparse(self.STOREFRONT_DOMAIN)
                host = (p.netloc or p.path).split("@")[-1].split(":")[0].strip().lower()
                if host.startswith("www."):
                    host = host[4:]
                self.SEARCH_CONSOLE_SITE_URL = f"sc-domain:{host}" if host else self.STOREFRONT_DOMAIN.rstrip('/') + '/'
            except Exception:
                self.SEARCH_CONSOLE_SITE_URL = self.STOREFRONT_DOMAIN.rstrip('/') + '/'

        # Ensure WEB_APP_URL exists (so Telegram MenuButton still works) even
        # when it was not derivable from WEBHOOK_URL above.
        if not self.WEB_APP_URL and self.STOREFRONT_DOMAIN:
            self.WEB_APP_URL = normalize_webapp_url(self.STOREFRONT_DOMAIN.rstrip('/') + '/webapp/index.html')

        configured_sitemap_url = config('SEARCH_CONSOLE_SITEMAP_URL', default=None)
        self.SEARCH_CONSOLE_SITEMAP_URL = (
            self._clean_url(configured_sitemap_url, strip_trailing_slash=False)
            if configured_sitemap_url
            else None
        )
        if not self.SEARCH_CONSOLE_SITEMAP_URL and self.STOREFRONT_DOMAIN:
            self.SEARCH_CONSOLE_SITEMAP_URL = self.STOREFRONT_DOMAIN.rstrip('/') + '/sitemap.xml'
        self.SEARCH_CONSOLE_SITEMAP_SUBMIT_ENABLED = config(
            'SEARCH_CONSOLE_SITEMAP_SUBMIT_ENABLED',
            default=bool(self.SEARCH_CONSOLE_ENABLED and self.SEARCH_CONSOLE_SITEMAP_URL),
            cast=bool,
        )
        self.SEARCH_CONSOLE_SITEMAP_INTERVAL_SECONDS = max(
            900,
            min(24 * 3600, config('SEARCH_CONSOLE_SITEMAP_INTERVAL_SECONDS', default=21600, cast=int)),
        )
        self.SEARCH_CONSOLE_SITEMAP_SUBMIT_ON_STARTUP = config(
            'SEARCH_CONSOLE_SITEMAP_SUBMIT_ON_STARTUP',
            default=True,
            cast=bool,
        )

        default_indexnow_key_file = (
            '/data/indexnow.key'
            if Path('/data').exists()
            else str((Path(self.DB_PATH).expanduser().resolve().parent / 'indexnow.key'))
        )
        self.INDEXNOW_ENABLED = config(
            'INDEXNOW_ENABLED',
            default=bool(self.STOREFRONT_DOMAIN),
            cast=bool,
        )
        self.INDEXNOW_ENDPOINT = config(
            'INDEXNOW_ENDPOINT',
            default='https://api.indexnow.org/indexnow',
        )
        self.INDEXNOW_KEY_FILE = config('INDEXNOW_KEY_FILE', default=default_indexnow_key_file)
        self.INDEXNOW_INTERVAL_SECONDS = max(
            300,
            min(24 * 3600, config('INDEXNOW_INTERVAL_SECONDS', default=900, cast=int)),
        )
        self.INDEXNOW_BATCH_SIZE = max(
            1,
            min(1000, config('INDEXNOW_BATCH_SIZE', default=100, cast=int)),
        )
        self.INDEXNOW_BOOTSTRAP_ON_STARTUP = config(
            'INDEXNOW_BOOTSTRAP_ON_STARTUP',
            default=True,
            cast=bool,
        )
        self.INDEXNOW_BOOTSTRAP_LIMIT = max(
            0,
            min(1000, config('INDEXNOW_BOOTSTRAP_LIMIT', default=500, cast=int)),
        )
        self.INDEXNOW_CHANGE_LOOKBACK_HOURS = max(
            1,
            min(168, config('INDEXNOW_CHANGE_LOOKBACK_HOURS', default=48, cast=int)),
        )

        self._loaded = True
    
    def validate(self) -> None:
        """
        Validate that all required environment variables are set correctly.
        Raises ConfigError with clear messages if validation fails.
        """
        errors = []
        
        # Validate BOT_TOKEN(s)
        errors.extend(self.BOT_TOKEN_CONFIG_ERRORS)
        if not self.BOT_TOKEN and not self.BOT_TOKENS:
            errors.append("BOT_TOKEN is required. Get it from @BotFather on Telegram.")
        
        # Validate ADMIN_IDS
        if not self.ADMIN_IDS:
            errors.append("ADMIN_IDS is required. Add at least one admin user ID. Get your ID from @userinfobot.")
        
        # Channel monitoring is optional: without it the bot still starts, but
        # product ingestion from a source channel is disabled.
        if not self.CHANNEL_ID and not self.CHANNEL_USERNAME:
            logger.warning(
                "No CHANNEL_ID or CHANNEL_USERNAME set. The bot will start, "
                "but automatic product ingestion from a channel is disabled."
            )
        
        # Validate webhook configuration
        if self.USE_WEBHOOK and not self.WEBHOOK_URL:
            errors.append(
                "WEBHOOK_URL is required when USE_WEBHOOK is true. "
                "On Render, set it to your service origin, e.g. https://your-app.onrender.com"
            )
        if self.WEBHOOK_URL:
            parsed_webhook = urllib.parse.urlparse(self.WEBHOOK_URL)
            if parsed_webhook.path not in {"", "/"}:
                logger.warning(
                    "WEBHOOK_URL should be the site origin only, not a webhook path: %s",
                    self.WEBHOOK_URL,
                )

        try:
            db_path = Path(self.DB_PATH).expanduser().resolve()
            if (
                db_path.name == "catalog.db"
                and str(db_path) != "/data/catalog.db"
                and db_path.exists()
                and db_path.stat().st_size == 0
            ):
                logger.warning(
                    "DB_PATH currently points at a zero-byte local database placeholder (%s). "
                    "If this is not intentional, set DB_PATH explicitly or use /data/catalog.db on Render.",
                    db_path,
                )
        except OSError:
            pass
        
        # If there are any errors, raise a comprehensive error message
        if errors:
            error_message = "\n❌ Configuration Validation Failed:\n\n" + "\n".join(f"  • {error}" for error in errors)
            error_message += "\n\n💡 Please check your .env file and ensure all required variables are set correctly."
            error_message += "\n📖 See .env.example for reference."
            raise ConfigError(error_message)
        
        logger.info("✅ Configuration validation successful")
        if self.BOT_TOKEN:
            logger.info(f"  - Primary bot token: {'*' * 10}{self.BOT_TOKEN[-5:]}")
        logger.info(f"  - Total bot instances: {len(self.BOT_TOKENS)}")
        for idx, token in enumerate(self.BOT_TOKENS):
            token_id = token.split(':')[0] if ':' in token else 'INVALID_FORMAT'
            webhook_path = '/webhook' if idx == 0 else f'/webhook/{idx}'
            logger.info(f"    - Bot {idx} (token_id={token_id}, path={webhook_path})")
        logger.info(f"  - Admin IDs: {len(self.ADMIN_IDS)} admin(s) configured")
        logger.info(f"  - Channel: {self.CHANNEL_ID or self.CHANNEL_USERNAME}")
        logger.info(f"  - Database: {self.DB_PATH}")
        logger.info(f"  - Webhook mode: {self.USE_WEBHOOK}")
        logger.info(f"  - Webhook URL: {self.WEBHOOK_URL or 'not configured'}")
        logger.info(f"  - WebApp URL: {self.WEB_APP_URL or 'not configured'}")
        logger.info(f"  - Storefront domain: {self.STOREFRONT_DOMAIN or 'not configured'}")


# Create a singleton instance
Config = ConfigClass()
