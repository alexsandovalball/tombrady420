"""Unavailable public pages must report an honest status without changing identities."""
import logging
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock
from jinja2 import Environment, FileSystemLoader
from starlette.responses import HTMLResponse
from starlette import status

from test_integrity_safeguards import ROOT, load_function


class HttpIntegrityTests(unittest.IsolatedAsyncioTestCase):
    async def test_unavailable_page_does_not_redirect_to_unrelated_page(self):
        env = Environment(loader=FileSystemLoader(ROOT / "webapp"), autoescape=True)
        scope = dict(
            _localized_path=lambda path, language:path,
            _seo_ui=lambda language:{"home":"Home"},
            _catalog_db=SimpleNamespace(get_deleted_product_redirect=AsyncMock(return_value=None)),
            _infer_missing_product_redirect_path=AsyncMock(return_value="/category/example"),
            _build_seo_context=lambda **kwargs:{"seo_title":kwargs["title"],"seo_desc":kwargs["desc"],"seo_lang":"en"},
            _absolute_storefront_url=lambda path:"https://fixture.invalid"+path,
            templates=SimpleNamespace(env=env), HTMLResponse=HTMLResponse, status=status, logger=logging.getLogger(__name__),
        )
        handler = load_function("webhook_server.py","_missing_product_redirect",scope)
        response = await handler(404,request=SimpleNamespace(url=SimpleNamespace(path="/product/404/fixture")))
        self.assertEqual(response.status_code,404)
        self.assertNotIn("location",response.headers)
        self.assertEqual(response.headers["cache-control"],"no-store")
        self.assertEqual(response.headers["x-robots-tag"],"noindex")
        self.assertIn(b'Product unavailable',response.body)
        self.assertIn(b'href="/category/example"',response.body)
