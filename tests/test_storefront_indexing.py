"""Crawler-visible metadata for public pages and the Telegram shell."""
import unittest
from html.parser import HTMLParser
from pathlib import Path

from jinja2 import Environment


ROOT = Path(__file__).resolve().parents[1]


class Head(HTMLParser):
    def __init__(self, template, **context):
        super().__init__()
        self.meta = {}
        self.canonicals = []
        source = (ROOT / "webapp" / template).read_text(encoding="utf-8")
        self.feed(Environment(autoescape=True).from_string(source.split("</head>")[0]).render(**context))

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and "name" in attrs:
            self.meta[attrs["name"]] = attrs.get("content", "")
        if tag == "link" and attrs.get("rel") == "canonical":
            self.canonicals.append(attrs["href"])


class StorefrontIndexingTests(unittest.TestCase):
    def test_public_home_is_indexable_at_its_localized_url(self):
        url = "https://example.test/nl/"
        head = Head("localized_home.html", seo_url=url)
        self.assertEqual(head.canonicals, [url])
        self.assertIn("index", head.meta["robots"].split(", "))

    def test_shell_has_no_conflicting_index_or_canonical_signal(self):
        head = Head("index.html", seo_url="https://example.test/")
        self.assertIn("noindex", head.meta["robots"].split(", "))
        self.assertNotIn("googlebot", head.meta)
        self.assertEqual(head.canonicals, [])

    def test_product_and_category_honor_unpublishable_metadata(self):
        for template in ("category.html", "product.html"):
            with self.subTest(template=template):
                head = Head(template, seo_robots="noindex, follow", seo_googlebot="noindex, follow")
                self.assertIn("noindex", head.meta["robots"].split(", "))
                self.assertIn("noindex", head.meta["googlebot"].split(", "))
