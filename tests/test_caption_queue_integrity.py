import logging
import unittest
from test_integrity_safeguards import load_function

class QueueIntegrityTests(unittest.IsolatedAsyncioTestCase):
    async def test_stable_cursor_and_persistence_failure(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock
        db = SimpleNamespace(
            next_missing_caption=AsyncMock(side_effect=[(1,"Sample","es"),(2,"Other","fr"),None]),
            get_bot_setting=AsyncMock(return_value=None),
            set_bot_setting=AsyncMock(),
            get_cached_translation_coverage=AsyncMock(side_effect=[
                {"Sample":set()}, {"Sample":set()}, {"Other":{"fr"}}]),
            cache_translation=AsyncMock(),
        )
        provider = SimpleNamespace(translate=AsyncMock(side_effect=["Sample","Autre"]),
            get_cached_translation=AsyncMock(return_value="Verified"))
        warm = load_function("webhook_server.py","_seo_translation_warmup_once",
            {"_catalog_db":db, "translation_service":provider, "SUPPORTED_LANGUAGES":["en","es","fr"],
             "EXCLUDED_FROM_ALL_PRODUCTS":[], "logger":logging.getLogger(__name__)})
        self.assertEqual(await warm(),0)
        self.assertEqual(await warm(),1)
        self.assertEqual(await warm(),0)
        self.assertEqual(db.set_bot_setting.await_args_list[0].args,("seo_caption_retry_cursor","1:es"))
        self.assertEqual(db.set_bot_setting.await_args_list[1].args,("seo_caption_retry_cursor","2:fr"))
        db.cache_translation.assert_awaited_once_with("Sample","en","es","Verified")

    async def test_missing_pair_picker_survives_insert_edit_and_hidden_row(self):
        import tempfile
        from contextlib import asynccontextmanager
        from pathlib import Path
        import aiosqlite

        with tempfile.TemporaryDirectory() as directory:
            dbpath=str(Path(directory)/"queue.sqlite")
            @asynccontextmanager
            async def connection(_):
                async with aiosqlite.connect(dbpath) as conn:
                    yield conn
            picker=load_function("database.py","next_missing_caption",{})
            db=type("Fixture",(),{"get_connection":connection,"next_missing_caption":picker})()
            async with aiosqlite.connect(dbpath) as conn:
                await conn.executescript("""
                    CREATE TABLE products(id INTEGER PRIMARY KEY,caption TEXT,category TEXT,owner TEXT);
                    CREATE TABLE translation_cache(source_text TEXT,source_lang TEXT,target_lang TEXT,translated_text TEXT);
                    INSERT INTO products VALUES(10,'A','visible','owner'),(20,'B','visible','owner');
                """)
                await conn.commit()
            cursor=None
            languages=['es','fr']
            first=await db.next_missing_caption(languages,['hidden'],cursor)
            self.assertEqual(first,(10,'A','es'))
            cursor=f"{first[0]}:{first[2]}"
            async with aiosqlite.connect(dbpath) as conn:
                await conn.executescript("""
                    INSERT INTO products VALUES(30,'C','visible','owner');
                    UPDATE products SET caption='Edited' WHERE id=10;
                    UPDATE products SET category='hidden' WHERE id=20;
                """)
                await conn.commit()
            for _ in range(4):
                pair=await db.next_missing_caption(languages,['hidden'],cursor)
                self.assertIsNotNone(pair)
                pid,capt,lang=pair
                cursor=f"{pid}:{lang}"
                async with aiosqlite.connect(dbpath) as conn:
                    await conn.execute("INSERT INTO translation_cache VALUES (?,'en',?,'saved')",(capt,lang))
                    await conn.commit()
            self.assertIsNone(await db.next_missing_caption(languages,['hidden'],cursor))
            async with aiosqlite.connect(dbpath) as conn:
                self.assertEqual(set(await conn.execute_fetchall("SELECT source_text,target_lang FROM translation_cache")),
                    {("Edited","es"),("Edited","fr"),("C","es"),("C","fr")})
                self.assertEqual(await conn.execute_fetchall("SELECT id,owner FROM products ORDER BY id"),
                    [(10,"owner"),(20,"owner"),(30,"owner")])
