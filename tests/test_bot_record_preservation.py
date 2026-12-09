"""Exercise the real handlers and lifespan with no Telegram or network calls."""

import ast
import asyncio
import logging
import sys
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch


ROOT = Path(__file__).resolve().parents[1]


def load_functions(path, names, scope):
    # Avoid import-time Telegram, config, and database setup in these tests.
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    functions = [
        node for node in tree.body
        if isinstance(node, ast.AsyncFunctionDef) and node.name in names
    ]
    assert {node.name for node in functions} == set(names)
    exec(compile(ast.Module(body=functions, type_ignores=[]), path, "exec"), scope)


class BotRecordPreservationTests(unittest.IsolatedAsyncioTestCase):
    async def test_user_lists_do_not_retire_a_temporarily_missing_bot(self):
        active = {"index": 1, "username": "FirstBot"}
        recovered = {"index": 2, "username": "SecondBot"}
        runtime = ModuleType("webhook_server")
        runtime.get_active_runtime_bot_entries = AsyncMock(
            side_effect=[[active], [active], [active, recovered], [active, recovered]]
        )
        db = SimpleNamespace(
            forget_inactive_bot_memory=AsyncMock(return_value={}),
            get_user_counts_by_bot=AsyncMock(
                return_value={"firstbot": 2, "secondbot": 5, "_untracked_": 1}
            ),
            get_users_count_by_bot=AsyncMock(return_value=8),
        )
        scope = dict(
            db=db, logger=logging.getLogger(__name__),
            command_admin_required=lambda fn: fn,
            InlineKeyboardButton=lambda text, callback_data: text,
            InlineKeyboardMarkup=lambda rows: rows,
            Update=object, ContextTypes=SimpleNamespace(DEFAULT_TYPE=object),
            BadRequest=type("BadRequest", (Exception,), {}),
        )
        load_functions("handlers/admin.py", {
            "_get_active_bot_user_counts", "build_users_bot_selection_menu",
            "build_botusers_selection_menu", "users_command", "botusers_command",
        }, scope)
        with patch.dict(sys.modules, {"webhook_server": runtime}):
            for bots in ([active], [active, recovered]):
                for name in ("users_command", "botusers_command"):
                    reply = AsyncMock()
                    await scope[name](SimpleNamespace(message=SimpleNamespace(reply_text=reply)), None)
                    reply.assert_awaited_once()
                    self.assertIn("FirstBot (2 users)", str(reply.await_args.kwargs["reply_markup"]))
                    self.assertEqual("SecondBot (5 users)" in str(reply.await_args.kwargs["reply_markup"]),
                                     len(bots) == 2)
        db.forget_inactive_bot_memory.assert_not_called()

    async def test_partial_startup_does_not_retire_missing_bot(self):
        app = SimpleNamespace(state=SimpleNamespace())
        bot_app = SimpleNamespace(
            bot=SimpleNamespace(username="FirstBot"), stop=AsyncMock(), shutdown=AsyncMock()
        )
        db = SimpleNamespace(
            forget_inactive_bot_memory=AsyncMock(return_value={}),
            get_all_blocked_ips=AsyncMock(return_value=[]),
        )

        async def idle():
            return None

        scope = dict(
            asynccontextmanager=asynccontextmanager, FastAPI=object, asyncio=asyncio,
            logger=logging.getLogger(__name__), _catalog_db=db,
            Config=SimpleNamespace(validate=Mock(), BOT_TOKENS=["first", "second"]),
            ConfigError=type("ConfigError", (Exception,), {}),
            telegram=SimpleNamespace(error=SimpleNamespace(TelegramError=type("TelegramError", (Exception,), {}))),
            startup_cleanup=Mock(), clear_bot_runtime_state=Mock(),
            _is_plausible_telegram_bot_token=lambda token: True,
            setup_application=AsyncMock(side_effect=[(bot_app, None), RuntimeError("offline")]),
            redact_sensitive_text=str, _record_bot_startup_issue=Mock(),
            _next_channel_monitor_slot=lambda slot, idx: slot,
            _validate_bot_slot_registry=Mock(), get_bot_usernames=lambda: ["FirstBot"],
            WebhookIPRateLimiter=Mock(), RequestDeduplicator=Mock(),
            _VISITOR_EVENT_QUEUE_MAX=2, get_file_id_cache_size=AsyncMock(return_value=1),
            _log_background_task_exit=Mock(),
        )
        for name in (
            "_deferred_startup_diagnostics", "_visitor_event_writer_loop",
            "_visitor_analytics_prune_loop", "_media_cache_prune_loop", "_runtime_telemetry_loop",
            "_admin_cache_cleanup_loop", "_wal_checkpoint_loop", "_seo_auto_learn_loop",
            "_seo_trends_loop", "_seo_translation_warmup_loop", "_indexnow_loop",
            "_search_console_sitemap_loop",
        ):
            scope[name] = idle
        load_functions("webhook_server.py", {"lifespan"}, scope)
        async with scope["lifespan"](app):
            self.assertEqual(app.state.bot_apps, [bot_app, None])
            self.assertTrue(scope["_startup_ready"])
            db.forget_inactive_bot_memory.assert_not_called()
        bot_app.shutdown.assert_awaited_once()
