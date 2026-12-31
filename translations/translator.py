"""
Translation service using deep-translator library for multi-language support.
Provides automatic translation of bot messages based on user language preferences.
"""
import html
import os
import httpx
import logging
import asyncio
import concurrent.futures
import re
from typing import Optional, Tuple, Dict
from collections import OrderedDict
from deep_translator import GoogleTranslator
from translations.language_config import DEFAULT_LANGUAGE, is_valid_language
from translations.strings import get_string as get_base_string, get_local_string
from utils.categories import get_catalog_ui_text

logger = logging.getLogger(__name__)


def protect_placeholders(text: str) -> Tuple[str, Dict[str, str]]:
    """
    Replace formatting placeholders with protected markers that won't be translated.
    
    Args:
        text: Text containing placeholders like {name}, {contact}, etc.
    
    Returns:
        Tuple of (protected_text, placeholder_map) where placeholder_map can be used to restore
    """
    # Find all placeholders like {name}, {contact}, {category}, etc.
    placeholder_pattern = r'\{([^}]+)\}'
    placeholders = re.findall(placeholder_pattern, text)
    
    # Create a mapping of placeholders to protected markers
    placeholder_map = {}
    protected_text = text
    
    for i, placeholder in enumerate(placeholders):
        # Use markers unlikely to be translated: XPLACEHOLDERX0X, XPLACEHOLDERX1X, etc.
        marker = f"XPLACEHOLDERX{i}X"
        original = f"{{{placeholder}}}"
        placeholder_map[marker] = original
        protected_text = protected_text.replace(original, marker, 1)
    
    return protected_text, placeholder_map


def restore_placeholders(text: str, placeholder_map: Dict[str, str]) -> str:
    """
    Restore original placeholders from protected markers.
    
    Args:
        text: Text with protected markers
        placeholder_map: Mapping from markers to original placeholders
    
    Returns:
        Text with original placeholders restored
    """
    restored_text = text
    for marker, original in placeholder_map.items():
        restored_text = restored_text.replace(marker, original)
    return restored_text


def normalize_language_code(lang: str) -> str:
    """
    Normalize language codes for consistency.
    USA English variants (en-US) use 'en'.
    
    Args:
        lang: Language code to normalize
    
    Returns:
        Normalized language code
    """
    return "en" if lang == "en-US" else lang


class BoundedCache:
    """LRU cache bounded by both entry count and approximate UTF-8 bytes."""
    
    def __init__(self, max_size: int = 1000, max_bytes: int = 4 * 1024 * 1024):
        self.max_size = max_size
        self.max_bytes = max_bytes
        self._bytes = 0
        self._cache = OrderedDict()

    @staticmethod
    def _entry_size(key: str, value: str) -> int:
        return len(key.encode("utf-8")) + len(value.encode("utf-8"))
    
    def get(self, key: str) -> Optional[str]:
        """Get value from cache, moving it to end (most recent)."""
        if key not in self._cache:
            return None
        # Move to end (most recently used)
        self._cache.move_to_end(key)
        return self._cache[key]
    
    def set(self, key: str, value: str):
        """Set value in cache, removing oldest if at capacity."""
        if key in self._cache:
            self._bytes -= self._entry_size(key, self._cache[key])
            self._cache[key] = value
            self._cache.move_to_end(key)
        else:
            self._cache[key] = value
        self._bytes += self._entry_size(key, value)
        while len(self._cache) > self.max_size or self._bytes > self.max_bytes:
            old_key, old_value = self._cache.popitem(last=False)
            self._bytes -= self._entry_size(old_key, old_value)
    
    def clear(self):
        """Clear the cache."""
        self._cache.clear()
        self._bytes = 0


def _cloud_translate(text, source, target, key):
    if not key:
        raise RuntimeError("Cloud Translation API key missing")
    response = httpx.post(
        "https://translation.googleapis.com/language/translate/v2",
        headers={"X-Goog-Api-Key": key},
        json={"q": text, "source": source, "target": target, "format": "text"},
        timeout=10.0, follow_redirects=False,
    )
    if response.status_code != 200:
        raise RuntimeError(f"Cloud Translation unavailable (HTTP {response.status_code})")
    result = response.json()["data"]["translations"][0]["translatedText"]
    if not isinstance(result, str) or not result.strip():
        raise ValueError("Empty Cloud Translation response")
    return html.unescape(result)


