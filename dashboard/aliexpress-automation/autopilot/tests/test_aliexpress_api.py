import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from autopilot import aliexpress_api as api, engine
from autopilot import feed, settings, store

CREDS = {"app_key": "k", "app_secret": "s", "tracking_id": "t"}


def product(pid="1005001", **over):
    p = {"product_id": pid, "product_title": "Magnetic phone holder for car dashboard mount",
         "target_sale_price": "12.50", "target_original_price": "20.00", "lastest_volume": "5400",
         "evaluate_rate": "96.5%", "commission_rate": "8.0%",
         "promotion_link": "https://s.click.aliexpress.com/e/_abc",
         "product_main_image_url": "https://ae01.alicdn.com/kf/x.jpg", "first_level_category_name": "Automobiles"}
    p.update(over)
    return p


class FakeSession:
    def __init__(self, payload):
        self.payload, self.sent = payload, None

    def post(self, url, data=None, timeout=None):
        self.sent = data
        payload = self.payload

        class R:
            def json(self):
                return payload
        return R()


def wrap(products, method="aliexpress.affiliate.product.query"):
    return {method.replace(".", "_") + "_response": {"resp_result": {"resp_code": 200, "result": {
        "products": {"product": products}}}}}


class ApiTests(unittest.TestCase):
    def test_sign_is_stable_and_sorted(self):
        a = api.sign({"b": "2", "a": "1"}, "secret")
        self.assertEqual(a, api.sign({"a": "1", "b": "2"}, "secret"))
        self.assertEqual(a, a.upper())
        self.assertEqual(len(a), 64)

    def test_call_signs_request_and_never_sends_secret(self):
        s = FakeSession(wrap([]))
        api.call(api.METHOD_SEARCH, {"keywords": "x"}, CREDS, s)
        self.assertNotIn("app_secret", s.sent)
        self.assertNotIn("s", s.sent.values())
        self.assertEqual(s.sent["sign"], api.sign({k: v for k, v in s.sent.items() if k != "sign"}, "s"))

    def test_missing_credentials(self):
        with self.assertRaises(api.ApiError):
            api.call(api.METHOD_SEARCH, {}, {"app_key": "", "app_secret": "", "tracking_id": ""}, FakeSession({}))

    def test_error_response(self):
        with self.assertRaises(api.ApiError):
            api.call(api.METHOD_SEARCH, {}, CREDS, FakeSession({"error_response": {"code": 29, "msg": "Invalid sign"}}))

    def test_to_item_mapping(self):
        it = api.to_item(product())
        self.assertEqual(it["id"], "1005001")
        self.assertEqual(it["price"], 12.5)
        self.assertEqual(it["orders"], 5400)
        self.assertEqual(it["rating"], 96.5)
        self.assertEqual(it["commission_pct"], 8.0)
        self.assertEqual(it["product_url"], "https://www.aliexpress.com/item/1005001.html")
        self.assertIsNone(api.to_item(product(pid="abc")))

    def test_search_filters_price_range(self):
        s = FakeSession(wrap([product("1"), product("2", target_sale_price="80")]))
        got = api.search("holder", max_price=50, creds=CREDS, session=s)
        self.assertEqual([i["id"] for i in got], ["1"])


class DiscoverTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patches = [patch.object(settings, "DATA", Path(self.tmp.name)),
                        patch.object(settings, "SETTINGS_FILE", Path(self.tmp.name) / "s.json"),
                        patch.object(store, "DB_FILE", Path(self.tmp.name) / "t.db")]
        for p in self.patches:
            p.start()
        store.init()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_discover_vets_and_stores(self):
        s = FakeSession(wrap([product("1"), product("2", evaluate_rate="70%"), product("3", promotion_link="")]))
        with patch.object(api, "credentials", return_value=CREDS), patch.object(api.requests, "post", s.post):
            out = api.discover("holder")
        self.assertEqual(out["stats"]["rows"], 3)
        rows = {r["id"]: r for r in store.rows("SELECT id, tier, rating FROM items")}
        self.assertEqual(rows["1"]["tier"], "feature")
        self.assertEqual(rows["2"]["tier"], "catalog")     # low rating cannot be featured
        self.assertEqual(rows["3"]["tier"], "reject")      # no tracking link
        self.assertEqual(rows["1"]["rating"], 96.5)

    def test_weekly_discovery_imports_hot_products_and_records_run(self):
        result = {"stats": {"rows": 1, "new": 1, "featured": 1}}
        with patch.object(api, "discover", return_value=result) as discover:
            self.assertEqual(engine.weekly_api_discovery(), result)
        discover.assert_called_once_with("", hot=True, sort="LAST_VOLUME_DESC", pages=3)
        self.assertIsNotNone(store.kv_get("last_weekly_api_discovery"))

    def test_weekly_discovery_can_be_disabled(self):
        settings.save({"weekly_api_discovery": False})
        with patch.object(api, "discover") as discover:
            self.assertEqual(engine.weekly_api_discovery(), {"skipped": "disabled"})
        discover.assert_not_called()


if __name__ == "__main__":
    unittest.main()
