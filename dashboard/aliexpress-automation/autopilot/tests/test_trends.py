import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from autopilot import aliexpress_api as api
from autopilot import feed, settings, store, trends
from autopilot.tests.test_aliexpress_api import product

TRENDS_RSS = """<?xml version="1.0"?>
<rss xmlns:ht="https://trends.google.com/trending/rss" version="2.0"><channel>
<item><title>Phone Holder</title><ht:approx_traffic>20,000+</ht:approx_traffic></item>
<item><title>Some Football Match</title><ht:approx_traffic>500K+</ht:approx_traffic></item>
</channel></rss>"""


class FakeResp:
    def __init__(self, text="", data=None):
        self.text, self._data = text, data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


class FakeSession:
    def get(self, url, params=None, headers=None, timeout=None):
        if "trends.google.com" in url:
            return FakeResp(text=TRENDS_RSS)
        if "suggestqueries" in url:
            return FakeResp(data=[params["q"], [params["q"] + " magnetic", params["q"] + " car"]])
        return FakeResp(data=[{"name": "caturday", "history": [{"uses": "1000"}, {"uses": "900"}]}])


class TermTests(unittest.TestCase):
    def test_tokens_drop_stopwords_and_plurals(self):
        self.assertEqual(trends.term_tokens("best phone holders for car"), {"phone", "holder", "car"})

    def test_traffic_parsing(self):
        self.assertEqual(trends._traffic("20,000+"), 20000)
        self.assertEqual(trends._traffic("500K+"), 500000)
        self.assertEqual(trends._traffic(""), 0)

    def test_entity_declaring_feed_is_ignored(self):
        class Evil:
            def get(self, *a, **k):
                return FakeResp(text='<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><rss/>')
        self.assertEqual(trends.google_trends(["US"], Evil()), [])

    def test_bad_geo_is_skipped(self):
        self.assertEqual(trends.google_trends(["../x"], FakeSession()), [])


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(settings, "DATA", Path(self.tmp.name)),
                        patch.object(settings, "SETTINGS_FILE", Path(self.tmp.name) / "s.json"),
                        patch.object(store, "DB_FILE", Path(self.tmp.name) / "t.db")]
        for p in self.patches:
            p.start()
        store.init()
        items = [api.to_item(product(str(1005001 + i), product_title=t)) for i, t in enumerate([
            "Magnetic phone holder for car dashboard mount",
            "Foldable desk phone holder stand aluminum",
            "Flexible gooseneck phone holder for bed",
            "Bike handlebar phone holder waterproof",
            "Wireless earbuds bluetooth 5.3"])]
        feed.import_items(items, "test")

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_matching_requires_real_title_overlap(self):
        pool = store.rows("SELECT * FROM items")
        self.assertEqual(len(trends.match_items("phone holder", pool)), 4)
        self.assertEqual(trends.match_items("some football match", pool), [])

    def test_research_drafts_unapproved_pick_for_matching_trend_only(self):
        cfg = settings.load()
        cfg["trend_seeds"] = []
        res = trends.research(cfg, FakeSession(), max_drafts=2)
        self.assertEqual(res["errors"], {})
        self.assertEqual(len(res["drafted"]), 1)
        pick = store.one("SELECT * FROM picks WHERE kind='trend'")
        self.assertEqual(pick["status"], "planned")
        self.assertIn("Phone holder", pick["title_en"])
        self.assertIn("phone holder", pick["intro_en"].lower())
        self.assertEqual(pick["gate"], "[]")

    def test_same_trend_not_drafted_twice(self):
        cfg = settings.load()
        day = "2026-12-25"
        self.assertIsNotNone(trends.draft_pick("phone holder", "google_trends", day, cfg))
        self.assertIsNone(trends.draft_pick("phone holder", "google_trends", day, cfg))

    def test_failing_source_does_not_stop_others(self):
        import requests

        class Broken(FakeSession):
            def get(self, url, **k):
                if "suggestqueries" in url:
                    raise requests.ConnectionError("down")
                return super().get(url, **k)
        cfg = settings.load()
        cfg["trend_seeds"] = ["phone holder"]
        res = trends.collect(cfg, Broken())
        self.assertGreater(res["signals"], 0)
        self.assertEqual(store.rows("SELECT 1 FROM trends WHERE source='google_suggest'"), [])


if __name__ == "__main__":
    unittest.main()