class TranslationService:
    """Service for translating bot messages to different languages."""
    
    def __init__(self, cache_size: int = 1000, max_workers: int = 3, db=None):
        """
        Initialize translation service with bounded cache.
        
        Args:
            cache_size: Maximum size of in-memory cache
            max_workers: Maximum number of worker threads
            db: Optional Database instance for persistent caching
        """
        self._cache = BoundedCache(max_size=cache_size)
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
        self._db = db
        # The unofficial Google endpoint rejects bursts above roughly five
        # requests per second. Pace only provider starts; cache hits remain
        # immediate and uncached user requests wait instead of falling back to
        # untranslated source text.
        self._request_gate = asyncio.Lock()
        self._next_request_at = 0.0
        # Keep a comfortable margin below the unofficial provider burst limit.
        # A shared cooldown below handles throttling across different texts.
        self._min_request_interval = 0.50
        # Do not immediately hammer a provider after it rejects a request.
        # This is separate from the pacing gate: it only suppresses retries
        # for the exact failed text/language pair.
        self._failure_backoff: OrderedDict[str, float] = OrderedDict()
        self._provider_backoff_seconds = 3600.0
        self._provider_cooldown_until = 0.0
        self._provider_cooldown_log_at = 0.0
        self._provider_throttle_failures = 0
        self._provider_cooldown_base_seconds = 300.0
        self._provider_cooldown_max_seconds = 3600.0
    
    def set_database(self, db):
        """Set the database instance for persistent caching."""
        self._db = db

    def provider_cooldown_remaining(self) -> float:
        """Seconds until another provider call is allowed, or zero if ready."""
        try:
            return max(0.0, self._provider_cooldown_until - asyncio.get_running_loop().time())
        except RuntimeError:
            return 0.0

    def failure_backoff_remaining(self) -> float:
        """Seconds until the next deferred text/language pair can be retried."""
        try:
            now = asyncio.get_running_loop().time()
        except RuntimeError:
            return 0.0
        pending = [retry_at - now for retry_at in self._failure_backoff.values() if retry_at > now]
        return max(0.0, min(pending)) if pending else 0.0

    async def _wait_for_request_slot(self) -> bool:
        """Reserve a provider call while keeping starts below its burst limit."""
        loop = asyncio.get_running_loop()
        async with self._request_gate:
            if self._provider_cooldown_until > loop.time():
                return False
            delay = self._next_request_at - loop.time()
            if delay > 0:
                await asyncio.sleep(delay)
                if self._provider_cooldown_until > loop.time():
                    return False
            self._next_request_at = loop.time() + self._min_request_interval
            return True

    def _is_provider_throttling_error(self, error: Exception) -> bool:
        message = str(error).lower()
        return any(
            marker in message
            for marker in (
                "too many requests",
                "5 requests per second",
                "rate limit",
                "429",
                "throttl",
            )
        )

    async def get_cached_translation(
        self,
        text: str,
        target_lang: str,
        source_lang: str = "en",
    ) -> Optional[str]:
        """Read an existing translation without triggering provider traffic."""
        normalized_target = normalize_language_code(target_lang)
        normalized_source = normalize_language_code(source_lang)
        if normalized_target == normalized_source:
            return text

        cache_key = f"{normalized_source}:{normalized_target}:{text}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        if self._db:
            try:
                db_cached = await self._db.get_cached_translation(
                    text,
                    normalized_source,
                    normalized_target,
                )
                if db_cached:
                    self._cache.set(cache_key, db_cached)
                    return db_cached
            except Exception as exc:
                logger.error("Error checking database translation cache: %s", exc)
        return None
    
    async def translate(self, text: str, target_lang: str, source_lang: str = "en") -> str:
        value, _ = await self.translate_with_status(text, target_lang, source_lang)
        return value

    async def translate_with_status(self, text: str, target_lang: str, source_lang: str = "en") -> Tuple[str, bool]:
        """
        Translate text from source language to target language asynchronously.
        
        Args:
            text: Text to translate
            target_lang: Target language code
            source_lang: Source language code (default: 'en')
        
        Returns:
            Translated text, or original text if translation fails
        """
        # Normalize language codes
        normalized_target = normalize_language_code(target_lang)
        normalized_source = normalize_language_code(source_lang)
        
        # No translation needed if target is same as source
        if not text or normalized_target == normalized_source:
            return text, True
        
        # Validate language code
        if not is_valid_language(target_lang):
            logger.warning(f"Invalid language code: {target_lang}, using default")
            return text, False
        
        # Check in-memory cache first
        cache_key = f"{normalized_source}:{normalized_target}:{text}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached, True
        
        # Check database cache if available
        if self._db:
            try:
                db_cached = await self._db.get_cached_translation(text, normalized_source, normalized_target)
                if db_cached:
                    # Also update in-memory cache
                    self._cache.set(cache_key, db_cached)
                    return db_cached, True
            except Exception as e:
                logger.error(f"Error checking database translation cache: {e}")

        loop = asyncio.get_running_loop()
        now = loop.time()
        retry_at = self._failure_backoff.get(cache_key)
        if retry_at is not None:
            if retry_at > now:
                return text, False
            self._failure_backoff.pop(cache_key, None)

        try:
            # Protect placeholders before translation
            protected_text, placeholder_map = protect_placeholders(text)

            if not await self._wait_for_request_slot():
                return text, False
            
            # Run translation in thread pool to avoid blocking event loop
            loop = asyncio.get_running_loop()
            
            def _translate_sync():
                if os.getenv("TRANSLATION_PROVIDER", "").strip().lower() == "google_cloud":
                    return _cloud_translate(protected_text, normalized_source, normalized_target,
                                            os.getenv("GOOGLE_CLOUD_TRANSLATION_API_KEY"))
                translator = GoogleTranslator(source=normalized_source, target=normalized_target)
                return translator.translate(protected_text)
            
            translated = await loop.run_in_executor(self._executor, _translate_sync)

            self._provider_throttle_failures = 0
            
            # Restore placeholders after translation
            translated = restore_placeholders(translated, placeholder_map)
            
            if not isinstance(translated, str) or not translated.strip():
                raise ValueError("Empty provider response")

            # Cache the result in memory
            self._cache.set(cache_key, translated)
            
            # Cache the result in database if available
            if self._db:
                try:
                    await self._db.cache_translation(text, normalized_source, normalized_target, translated)
                except Exception as e:
                    logger.error(f"Error saving translation to database: {e}")
            
            self._failure_backoff.pop(cache_key, None)
            return translated, True
        except Exception as e:
            # Provider throttling is recoverable. Keep the original text for
            # this request and defer only this pair instead of retrying it on
            # every warmup cycle or user request.
            self._failure_backoff[cache_key] = loop.time() + self._provider_backoff_seconds
            while len(self._failure_backoff) > 2048:
                self._failure_backoff.popitem(last=False)
            if self._is_provider_throttling_error(e) or os.getenv("TRANSLATION_PROVIDER", "").strip().lower() == "google_cloud":
                self._provider_throttle_failures += 1
                cooldown_seconds = min(
                    self._provider_cooldown_max_seconds,
                    self._provider_cooldown_base_seconds
                    * (2 ** min(self._provider_throttle_failures - 1, 4)),
                )
                cooldown_until = loop.time() + cooldown_seconds
                self._provider_cooldown_until = max(
                    self._provider_cooldown_until,
                    cooldown_until,
                )
                if loop.time() >= self._provider_cooldown_log_at:
                    logger.warning(
                        "Translation provider cooldown active for %.0fs after provider failure (streak=%d)",
                        cooldown_seconds,
                        self._provider_throttle_failures,
                    )
                    self._provider_cooldown_log_at = cooldown_until
            logger.warning(
                "Translation deferred (%s -> %s); retry deferred for %.0fs: %s",
                normalized_source,
                normalized_target,
                self._provider_backoff_seconds,
                type(e).__name__,
            )
            return text, False  # Original text is a fallback, not a translation
    
    async def translate_caption_with_status(self, text: str, target_lang: str) -> Tuple[str, bool]:
        """Prefer saved caption variants and existing line translations before the provider."""
        if not text or normalize_language_code(target_lang) == "en":
            return text, True
        stripped = text.strip()
        for candidate in dict.fromkeys((text, stripped)):
            cached = await self.get_cached_translation(candidate, target_lang)
            if cached is not None:
                return cached, True
        # The public storefront previously cached individual trimmed lines.
        # Do not discard those translations just because the whole caption
        # was not cached under the identical whitespace.
        lines = text.splitlines()
        saved = {}
        for line in dict.fromkeys(line.strip() for line in lines if line.strip()):
            if len(saved) >= 64:
                break
            value = await self.get_cached_translation(line, target_lang)
            saved[line] = value
        complete = bool(saved) and all(saved.get(line.strip()) is not None for line in lines if line.strip())
        if complete:
            return "\n".join(saved[line.strip()] if line.strip() else line for line in lines), True
        value, verified = await self.translate_with_status(stripped or text, target_lang)
        if verified:
            return value, True
        # Preserve existing verified lines even when new translations cannot
        # be fetched. The partial result is never stored as complete.
        if any(value is not None for value in saved.values()):
            return "\n".join(saved.get(line.strip()) or line for line in lines), False
        return text, False

    async def get_string(self, key: str, lang: str = DEFAULT_LANGUAGE, **kwargs) -> str:
        """
        Get a translatable string by key and translate it to the target language.
        
        Args:
            key: String key from strings.py
            lang: Target language code
            **kwargs: Format arguments for the string
        
        Returns:
            Translated and formatted string
        """
        # If language is English or default, format and return without translation
        lang = normalize_language_code(lang)
        if lang == DEFAULT_LANGUAGE:
            return get_base_string(key, **kwargs)
        local = get_local_string(key, lang)
        if local is None:
            catalog_label = get_catalog_ui_text(key, lang)
            if catalog_label != key:
                local = catalog_label
        if local is not None:
            try:
                return local.format(**kwargs) if kwargs else local
            except (KeyError, ValueError):
                return local
        
        # Get base string template in English (without formatting)
        base_string = get_base_string(key)
        
        # Translate the template (with placeholders intact)
        translated = await self.translate(base_string, lang)
        
        # Format the translated string with actual values
        if kwargs:
            try:
                return translated.format(**kwargs)
            except (KeyError, ValueError):
                # If formatting fails, return as-is
                return translated
        return translated
    
    async def translate_batch(self, texts: list, target_lang: str, source_lang: str = "en") -> list:
        """
        Translate multiple texts, reusing cached results when available.

        Texts already in the in-memory cache are returned immediately; only the
        remaining unique uncached texts are sent to the translation API (one call
        per text, but without extra round-trips for cache hits).

        Args:
            texts: List of strings to translate
            target_lang: Target language code
            source_lang: Source language code (default: 'en')

        Returns:
            List of translated strings in the same order as ``texts``.
        """
        if not texts:
            return []

        normalized_target = normalize_language_code(target_lang)
        normalized_source = normalize_language_code(source_lang)

        if normalized_target == normalized_source:
            return list(texts)

        # Translate each text, leveraging the existing per-text cache and DB cache
        results = []
        for text in texts:
            if not text:
                results.append(text)
                continue
            translated = await self.translate(text, target_lang, source_lang)
            results.append(translated)
        return results

    def clear_cache(self):
        """Clear the translation cache."""
        self._cache.clear()


# Create singleton instance
translation_service = TranslationService()


async def get_translated_string_async(key: str, lang: str = DEFAULT_LANGUAGE, **kwargs) -> str:
    """
    Async function to get a translated string.
    
    Args:
        key: String key from strings.py
        lang: Target language code
        **kwargs: Format arguments for the string
    
    Returns:
        Translated and formatted string
    """
    return await translation_service.get_string(key, lang, **kwargs)


async def translate_text_async(text: str, target_lang: str) -> str:
    """
    Async convenience function to translate arbitrary text.
    
    Args:
        text: Text to translate
        target_lang: Target language code
    
    Returns:
        Translated text
    """
    return await translation_service.translate(text, target_lang)

