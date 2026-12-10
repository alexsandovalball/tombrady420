"""Exercise public URL discovery without starting Telegram or opening a catalog database."""
import ast
import html
import json
import re
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from xml.etree import ElementTree

from jinja2 import Environment, FileSystemLoader


ROOT = Path(__file__).resolve().parents[1]


class ProductDiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_visible_product_without_media_has_same_home_sitemap_and_detail_url(self):
        products = [dict(id=i, public_id=offset, caption="Example", category="", subcategory="")
                    for offset, i in enumerate((1310, 1514), 1)]
        ui = dict(catalog_title="Catalog", catalog_desc="Catalog", new_products="Recent",
                  searching="Searching", no_results="None", search_error="Error", search_results="Results")
        scope = dict(
            re=re, json=json, html=html, _STOREFRONT_DOMAIN="https://example.test",
            SUPPORTED_LANGUAGES=("en",), EXCLUDED_FROM_ALL_PRODUCTS=(),
            _catalog_db=SimpleNamespace(get_category_summary=AsyncMock(return_value=({}, {}, {})),
                get_all_products_excluding_categories=AsyncMock(return_value=products)),
            _seo_ui=lambda lang: ui, _normalize_seo_language=lambda lang: lang,
            _build_seo_context=lambda **kwargs: dict(ui=ui), get_all_categories=lambda: [],
            _public_catalog_bot_url=lambda: "", _public_order_context=AsyncMock(return_value={}),
            _collect_media_info=lambda product: [], _caption_parts=lambda caption: (caption, "", []),
            _localized_path=lambda path, lang: path, _product_translation_languages=AsyncMock(return_value={}),
            _newest_lastmod=lambda *args: "2026-01-01", _static_seo_lastmod=lambda date: date,
            _seo_mapping_freshness=AsyncMock(return_value=("2026-01-01", {}, {})),
            _log_seo_public_request=lambda *args: None, _seo_cached_response=lambda *args: None,
            _product_lastmod=lambda product, today: today, _product_photo_image_urls=lambda *a, **kw: [],
            _product_video_urls=lambda *a, **kw: [], _product_video_thumbnail_url=lambda p: "",
            _sitemap_alternate_xml=lambda *args: "", _SEO_SITEMAP_CACHE_SECONDS=1,
            _seo_store_and_respond=lambda request, key, xml, **kw: xml,
        )
        names = {"_absolute_storefront_url", "_canonical_product_path", "_generate_slug",
                 "_product_seo_id", "_product_public_id", "_product_primary_image_url",
                 "_product_card_preview_media", "_recent_product_card", "_localized_url",
                 "_taxonomy_product_dates", "_build_storefront_index_context", "serve_sitemap_xml"}
        # Use the real web functions without module-level service startup.
        tree = ast.parse((ROOT / "webhook_server.py").read_text(encoding="utf-8"))
        tree.body = [node for node in tree.body if getattr(node, "name", "") in names]
        for node in tree.body:
            node.decorator_list = []
        import __future__
        exec(compile(tree, "webhook_server.py", "exec", flags=__future__.annotations.compiler_flag), scope)
        ctx, _ = await scope["_build_storefront_index_context"](None, include_seo_links=True)
        env = Environment(loader=FileSystemLoader(ROOT / "webapp"), autoescape=True)
        home = env.get_template("localized_home.html").render(ctx)
        sitemap = ElementTree.fromstring(await scope["serve_sitemap_xml"](None))
        locations = {node.text for node in sitemap.findall("{*}url/{*}loc")}
        for product in products:
            path = f"/product/{product['id']}/example"
            canonical = "https://example.test" + path
            self.assertIn(f'href="{path}"', home)
            self.assertIn(canonical, locations)
            head = env.from_string(env.loader.get_source(env, "product.html")[0].split("</head>")[0])
            self.assertIn(f'rel="canonical" href="{canonical}"', head.render(seo_url=canonical))
