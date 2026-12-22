"""Offline regression tests for catalog preservation and output integrity."""
import __future__
import ast
import asyncio
import json
import logging
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

ROOT = Path(__file__).resolve().parents[1]


def load_function(path, name, scope):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name]
    assert len(nodes) == 1, name
    nodes[0].decorator_list = []
    exec(compile(ast.Module(body=nodes, type_ignores=[]), path, "exec",
                 flags=__future__.annotations.compiler_flag), scope)
    return scope[name]


class IntegrityTests(unittest.IsolatedAsyncioTestCase):
    def test_jsonld_round_trips_but_cannot_close_script(self):
        sanitize = load_function("webhook_server.py", "_safe_jsonld_for_html", {"json": json})
        value = {"name": "Fixture < & > text", "description": "</script>\u2028 café"}
        escaped = sanitize(json.dumps(value))
        self.assertEqual(json.loads(escaped), value)
        self.assertNotIn("<", escaped)
        self.assertNotIn(">", escaped)
        self.assertNotIn("&", escaped)
        self.assertEqual(sanitize("bad json"), "{}")
        self.assertEqual(sanitize("null"), "{}")

    async def test_current_exact_and_legacy_caption_keys_survive_cleanup(self):
        cleanup = load_function("database.py", "cleanup_old_translations", {"logger": logging.getLogger(__name__)})
        with tempfile.TemporaryDirectory() as tmp:
            dbpath = str(Path(tmp) / "fixture.sqlite")
            @asynccontextmanager
            async def connection(_):
                async with aiosqlite.connect(dbpath) as conn:
                    yield conn
            db = type("Fixture", (), {"get_connection": connection, "cleanup_old_translations": cleanup})()
            raw = "\u00a0\tFixture title\n  Body A  \nBody B\t\u2029"
            async with aiosqlite.connect(dbpath) as conn:
                await conn.executescript("""
                    CREATE TABLE products(id INTEGER PRIMARY KEY, caption TEXT, owner TEXT);
                    CREATE TABLE translation_cache(source_text TEXT, target_lang TEXT,
                      last_used TEXT, used_count INTEGER);
                """)
                await conn.executemany("INSERT INTO products VALUES (?,?,?)",
                    [(1,raw,"owner"),(2,None,"owner")]+[(i,"Other caption","owner") for i in range(3,265)])
                await conn.executemany(
                    "INSERT INTO translation_cache VALUES (?, 'es', datetime('now', ?), ?)",
                    [(raw,"-100 days",1),(raw.strip(),"-100 days",1),
                     ("Body A","-100 days",1),("Body B","-100 days",1),
                     ("Obsolete","-100 days",1),("Recent","-5 days",1),("Frequent","-100 days",2)])
                await conn.commit()
                originals = await conn.execute_fetchall("SELECT id,caption,owner FROM products ORDER BY id")
            await db.cleanup_old_translations()
            async with aiosqlite.connect(dbpath) as conn:
                self.assertEqual(await conn.execute_fetchall("SELECT id,caption,owner FROM products ORDER BY id"), originals)
                entries = {x[0] for x in await conn.execute_fetchall("SELECT source_text FROM translation_cache")}
                self.assertEqual(entries, {raw,raw.strip(),"Body A","Body B","Recent","Frequent"})
                await conn.execute("UPDATE products SET caption = 'Edited' WHERE id=1")
                await conn.commit()
            await db.cleanup_old_translations()
            async with aiosqlite.connect(dbpath) as conn:
                entries = {x[0] for x in await conn.execute_fetchall("SELECT source_text FROM translation_cache")}
                self.assertEqual(entries, {"Recent","Frequent"})


if __name__ == "__main__":
    unittest.main()
