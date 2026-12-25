import unittest

from autopilot import copywriter as W
from autopilot import settings

BASE = settings.DEFAULTS["site_base_url"]


def _item(n):
    return {"id": str(n), "short_name": f"Item {n}", "price": 5.0 + n, "orig_price": 0, "orders": 2000, "score": 10 - n,
            "tracking_url": f"https://s.click.aliexpress.com/e/_abc{n}", "image_url": "https://ae01.alicdn.com/x.jpg",
            "coupon_code": "", "coupon_end": None, "niche": None, "tier": "feature", "excluded": 0}


PICK = {"slug": "test-pick", "title_en": "Test pick", "title_he": "בדיקה", "theme_key": "daily:x", "niche": None}


class FacebookPageLinkTests(unittest.TestCase):
    def setUp(self):
        self.cfg = settings.load()
        self.items = [_item(i) for i in range(1, 5)]

    def test_page_pick_post_shows_affiliate_and_pick_links(self):
        post = W.compose("facebook_page", "pick", PICK, self.items, self.cfg)
        self.assertIn(self.items[0]["tracking_url"], post["text"])
        self.assertIn(f"{BASE}/picks/test-pick/", post["text"])
        self.assertEqual(W.gate(post["text"], "facebook_page", "pick", self.items, self.cfg, "en"), [])

    def test_page_pick_post_without_links_is_blocked(self):
        fails = W.gate("Hello\n\nAffiliate link", "facebook_page", "pick", self.items, self.cfg, "en")
        self.assertIn("missing link", fails)


if __name__ == "__main__":
    unittest.main()
