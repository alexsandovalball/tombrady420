import __future__
import ast
import logging
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, patch

from translations.translator import TranslationService

ROOT = Path(__file__).resolve().parents[1]


def load(path, names, scope):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    tree.body = [n for n in tree.body if getattr(n, "name", "") in names]
    for node in tree.body:
        node.decorator_list = []
    exec(compile(tree, path, "exec", flags=__future__.annotations.compiler_flag), scope)


class StaffAndCaptionTests(unittest.IsolatedAsyncioTestCase):
    async def test_caption_warmup_and_provider_failure(self):
        db = SimpleNamespace(get_bot_setting=AsyncMock(return_value="0"), set_bot_setting=AsyncMock(),
                             next_missing_caption=AsyncMock(return_value=(1, "Sample", "es")),
                             get_cached_translation_coverage=AsyncMock(return_value={"Sample":{"es"}}),
                             get_cached_translation=AsyncMock(return_value=None), cache_translation=AsyncMock())
        service = TranslationService(db=db)
        self.addCleanup(service._executor.shutdown)
        scope = dict(_catalog_db=db, _SEO_TRANSLATION_WARMUP_BATCH_SIZE=1, EXCLUDED_FROM_ALL_PRODUCTS=[],
                     SUPPORTED_LANGUAGES=["en", "es"], translation_service=service, logger=logging.getLogger())
        load("webhook_server.py", {"_seo_translation_warmup_once"}, scope)
        with patch.dict("os.environ", {"TRANSLATION_PROVIDER":"google_cloud", "GOOGLE_CLOUD_TRANSLATION_API_KEY":"fixture"}), patch("translations.translator.httpx.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"data":{"translations":[{"translatedText":"Muestra"}]}}
            self.assertEqual(await scope["_seo_translation_warmup_once"](), 1)
            self.assertEqual(post.call_args.args, ("https://translation.googleapis.com/language/translate/v2",))
            self.assertEqual(post.call_args.kwargs["json"], dict(q="Sample", source="en", target="es", format="text"))
            db.cache_translation.assert_awaited_once_with("Sample", "en", "es", "Muestra")
            self.assertEqual(await service.translate("Sample", "es"), "Muestra")
            self.assertEqual(await service.translate("Sample", "en"), "Sample")
            post.return_value.status_code = 429
            self.assertEqual(await service.translate("Another", "es"), "Another")
            self.assertEqual(await service.translate("Third", "es"), "Third")
            self.assertEqual(post.call_count, 2)
            self.assertEqual(db.cache_translation.await_count, 1)

    async def test_authenticated_recipient_is_visible_only_in_user_menus(self):
        runtime = ModuleType("webhook_server")
        bot = SimpleNamespace(id=123)
        rows = [dict(index=i, username=name, configured_telegram_id=str(identity), telegram_bot_id=identity,
                     running=True, token_config_match=True, telegram_health=health, telegram_ok=True, webhook_ok=True)
                for i, (identity,name,health) in enumerate([(123,"Primary","telegram_unreachable"),(456,"Other","ok")])]
        vars(runtime).update(_runtime_bot_health_snapshots=AsyncMock(return_value=rows), _CONFIRMED_TELEGRAM_REMOVALS={},
                             _bot_applications=[SimpleNamespace(bot=bot),SimpleNamespace(bot=SimpleNamespace(id=456))])
        vars(runtime).update(Config=SimpleNamespace(BOT_TOKENS=["a", "b"]), build_token_hash=str,
                             _bot_slots={0: SimpleNamespace(token_hash="a"), 1: SimpleNamespace(token_hash="b")})
        load("webhook_server.py", {"_is_bot_online","get_user_menu_bot_entries","get_active_runtime_bot_entries"}, vars(runtime))
        db = SimpleNamespace(get_user_counts_by_bot=AsyncMock(return_value={}), get_users_count_by_bot=AsyncMock(return_value=0))
        scope = dict(db=db, logger=logging.getLogger(), InlineKeyboardMarkup=lambda rows: rows,
                     InlineKeyboardButton=lambda text,callback_data:text)
        load("handlers/admin.py", {"_get_active_bot_user_counts","users_command","botusers_command",
                                   "build_users_bot_selection_menu","build_botusers_selection_menu"}, scope)
        with patch.dict(sys.modules, {"webhook_server":runtime}):
            for name in ("users_command","botusers_command"):
                reply = AsyncMock()
                await scope[name](SimpleNamespace(message=SimpleNamespace(reply_text=reply)), SimpleNamespace(bot=bot))
                self.assertIn("@Primary", str(reply.await_args.kwargs["reply_markup"]))
                self.assertIn("webhook unverified", str(reply.await_args.kwargs["reply_markup"]))
        self.assertEqual([e["username"] for e in await runtime.get_active_runtime_bot_entries()], ["Other"])
        for health in ("invalid_credential","confirmed_removed","config_mismatch"):
            rows[0]["telegram_health"] = health
            self.assertEqual([e["username"] for e in await runtime.get_user_menu_bot_entries(bot)], ["Other"])
