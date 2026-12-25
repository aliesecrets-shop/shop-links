"""Posting to social channels through their free official APIs.

Each sender returns an external id or raises SendError:
  SendError(..., uncertain=True)  -> the request may have been delivered (read timeout); never auto-retried
  SendError(..., config=True)     -> credentials missing/rejected; never auto-retried
  SendError(...)                  -> definite failure before delivery; safe to retry later
Secrets are only read here and are scrubbed from every error message.
"""

import re
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests

from . import settings as S

TIMEOUT = (6, 25)
URL = re.compile(r"https?://[^\s]+")


class SendError(Exception):
    def __init__(self, msg, uncertain=False, config=False, retry_after=None, rate_limited=False):
        super().__init__(msg)
        self.uncertain, self.config, self.retry_after, self.rate_limited = uncertain, config, retry_after, rate_limited


def scrub(msg: str) -> str:
    msg = str(msg)
    for k in S.SECRET_KEYS:
        v = S.secret(k)
        if v and len(v) > 5:
            msg = msg.replace(v, "***")
    return msg[:500]


def _req(method, url, **kw):
    try:
        r = requests.request(method, url, timeout=TIMEOUT, **kw)
    except (requests.ConnectTimeout, requests.exceptions.ConnectionError) as e:
        raise SendError("network error before delivery: " + scrub(e))
    except requests.ReadTimeout:
        raise SendError("no response (the post may have gone out)", uncertain=True)
    except requests.RequestException as e:
        raise SendError("request failed: " + scrub(e))
    return r


def _json(r):
    try:
        return r.json()
    except ValueError:
        return {}


def _fail(r, label):
    body = _json(r)
    graph_error = body.get("error") if isinstance(body.get("error"), dict) else {}
    msg = scrub(body.get("description") or body.get("message") or graph_error.get("message")
                or body.get("error") or r.text[:200])
    rate_limited = r.status_code == 429 or str(graph_error.get("code")) in {"4", "17", "32", "613"}
    if rate_limited:
        ra = (body.get("parameters") or {}).get("retry_after") or r.headers.get("Retry-After") or 300
        retry_after = int(ra) if str(ra).isdigit() else 300
        raise SendError(f"{label}: rate limited", retry_after=retry_after, rate_limited=True)
    if r.status_code in (401, 403):
        raise SendError(f"{label}: credentials rejected ({r.status_code}) {msg}", config=True)
    if r.status_code >= 500:
        raise SendError(f"{label}: server error {r.status_code}", uncertain=True)
    raise SendError(f"{label}: {r.status_code} {msg}")


# ── Telegram ──
def telegram(post: dict, cfg: dict):
    token, chat = S.secret("telegram_bot_token"), S.secret("telegram_chat_id")
    if not token or not chat:
        raise SendError("Telegram bot token / chat id not set", config=True)
    api = f"https://api.telegram.org/bot{token}/"
    if post["kind"] == "spotlight" and post.get("image_url"):
        r = _req("POST", api + "sendPhoto", json={"chat_id": chat, "photo": post["image_url"], "caption": post["text"]})
        if r.status_code == 400:                            # bad image: fall back to a text post with link preview
            r = None
        elif not r.ok:
            _fail(r, "telegram")
        else:
            return str(_json(r)["result"]["message_id"])
    payload = {"chat_id": chat, "text": post["text"],
               "link_preview_options": {"url": post["link"], "prefer_large_media": True}}
    r = _req("POST", api + "sendMessage", json=payload)
    if not r.ok:
        _fail(r, "telegram")
    return str(_json(r)["result"]["message_id"])


# ── Facebook Page ──
def facebook_page(post: dict, cfg: dict):
    page, token = S.secret("facebook_page_id"), S.secret("facebook_page_token")
    if not page or not token:
        raise SendError("Facebook page id / token not set", config=True)
    ver = cfg.get("fb_graph_version", "v27.0")
    r = _req("POST", f"https://graph.facebook.com/{ver}/{page}/feed",
             data={"message": post["text"], "link": post["link"], "access_token": token})
    if not r.ok:
        _fail(r, "facebook")
    return str(_json(r).get("id", ""))


