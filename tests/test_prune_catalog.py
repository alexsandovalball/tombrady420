"""Exercise the actual prune queries against an isolated SQLite catalog."""
import ast
import logging
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite


class PruneCatalogTests(unittest.IsolatedAsyncioTestCase):
    async def test_preview_confirmation_and_retry_preserve_products(self):
        source = Path(__file__).resolve().parents[1] / "database.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        methods = {"get_users_with_inactive_bots", "prune_inactive_bot_users"}
        nodes = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name in methods]
        self.assertEqual(len(nodes), len(methods))
        scope = {"aiosqlite": aiosqlite, "logger": logging.getLogger(__name__)}
        import __future__
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(source), "exec",
                     flags=__future__.annotations.compiler_flag), scope)
        async with aiosqlite.connect(":memory:") as conn:
            await conn.executescript("""
                CREATE TABLE bot_users(user_id INTEGER, bot_username TEXT, last_seen INTEGER);
                CREATE TABLE products(id INTEGER PRIMARY KEY, bot_username TEXT, caption TEXT);
                CREATE TABLE notification_queue(user_id INTEGER);
                CREATE TABLE custom_message_queue(user_id INTEGER);
                INSERT INTO bot_users VALUES (1,'Old',0),(2,'Working',0);
                INSERT INTO products VALUES (71,'Old','original'),(72,'Working','current');
                INSERT INTO notification_queue VALUES (1),(2);
                INSERT INTO custom_message_queue VALUES (1);
            """)
            @asynccontextmanager
            async def connection(_):
                yield conn
            cls = type("Fixture", (), {**{n: scope[n] for n in methods}, "get_connection": connection,
                                       "normalize_bot_username": staticmethod(str.lower)})
            db = cls()
            statements = []
            await conn.set_trace_callback(statements.append)
            expected = dict(users=1, notifications=1, custom_messages=1, products=0)
            self.assertEqual(await db.prune_inactive_bot_users(["Working"], dry_run=True), expected)
            # Confirm through the same Telegram callback as the staff button.
            from types import ModuleType, SimpleNamespace
            from unittest.mock import AsyncMock, patch
            import sys
            handler = source.parent / "handlers" / "callback_router.py"
            callback_tree = ast.parse(handler.read_text(encoding="utf-8"))
            callback = next(n for n in callback_tree.body if getattr(n, "name", "") == "_handle_confirm_prunebots")
            callback.decorator_list = []
            edit = AsyncMock()
            context = dict(db=db, safe_edit_message_text=edit, logger=logging.getLogger(__name__))
            exec(compile(ast.Module(body=[callback], type_ignores=[]), str(handler), "exec"), context)
            runtime = ModuleType("webhook_server")
            runtime.get_active_runtime_bot_entries = AsyncMock(return_value=[dict(username="Working")])
            query = SimpleNamespace(message=SimpleNamespace(chat_id=10, message_id=11), answer=AsyncMock())
            with patch.dict(sys.modules, {"webhook_server": runtime}):
                await context[callback.name](None, SimpleNamespace(bot=None), query, 1, [])
            for line in ("Catalog products deleted: 0", "Users: 1", "Pending Notifications: 1", "Custom Messages: 1"):
                self.assertIn(line, edit.await_args.kwargs["text"])
            self.assertEqual(await db.prune_inactive_bot_users(["Working"], dry_run=False),
                             dict.fromkeys(expected, 0))
            self.assertFalse(any("products" in sql.lower() for sql in statements))
            rows = await conn.execute_fetchall("SELECT * FROM products ORDER BY id")
            self.assertEqual(list(map(tuple, rows)), [(71, "Old", "original"), (72, "Working", "current")])
