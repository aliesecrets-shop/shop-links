# Posting plan: site first, social second

Date: 2026-12-25. Companion to `IMPROVEMENT_PLAN.md` (security and reliability findings still apply and come first).
Evidence below comes from reading the code and a read-only aggregate query of `data/app.db`. No posting, scraping or network calls were made, and no secrets were read.

## Implementation status

The separate `autopilot/` workflow now implements feed import and vetting, curated bilingual picks, generated/validated site pages, site-first publishing, a local dashboard, and queued official-API social integrations. Dry-run is the default; no live publication or real social post has been authorized. The legacy GitHub uploader now raises instead of overwriting the shop. GitHub Pages must deploy the generated-path allowlist as well as the root shop files; operational safeguards and open decisions in this document still apply.

## 1. How the app works today

```text
CSV/XLS import -> products table (3,209 rows) -> scheduler/Run Now
  -> run_automation_cycle(): newest N products with an image, never posted
  -> for each platform: one caption template, raw AliExpress title, random generic phrase
       telegram (Bot API, Hebrew) | facebook page (EN) + group (HE) via Playwright
       instagram via Playwright | youtube via Playwright
  -> post_log row per platform
  -> update_github_pages(): regenerates the WHOLE catalog index.html and pushes it
```

## 2. What the data shows

| Finding | Evidence |
|---|---|
| Spam-level volume | About 2,500 successful posts per platform. 200-240 successes a day in Oct/Nov, which is roughly 80 products a day on each platform. Telegram alone: 2,520 posts. |
| Whole catalog dumped once | 3,209 products, about 2,500 posted once each. Nothing is re-used, nothing is themed, nothing is measured. |
| Posting stalled | No successes between 2026-11-03 and 2026-12-25 in the last-14-days view. 4 today. |
| YouTube is broken | 2,246 failed vs 121 ok. 1,277 are "No video found", 887 are `get_setting() takes 1 positional argument but 2 were given` (a code bug). |
| Facebook Page flaky | 130 failures (timeouts). Instagram 15. |
| Captions are generic and partly untrue | One template for every item. A random phrase is appended, including the Hebrew "I ordered and recommend it warmly" (a fake first-hand claim) and "grab it before it's gone" with no real deadline. Titles are the raw keyword-stuffed AliExpress titles. |
| Dead-end for the reader | Instagram says "Link in Bio", but the bio link is a 400-item catalog. The reader has to search by code. |
| Site publishing is risky | `github_uploader.py` writes root `index.html` with an older template, so it would overwrite the curated shop. It also has no HTML escaping and no timeouts. |
| Posts are not linked to the site | The site has no page per post, so social posts cannot link to "this pick". |

## 3. Target workflow

```text
1. PICK     choose a theme or deal (coupon with a real expiry, cheap viral find, high-ticket pick), 3-5 items
2. SITE     publish a pick page: /picks/<date>-<slug>/   (the canonical post)
3. SOCIAL   each channel gets a short post that links to that pick page
4. MEASURE  clicks, then affiliate report by channel, then weekly review
```

### 3.1 The pick page (what "post to the site first" means)

- Static page per pick under `picks/<yyyy-mm-dd>-<slug>/index.html`, plus `picks/index.html` (archive) and `picks/latest/` (redirects to the newest pick, so the Instagram bio link never has to change).
- Content per page: short honest intro (1-2 sentences), 3-5 items with image, short rewritten name, price, code, affiliate button, the coupon and its real end date if any, affiliate disclosure, "last checked" date.
- Open Graph tags (title, description, image) so Telegram, Facebook and WhatsApp show a proper link preview. This is what makes one link per post work.
- Add `sitemap.xml`. Keep the existing 400-item catalog as the "browse everything" page.
- Safety: escape every field, allow only `https://` links, never touch root `index.html`, publish only approved picks.

### 3.2 Social posts (generated from the pick, edited by you)

| Channel | Language | Rate | Format | Link |
|---|---|---|---|---|
| Telegram `@shoppsecrets` | Hebrew | 1-2 a day | Pick title, 3 bullets, deadline if real, one link | Pick page |
| Instagram `@ali.e.secrets` | English | 3-4 a week | Reel or carousel, 1 hero item, "all picks: link in bio" | Bio to `/picks/latest/` |
| Facebook Page | English | 3 a week | Link post with the OG preview | Pick page |
| Facebook Group | Hebrew | 1-2 a week | Question or tip first, link second (read group rules) | Pick page |

Writing rules: lead with the benefit, not the raw title. One price. One reason. No claims of personal use or testing unless true. Urgency only with a real coupon end date. Every post carries an affiliate disclosure. Do not post the same item to the same channel twice within 30 days.

Template (Telegram, Hebrew; fill the placeholders):

```text
{pick_title}
• {short_name_1} - {price_1}
• {short_name_2} - {price_2}
• {short_name_3} - {price_3}
{coupon_line_if_real}
{pick_url}?utm_source=telegram&utm_medium=social&utm_campaign={slug}
קישורי שותפים - ייתכן שנקבל עמלה, ללא עלות נוספת עבורכם.
```

### 3.3 Tracking

- Create one AliExpress tracking ID per channel (telegram, instagram, facebook) so the affiliate report shows what pays.
- Add UTM parameters to the pick-page link.
- Add a privacy-friendly counter to the site (for example GoatCounter) and say so in the site's privacy line.
- Weekly review: which theme, which channel, which item type earned. Drop what does not.

## 4. Dashboard changes, in order

| Phase | Work | Done when |
|---|---|---|
| 0. Safety | Rotate exposed credentials, untrack `data/` and `.gitignore` it, bind to 127.0.0.1, retire Facebook/Instagram/YouTube Playwright posting, stop `github_uploader.py` writing root `index.html` | Nothing can overwrite the shop or leak a login |
| 1. Data | Import the 3,882-row feed. Add columns: category, commission rate, orders, coupon code, coupon end date, source currency. Keep currency as given. | Products can be filtered by category, commission and coupon expiry |
| 2. Picks | New `picks` table (draft, approved, published). Dashboard "Picks" tab: filter, choose 3-5 items, edit text, approve. New `site_publisher.py` writes only under `picks/`. | One approved pick appears at its own URL with a correct link preview |
| 3. Composer | Generate per-channel text from a pick, with preview and copy buttons. Telegram sends only after approval, with a cycle lock and one attempt per item and channel. | One approval produces the Telegram post and ready-to-paste Instagram/Facebook text |
| 4. Measure | Add the counter and UTM links. Show per-channel clicks next to the affiliate report. | Weekly review takes 10 minutes |

Replace "Run Now" with "Prepare drafts". Keep Telegram automatic only after approval.

## 5. First two weeks

1. Day 1-2: Phase 0. Pick the first three themes.
2. Day 3-5: Phase 1 and a manual first pick page, to test the layout and the link preview.
3. Week 2: Phase 2 and 3. Start with one pick a day on Telegram, plus 3 Instagram posts.
4. End of week 2: read clicks and the affiliate report, then decide the next themes.

Start with coupons that expire soon (they have real deadlines), then cheap viral finds, then high-ticket picks.

## 6. Decisions needed from the owner

1. Confirm that Facebook/Instagram browser posting and YouTube automation are retired. Who posts there instead: you by hand, or an assistant using the official APIs?
2. Approve the privacy-friendly counter on the site.
3. Approve rotating the exposed credentials and untracking `data/`.
4. Confirm the posting rates above, or give your own.