# ── Instagram (content publishing API: image must be a public JPEG URL) ──
def instagram(post: dict, cfg: dict):
    uid, token = S.secret("instagram_user_id"), S.secret("instagram_token")
    if not uid or not token:
        raise SendError("Instagram user id / token not set", config=True)
    if not post.get("image_url") or not post["image_url"].lower().split("?")[0].endswith((".jpg", ".jpeg")):
        raise SendError("Instagram needs a public JPEG image URL (the item image is not hosted yet)", config=True)
    ver = cfg.get("fb_graph_version", "v27.0")
    base = f"https://graph.facebook.com/{ver}/"
    r = _req("POST", f"{base}{uid}/media", data={"image_url": post["image_url"], "caption": post["text"], "access_token": token})
    if not r.ok:
        _fail(r, "instagram")
    cid = _json(r).get("id")
    for _ in range(10):                                      # wait until the container is ready (max ~30s)
        s = _req("GET", f"{base}{cid}", params={"fields": "status_code", "access_token": token})
        code = _json(s).get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise SendError(f"instagram: container {code}")
        time.sleep(3)
    else:
        raise SendError("instagram: container not ready in time")
    r = _req("POST", f"{base}{uid}/media_publish", data={"creation_id": cid, "access_token": token})
    if not r.ok:
        _fail(r, "instagram")
    return str(_json(r).get("id", ""))


# ── Bluesky (AT Protocol, app password) ──
def _short_display(u: str) -> str:
    p = urlparse(u)
    d = p.netloc + p.path
    return d if len(d) <= 32 else d[:31] + "…"


def bluesky(post: dict, cfg: dict):
    handle, pw = S.secret("bluesky_handle"), S.secret("bluesky_app_password")
    if not handle or not pw:
        raise SendError("Bluesky handle / app password not set", config=True)
    r = _req("POST", "https://bsky.social/xrpc/com.atproto.server.createSession", json={"identifier": handle, "password": pw})
    if not r.ok:
        _fail(r, "bluesky")
    sess = _json(r)
    text, facets, first = post["text"], [], None
    for m in list(URL.finditer(text))[::-1]:                # shorten link text, keep the full URL in the facet
        url = m.group(0)
        text = text[:m.start()] + _short_display(url) + text[m.end():]
    cursor_text = text
    for url in URL.findall(post["text"]):
        disp = _short_display(url)
        i = cursor_text.find(disp)
        if i >= 0:
            bs = len(cursor_text[:i].encode("utf-8"))
            facets.append({"index": {"byteStart": bs, "byteEnd": bs + len(disp.encode("utf-8"))},
                           "features": [{"$type": "app.bsky.richtext.facet#link", "uri": url}]})
            first = first or url
    for m in re.finditer(r"#(\w+)", cursor_text):
        bs = len(cursor_text[:m.start()].encode("utf-8"))
        facets.append({"index": {"byteStart": bs, "byteEnd": bs + len(m.group(0).encode("utf-8"))},
                       "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": m.group(1)}]})
    if len(cursor_text) > 300:
        raise SendError("bluesky: text longer than 300 characters")
    record = {"$type": "app.bsky.feed.post", "text": cursor_text, "facets": facets,
              "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "langs": [post.get("lang", "en")]}
    if first:
        record["embed"] = {"$type": "app.bsky.embed.external",
                           "external": {"uri": first, "title": cursor_text.split("\n")[0][:100], "description": ""}}
    r = _req("POST", "https://bsky.social/xrpc/com.atproto.repo.createRecord",
             headers={"Authorization": "Bearer " + sess["accessJwt"]},
             json={"repo": sess["did"], "collection": "app.bsky.feed.post", "record": record})
    if not r.ok:
        _fail(r, "bluesky")
    return _json(r).get("uri", "")


# ── Mastodon ──
def mastodon(post: dict, cfg: dict):
    base, token = S.secret("mastodon_base_url").rstrip("/"), S.secret("mastodon_token")
    if not base or not token:
        raise SendError("Mastodon instance URL / token not set", config=True)
    if urlparse(base).scheme != "https":
        raise SendError("Mastodon instance URL must start with https://", config=True)
    r = _req("POST", base + "/api/v1/statuses",
             headers={"Authorization": "Bearer " + token, "Idempotency-Key": f"ap-{post['id']}"},
             json={"status": post["text"], "visibility": "public", "language": post.get("lang", "en")})
    if not r.ok:
        _fail(r, "mastodon")
    return str(_json(r).get("id", ""))


def facebook_group(post: dict, cfg: dict):
    from . import group_poster                  # imported late: group_poster needs SendError from this module
    return group_poster.send(post, cfg)


SENDERS = {"telegram": telegram, "facebook_page": facebook_page, "instagram": instagram,
           "bluesky": bluesky, "mastodon": mastodon, "facebook_group": facebook_group}
