"""Offline regression for bot identity, health counts, and the staff status command."""
import __future__
import ast
import asyncio
import logging
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]


def load(path, names, scope):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    tree.body = [n for n in tree.body if getattr(n, "name", "") in names or
                 (isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") in names)]
    for node in tree.body:
        if hasattr(node, "decorator_list"):
            node.decorator_list = []
    exec(compile(tree, path, "exec", flags=__future__.annotations.compiler_flag), scope)


class BotStatusTest(unittest.IsolatedAsyncioTestCase):
    async def test_adminstatus_after_slot_reuse_and_probe_failure(self):
        runtime = ModuleType("webhook_server")
        scope = vars(runtime)
        scope.update(asyncio=asyncio, Config=SimpleNamespace(WEBHOOK_URL="", BOT_TOKENS=[None]*5),
                     app=SimpleNamespace(state=SimpleNamespace(bot_apps=[])), _bot_applications=[])
        load("webhook_server.py", {"_CONFIRMED_TELEGRAM_REMOVALS", "_probe_runtime_bot_health",
             "_classify_bot_health_error", "_is_bot_online", "_is_bot_active", "_bot_health_summary"}, scope)
        probe = runtime._probe_runtime_bot_health
        old_id = next(iter(runtime._CONFIRMED_TELEGRAM_REMOVALS))
        removed = await probe(0, dict(configured=True, configured_telegram_id=old_id))
        invalid = await probe(0, dict(configured=True, configured_telegram_id="123", startup_health="invalid_credential"))
        inactive = await probe(0, dict(configured=False))
        bot = SimpleNamespace(get_me=AsyncMock(return_value=SimpleNamespace(id=123, username="Replacement")),
                              get_webhook_info=AsyncMock(return_value=SimpleNamespace(url="https://example.test")))
        scope["_bot_applications"] = [SimpleNamespace(bot=bot)]
        base = dict(configured_telegram_id="123", running=True, token_config_match=True)
        active = await probe(0, base)
        mismatch = await probe(0, dict(base, configured_telegram_id=old_id))
        self.assertEqual(mismatch["telegram_health"], "config_mismatch")
        bot.get_me.side_effect = type("InvalidToken", (Exception,), {})()
        self.assertEqual((await probe(0, base))["telegram_health"], "invalid_credential")
        bot.get_me.side_effect = TimeoutError()
        unknown = await probe(0, base)
        rows = [removed, invalid, inactive, active, unknown]
        for idx, row in enumerate(rows):
            row["index"] = idx
        self.assertEqual([r["telegram_health"] for r in rows],
                         ["confirmed_removed", "invalid_credential", "not_configured", "ok", "telegram_unreachable"])
        scope.update(_runtime_bot_health_snapshots=AsyncMock(return_value=rows), _cache_state_snapshot=dict,
                     _runtime_process_snapshot=dict, _media_runtime_snapshot=dict, _webhook_401_counter=0,
                     _indexnow_enabled=lambda: False, _indexnow_key=lambda **kw: None, metrics=Mock(snapshot=dict))
        admin = dict(db=SimpleNamespace(get_admin_dashboard_snapshot=AsyncMock(return_value={}),
                     get_search_intelligence_snapshot=AsyncMock(return_value={})), logger=logging.getLogger())
        load("handlers/admin.py", {"_fmt_count", "_fmt_ms", "_format_admin_status_message", "adminstatus_command"}, admin)
        reply = AsyncMock()
        with patch.dict(sys.modules, {"webhook_server": runtime}):
            await admin["adminstatus_command"](SimpleNamespace(message=SimpleNamespace(reply_text=reply)), None)
        message = reply.await_args.args[0]
        for expected in ("confirmed removed", "invalid credential", "telegram unreachable", "Inactive: 3 | Unknown: 1",
                         "Active Telegram sessions: 1/5"):
            self.assertIn(expected, message)
