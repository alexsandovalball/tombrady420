"""Primary-bot rejection and replacement use a disposable catalog and fake Telegram."""
import ast
import asyncio
import importlib.util
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]


class PrimaryCatalogTests(unittest.IsolatedAsyncioTestCase):
    async def test_primary_rejection_and_replacement_preserve_both_owners(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = SimpleNamespace(DB_PATH=str(Path(tmp) / "catalog.db"), WEBHOOK_URL="", ADMIN_IDS=[])
            cfg_module = ModuleType("configs.config")
            cfg_module.Config = cfg
            spec = importlib.util.spec_from_file_location("database", ROOT / "database.py")
            module = importlib.util.module_from_spec(spec)
            with patch.dict(sys.modules, {"configs.config": cfg_module, "database": module}), patch.dict(
                "os.environ", {"WEBHOOK_IDENTITY_SALT": "fixture", "WEBHOOK_SECRET_KEY": "fixture"}
            ):
                spec.loader.exec_module(module)
                from utils.webhook_identity import build_bot_slot, build_registry_webhook_secret
                db = module.Database()
                await db.init_db()
                identities = [(101, "FirstBot"), (202, "SecondBot")]
                async with db.get_connection() as conn:
                    await conn.executemany(
                        "INSERT INTO products(id,public_id,bot_username,message_id,chat_id,file_id,file_type) "
                        "VALUES(?,?,?,?,1,'fixture','photo')",
                        [(i, i+10, name, i) for i, name in identities],
                    )
                    await conn.commit()

                async def verify_products():
                    async with db.get_connection() as conn:
                        rows = await conn.execute_fetchall("SELECT id,public_id,bot_username FROM products ORDER BY id")
                    self.assertEqual(rows, [(101, 111, "FirstBot"), (202, 212, "SecondBot")])

                class Rejected(Exception):
                    pass

                builder = Mock()
                def application(identity):
                    bot = SimpleNamespace(id=identity[0], username=identity[1], delete_webhook=AsyncMock())
                    bot.get_me = AsyncMock(return_value=bot)
                    return SimpleNamespace(bot=bot, bot_data={}, initialize=AsyncMock(), start=AsyncMock(),
                                           stop=AsyncMock(), shutdown=AsyncMock())
                first, rejected, second = (application(i) for i in [identities[0], *identities])
                rejected.initialize.side_effect = Rejected("fixture rejected")
                builder.builder.return_value.token.return_value.request.return_value.build.side_effect = [first, rejected, second]
                scope = dict(Config=cfg, Database=module.Database, _is_plausible_telegram_bot_token=lambda t: bool(t),
                             _slot_id_for_bot_index=lambda i: i+1, _PRIMARY_BOT_CONNECTION_POOL_SIZE=1,
                             HTTPXRequest=Mock(), Application=builder, register_bot_handlers=Mock(),
                             _channel_monitor_bot_index=0, logger=logging.getLogger(__name__),
                             telegram=SimpleNamespace(error=SimpleNamespace(TelegramError=Rejected)),
                             redact_sensitive_text=str, _ensure_database_initialized=AsyncMock(),
                             build_bot_slot=build_bot_slot, build_registry_webhook_secret=build_registry_webhook_secret,
                             _secret_fingerprint=lambda s: "fixture", _bot_slots={}, _runtime_index_to_registry_id={},
                             _bot_applications_by_registry_id={}, clear_bot_temp_dir=lambda i: (0, 0),
                             _core_runtime_initialized=False, post_init=AsyncMock(), setup_bot_commands=AsyncMock(),
                             _record_bot_startup_issue=Mock(), _bot_reinit_lock=asyncio.Lock(),
                             _bot_applications=[], _webhook_secret_tokens=[], _webhook_secret_history={},
                             _clear_bot_startup_issues=Mock(), _invalidate_admin_status_cache=Mock(),
                             invalidate_bot_health_cache=Mock())
                tree = ast.parse((ROOT / "webhook_server.py").read_text(encoding="utf-8"))
                tree.body = [n for n in tree.body if getattr(n, "name", "") in {
                    "setup_application", "reset_bot_identity", "reinitialize_bots", "_stop_bot_application"}]
                import __future__
                exec(compile(tree, "webhook_server.py", "exec", flags=__future__.annotations.compiler_flag), scope)
                cfg.BOT_TOKENS = ["old-fixture"]
                reinit = scope["reinitialize_bots"]
                self.assertEqual((await reinit())["created"], [0])
                self.assertEqual((await reinit())["failed"], [0])
                await verify_products()
                cfg.BOT_TOKENS = ["new-fixture"]
                self.assertEqual((await reinit())["created"], [0])
                slot = await db.get_bot_slot_identity(1)
                self.assertEqual((slot["bot_username"], slot["identity_version"]), ("secondbot", 2))
                second.bot.delete_webhook.assert_awaited_once_with(drop_pending_updates=False)
                await verify_products()
