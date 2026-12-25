import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from autopilot import channels, engine, settings, store
from autopilot.util import iso, utcnow


class Response:
    def __init__(self, status_code, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload or {}
        self.headers = headers or {}
        self.text = ""
        self.ok = 200 <= status_code < 300

    def json(self):
        return self._payload


class RateLimitTests(unittest.TestCase):
    def test_graph_rate_limit_codes_are_detected(self):
        for code in (4, 17, 32, 613):
            with self.subTest(code=code), self.assertRaises(channels.SendError) as caught:
                channels._fail(Response(400, {"error": {"code": code, "message": "Rate limited"}}), "meta")
            self.assertTrue(caught.exception.rate_limited)

    def test_http_429_is_detected(self):
        with self.assertRaises(channels.SendError) as caught:
            channels._fail(Response(429, headers={"Retry-After": "90"}), "meta")
        self.assertTrue(caught.exception.rate_limited)
        self.assertEqual(caught.exception.retry_after, 90)

    def test_non_rate_limit_graph_error_is_not_marked(self):
        with self.assertRaises(channels.SendError) as caught:
            channels._fail(Response(400, {"error": {"code": 190, "message": "Token expired"}}), "meta")
        self.assertFalse(caught.exception.rate_limited)


class ManualFallbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.patches = [
            patch.object(settings, "DATA", root),
            patch.object(settings, "SETTINGS_FILE", root / "settings.json"),
            patch.object(store, "DB_FILE", root / "posts.db"),
        ]
        for p in self.patches:
            p.start()
        store.init()
        settings.save({"dry_run": False, "paused": False, "channels": {
            "facebook_page": {"enabled": True}, "instagram": {"enabled": True}, "telegram": {"enabled": True},
        }})

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def _post(self, channel):
        now = utcnow()
        pick_id = store.run(
            "INSERT INTO picks(slug, day, status, url_en, item_ids) VALUES (?,?,?,?,?)",
            (f"pick-{channel}", now.strftime("%Y-%m-%d"), "published", "https://example.com/pick", '["1"]'))
        return store.run(
            "INSERT INTO posts(pick_id, channel, kind, lang, scheduled_at, status, attempts, text, created_at, gate) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (pick_id, channel, "pick", "en", iso(now - timedelta(minutes=1)), "queued", 0,
             "A post", iso(now), "[]")), now

    def test_facebook_and_instagram_rate_limits_become_manual_posts(self):
        for channel in ("facebook_page", "instagram"):
            with self.subTest(channel=channel):
                post_id, now = self._post(channel)
                sender = Mock(side_effect=channels.SendError("rate limited", rate_limited=True))
                with patch.object(engine, "_items_for", return_value=[{"id": "1"}]), \
                     patch.object(engine.W, "gate", return_value=[]), \
                     patch.object(engine.publisher, "site_live", return_value=True), \
                     patch.dict(channels.SENDERS, {channel: sender}):
                    self.assertEqual(engine.send_due(now), 0)
                post = store.one("SELECT status, attempts, error FROM posts WHERE id=?", (post_id,))
                self.assertEqual(post["status"], "manual")
                self.assertEqual(post["attempts"], 1)
                self.assertIn("rate limited", post["error"])

    def test_non_meta_rate_limit_keeps_existing_retry_behavior(self):
        post_id, now = self._post("telegram")
        sender = Mock(side_effect=channels.SendError("rate limited", retry_after=90, rate_limited=True))
        with patch.object(engine, "_items_for", return_value=[{"id": "1"}]), \
             patch.object(engine.W, "gate", return_value=[]), \
             patch.object(engine.publisher, "site_live", return_value=True), \
             patch.dict(channels.SENDERS, {"telegram": sender}):
            self.assertEqual(engine.send_due(now), 0)
        post = store.one("SELECT status, attempts FROM posts WHERE id=?", (post_id,))
        self.assertEqual(post["status"], "queued")
        self.assertEqual(post["attempts"], 1)


if __name__ == "__main__":
    unittest.main()
