# AliExpress Affiliate Automation App — Improvement Plan

Review date: 2026-12-25  
Review mode: read-only source review with six specialist agents in parallel. No app, tests, scheduler, scraping, posting, or network activity was run. No project code or settings were changed. Credential values are deliberately omitted throughout.

## 1. Executive summary

The app already has useful foundations: a local FastAPI dashboard, SQLite product and post history, product-ID uniqueness, an existing Telegram Bot API integration, configurable scheduling, and a shop-site sync. Keep those foundations and the current Python/FastAPI/SQLite/static-dashboard stack.

The five highest-impact problems are:

1. **Critical — credentials and browser sessions are present in tracked project files.** A translation-provider credential is hard-coded in source; Telegram and GitHub credentials and Facebook/Instagram browser-state files are present in the project data directory. Values are intentionally not reproduced. See Security findings SEC-01 and SEC-02.
2. **Critical — the dashboard is an unauthenticated control surface bound to all interfaces.** Reachable clients can invoke posting/settings/import/delete actions, and settings responses can expose configured credentials. See SEC-03 and SEC-04.
3. **Critical — product media is currently absent.** The preceding cleanup removed 45,147 matching image/video files recursively. A current workspace check found zero image/video files under `temp_images/`; the app stores and selects local image paths. Restore or reacquire those assets before expecting image-based posting to work. See DATA-06.
4. **High — Facebook and Instagram use Playwright to publish through logged-in browser sessions.** This is the account-lock/reach risk identified in the project brief and must be retired, not made stealthier. See PUB-01.
5. **High — there is no real approval/export queue or reliable delivery state.** “Run now” launches posting directly; the current preview is not an approval queue. Concurrent cycles and ambiguous platform success can create duplicates or mark unconfirmed posts successful. See PUB-02 and REL-01 through REL-03.

**Most important change:** contain the credential/session exposure first—rotate/revoke exposed credentials, invalidate browser sessions, stop returning secrets, and make the dashboard loopback-only unless authenticated remote use is explicitly required. Only then change publishing behavior.

Assumptions and limits: source and project structure were reviewed; the configured SQLite database was inspected read-only for schema and aggregate data only. No live services, deployment firewall, provider credentials, Git history secret scan, or external assistant permissions were validated. The 2026-12-25 filesystem check found `temp_images/` present but with zero image/video files; Git reported no deleted tracked media files. Treat the runtime image-loss observation as current-workspace evidence, not proof about backups or remote assets.

## 2. Current state map

### Architecture diagram (text)

```text
start.bat / run_app.bat
        |
        v
app_main.py (FastAPI + Uvicorn :8000; static dashboard/API)
        |                         |
        | settings / manual run   +--> static/index.html + app.js + style.css
        | scheduler toggle        +--> static/products.html / shop.html
        v
automation_engine.run_automation_cycle()
        |
        +--> SQLite products + post_log (db_manager.py)
        +--> optional AliExpress fetcher (currently hard-disabled in cycle)
        +--> Telegram Bot API ------------------> Telegram channel
        +--> Playwright saved sessions --------> Facebook Page + Group
        |                                        Instagram
        +--> Playwright / YouTube helpers ------> YouTube
        +--> GitHub uploader -------------------> shop-links static catalog

CSV/XLS/XLSX path --> product_importer --> image download (utils.py)
                   --> products in SQLite --> preview / automation / shop sync
```

### Module table

| Area | Modules | Current responsibility and evidence |
|---|---|---|
| Startup/API/scheduler | `start.bat`, `run_app.bat`, `app_main.py` | Launches Uvicorn on port 8000; exposes dashboard APIs; scheduler is process-local and enabled through `/api/toggle`. [start.bat#L11-L26](start.bat#L11-L26) [app_main.py#L64-L110](app_main.py#L64-L110) |
| Dashboard | `static/index.html`, `static/app.js`, `static/style.css`, `static/products.html` | Settings, product preview/history/log views and API calls. [static/app.js#L40-L60](static/app.js#L40-L60) [static/index.html#L69-L100](static/index.html#L69-L100) |
| Collection/import | `aliexpress_fetcher.py`, `product_importer.py`, `utils.py` | Scrapes products or imports local CSV/Excel paths, downloads images, stores product records. [product_importer.py#L35-L47](product_importer.py#L35-L47) [product_importer.py#L117-L140](product_importer.py#L117-L140) |
| Orchestration | `automation_engine.py` | Selects products, creates localized captions, checks active schedule, invokes platforms, writes outcomes, and triggers shop sync. [automation_engine.py#L855-L953](automation_engine.py#L855-L953) [automation_engine.py#L990-L1106](automation_engine.py#L990-L1106) |
| Persistence/config | `db_manager.py`, `config.py`, `data/app.db`, `data/settings.json` | SQLite product/post records and JSON settings. Settings are loaded/saved directly; tracked settings contain credentials. [db_manager.py#L32-L68](db_manager.py#L32-L68) [config.py#L56-L76](config.py#L56-L76) |
| Telegram | `telegram_poster.py` | Bot API publishing with URL-image, local-image, then text fallback. [telegram_poster.py#L116-L172](telegram_poster.py#L116-L172) |
| Browser posting/session state | `session_manager.py`, `automation_engine.py`, `youtube_poster.py`, `youtube_uploader.py`, `data/*storage_state.json`, `data/*_profile/` | Persistent browser state and Playwright posting flows for Meta and YouTube. [session_manager.py#L59-L85](session_manager.py#L59-L85) [automation_engine.py#L633-L848](automation_engine.py#L633-L848) |
| Shop publishing | `github_uploader.py` | Generates shop HTML from recent products and pushes it to GitHub. [github_uploader.py#L62-L75](github_uploader.py#L62-L75) [github_uploader.py#L104-L128](github_uploader.py#L104-L128) |
| Video helpers | `video_fetcher.py`, `video_formatter.py`, `youtube_poster.py` | Fetches/formats media and feeds YouTube posting helpers; dependencies need reconciliation. [video_formatter.py#L1-L2](video_formatter.py#L1-L2) |

### Data flow

1. Scraper or local-file importer maps product fields and may download an image into `temp_images/`.
2. `db_manager.add_product()` stores product fields in SQLite; scraped product uniqueness is enforced by AliExpress ID, while import IDs may be derived from title plus affiliate link.
3. The dashboard preview queries a small set of products. It does not create reviewable post records, approvals, or destination-specific content.
4. The scheduler or manual-run route starts the same automation cycle. The cycle selects products and sends content sequentially to configured destinations, then logs status.
5. Import and automation paths can trigger GitHub catalog generation/sync. This is separate from the operator approving a post.

### Posting flow by destination

| Destination | Current source behavior | Intended direction |
|---|---|---|
| Telegram `@shoppsecrets` (Hebrew) | Official Bot API remains in-app; image send falls back to local upload and then text. | Keep Bot API; improve readiness checks, idempotency, error states, and explicit retry policy. |
| Facebook Page (English) | Playwright browser session performs UI posting. | Retire browser posting; export an approved draft for the assistant/official Meta API. |
| Facebook Group (Hebrew) | Playwright browser session posts separately to group. | Retire browser posting. Export only if the assistant’s approved API permissions and group policy support it; otherwise leave manual/draft-only. |
| Instagram `@ali.e.secrets` (English) | Playwright session posts through the browser; caption uses a “Link in Bio” callout. | Retire browser posting; export approved content to the assistant. |
| YouTube | Source includes Playwright upload helpers and automation despite project context describing log/helper tracking. | Confirm whether YouTube automation is in scope; do not silently expand the Meta queue to YouTube. |
| Shop site via GitHub | Generates and pushes catalog HTML independently of approval. | Keep the shop, but make generated content safe and publish only through an explicit approved sync. |

## 3. Findings by area

#### Architecture agent

**ARCH-01 — Critical — Runtime credentials and browser sessions are stored in the project tree.**  
Severity: critical.  
Evidence: `utils.py` contains a hard-coded translation-provider credential [utils.py#L12-L25](utils.py#L12-L25); tracked runtime credential/session artifacts are at `data/settings.json`, `data/fb_storage_state.json`, and `data/ig_storage_state.json` (exact items; values intentionally omitted).  
Impact: source or repository readers may obtain credentials or reusable sessions.  
Recommended fix: rotate/revoke affected credentials, invalidate sessions, move secrets outside tracked files, and review repository history and shared copies.

**ARCH-02 — High — Scraper configuration and implementation disagree.**  
Severity: high.  
Evidence: cycle forces scraping off and selects from stored products [automation_engine.py#L891-L930](automation_engine.py#L891-L930); the UI/config still exposes the setting [app_main.py#L180-L194](app_main.py#L180-L194).  
Impact: operators can believe scraping is active when it is not; unused paths complicate operational expectations.  
Recommended fix: remove/disable the misleading control or implement it intentionally with bounded, tested behavior.

**ARCH-03 — Medium — Multiple workflows can publish the same product without a shared queue boundary.**  
Severity: medium.  
Evidence: scheduler and manual run both invoke the cycle [app_main.py#L64-L91](app_main.py#L64-L91) [app_main.py#L248-L253](app_main.py#L248-L253); platform selection and post-log recording are separate operations [automation_engine.py#L920-L953](automation_engine.py#L920-L953).  
Impact: overlapping cycles can duplicate work and make status ambiguous.  
Recommended fix: serialize cycles and move post preparation/delivery state into persisted queue records.

**ARCH-04 — Medium — The configured UI, persisted schema, and platform branches have drifted.**  
Severity: medium.  
Evidence: settings UI save body omits `posting_platforms`, while backend model and engine handle platform configuration [static/app.js#L247-L266](static/app.js#L247-L266) [app_main.py#L180-L194](app_main.py#L180-L194) [automation_engine.py#L1000-L1060](automation_engine.py#L1000-L1060).  
Impact: displayed settings can diverge from actual behavior.  
Recommended fix: define one server-owned settings contract and test load/edit/save round trips.

#### Security agent

**SEC-01 — Critical — Hard-coded API credential in source.**  
Severity: critical.  
Evidence: credential declaration and use in `utils.py` [utils.py#L12-L25](utils.py#L12-L25); value intentionally omitted.  
Impact: anyone with source access may use the associated credential/quota if still active.  
Recommended fix: revoke/rotate, replace with protected runtime configuration, and assess/remove historical copies.

**SEC-02 — Critical — Tracked settings and browser-state artifacts contain credential/session material.**  
Severity: critical.  
Evidence: exact tracked items `data/settings.json` (Telegram and GitHub credentials), `data/fb_storage_state.json`, `data/ig_storage_state.json`; profile locations are configured in [config.py#L17-L26](config.py#L17-L26) and used by [session_manager.py#L59-L85](session_manager.py#L59-L85). Values/cookies are not included.  
Impact: repository access can expose bot/API credentials or reusable social sessions.  
Recommended fix: rotate credentials and invalidate sessions; move local state to ignored, access-controlled storage; clean repository history after coordinating with collaborators.

**SEC-03 — Critical — Unauthenticated dashboard control API listens on all interfaces.**  
Severity: critical.  
Evidence: route handlers lack auth controls [app_main.py#L128-L178](app_main.py#L128-L178) [app_main.py#L207-L295](app_main.py#L207-L295) [app_main.py#L393-L430](app_main.py#L393-L430); Uvicorn binds to `0.0.0.0` [app_main.py#L425-L430](app_main.py#L425-L430).  
Impact: a reachable peer may change settings, trigger posting, import files, or clear products/history.  
Recommended fix: bind to loopback by default; require authentication and CSRF protection for remote access; deny by default.

**SEC-04 — Critical — Settings responses can return configured credentials.**  
Severity: critical.  
Evidence: GET masks the Telegram token but otherwise returns settings; POST returns the full updated settings object [app_main.py#L196-L244](app_main.py#L196-L244).  
Impact: network-reachable callers or injected dashboard code may retrieve configured values.  
Recommended fix: use strict allowlisted response DTOs; never serialize secret fields; preserve existing secrets when a masked/blank value is submitted.

**SEC-05 — High — Product-import endpoint accepts arbitrary local paths.**  
Severity: high.  
Evidence: caller-supplied path reaches importer [app_main.py#L393-L416](app_main.py#L393-L416); importer opens supported files from that path [product_importer.py#L35-L47](product_importer.py#L151-L155).  
Impact: combined with the exposed unauthenticated API, a reachable caller can cause the app to read an accessible CSV/XLS/XLSX and import its contents.  
Recommended fix: accept uploads into a dedicated bounded directory, canonicalize and enforce containment, and validate file size, row count, type, and fields.

**SEC-06 — High — Imported titles are rendered as HTML in dashboard and generated shop pages.**  
Severity: high.  
Evidence: imported fields are stored [product_importer.py#L85-L129](product_importer.py#L85-L129); dashboard uses `innerHTML` [static/app.js#L117-L160](static/app.js#L117-L160); shop HTML interpolates product data with partial quote replacement [github_uploader.py#L62-L75](github-uploader.py#L62-L75).  
Impact: malicious imported text can execute markup/script for dashboard or shop viewers.  
Recommended fix: render text with `textContent`/contextual escaping, validate URL schemes separately, and safely escape every generated HTML context.

**SEC-07 — Medium — Diagnostic helpers print token fragments.**  
Severity: medium.  
Evidence: token-fragment output in [test_telegram.py#L15](test_telegram.py#L15) and [find_tg_id.py#L14](find_tg_id.py#L14).  
Impact: local logs or terminal history may retain credential fragments.  
Recommended fix: report only whether a token is configured; never print any portion of it.

**SEC-08 — Medium — Dependency declaration does not cover all imported modules.**  
Severity: medium.  
Evidence: declared packages [requirements.txt#L1-L10](requirements.txt#L1-L10); imports include MoviePy [video_formatter.py#L1-L2](video_formatter.py#L1-L2) and spreadsheet modules [utils.py#L139-L161](utils.py#L139-L161).  
Impact: fresh setup may fail on video formatting or Excel import, or rely on undocumented local state.  
Recommended fix: reconcile direct runtime imports with pinned requirements and a reproducible offline install; do not update dependencies blindly.

#### Reliability agent

**REL-01 — High — Concurrent manual and scheduled cycles can duplicate posts.**  
Severity: high.  
Evidence: manual runs enqueue cycles [app_main.py#L248-L253](app_main.py#L248-L253); selection and posting have no shared claim/lock [automation_engine.py#L917-L949](automation_engine.py#L917-L949).  
Impact: overlapping runs can select the same not-yet-successful product and both deliver it.  
Recommended fix: use a database-backed queue with atomic claiming and a process-wide cycle lock.

**REL-02 — High — Some browser outcomes are recorded successful without confirmation.**  
Severity: high.  
Evidence: Instagram catches a Share failure then returns success [automation_engine.py#L833-L848](automation_engine.py#L833-L848); Facebook may treat dialog closure as success [automation_engine.py#L583-L590](automation_engine.py#L583-L590).  
Impact: false success suppresses retry and corrupts post history.  
Recommended fix: retire these Meta paths per PUB-01; for any retained platform, record `uncertain` unless a verifiable receipt is observed.

**REL-03 — High — Telegram fallback requests can duplicate an ambiguously accepted post.**  
Severity: high.  
Evidence: successive image and text send fallbacks [telegram_poster.py#L116-L172](telegram_poster.py#L116-L172).  
Impact: timeout/response loss after acceptance may cause a later fallback to publish a second post.  
Recommended fix: persist an attempt/idempotency state, distinguish definite rejection from unknown delivery, and require review before retrying uncertain outcomes.

**REL-04 — Medium — Scheduler state and missed runs are not restored.**  
Severity: medium.  
Evidence: in-memory scheduler/job [app_main.py#L64-L91](app_main.py#L64-L91); startup initializes DB but does not restore/start a job [app_main.py#L96-L110](app_main.py#L96-L110); inactive windows are skipped [automation_engine.py#L891-L900](automation_engine.py#L891-L900).  
Impact: restart requires operator action and downtime/inactive windows are not replayed.  
Recommended fix: persist schedule intent and last-run state; on startup, restore safely and define whether missed runs are skipped or queued.

**REL-05 — Medium — Schedule inputs are unbounded and overnight logic is ambiguous.**  
Severity: medium.  
Evidence: settings accept arbitrary hours/day strings [app_main.py#L180-L193](app_main.py#L180-L193); window/day evaluation [automation_engine.py#L852-L883](automation_engine.py#L852-L883).  
Impact: invalid settings can fail a cycle; overnight hours may use the wrong weekday and equal endpoints may act as all-day.  
Recommended fix: validate hour/day/timezone ranges and specify inclusive/exclusive and overnight semantics.

**REL-06 — Medium — Failed attempts have no bounded backoff or retry policy.**  
Severity: medium.  
Evidence: selection prioritizes products without any success [automation_engine.py#L921-L949](automation_engine.py#L921-L949); platform failures are logged without a common attempt cap/backoff [automation_engine.py#L990-L1096](automation_engine.py#L990-L1096).  
Impact: persistent failures can be retried repeatedly, while partially completed products may be delayed.  
Recommended fix: queue per destination with bounded exponential backoff, terminal/manual-review states, and clear retry controls.

**REL-07 — Medium — No application-level backup/restore and incomplete relational constraints are evidenced.**  
Severity: medium.  
Evidence: schema/SQLite setup [db_manager.py#L24-L68](db_manager.py#L24-L68); post-log model lacks declared foreign key/composite uniqueness [db_manager.py#L52-L63](db_manager.py#L52-L63).  
Impact: local corruption/deletion can lose catalog/history; duplicate post records are not prevented by schema. External backups were not inspected.  
Recommended fix: implement a documented SQLite backup/restore path, integrity checks, and appropriate constraints/migrations after preserving existing data.

**REL-08 — Medium — Settings writes can replace recoverable config with defaults after a partial/corrupt write.**  
Severity: medium.  
Evidence: load error fallback and direct write [config.py#L56-L76](config.py#L56-L76).  
Impact: a malformed/partially written settings file can be silently replaced with defaults.  
Recommended fix: validate before save, write to a same-directory temporary file then atomic replace, preserve a last-known-good backup, and report errors.

**REL-09 — Low — Live logs are volatile and capped.**  
Severity: low.  
Evidence: in-memory 200-record handler and logging setup [app_main.py#L31-L60](app_main.py#L31-L60).  
Impact: diagnostic history disappears on restart or after buffer rollover.  
Recommended fix: persist bounded, redacted operational events with retention controls; never log secrets.

#### Content and data agent

**DATA-01 — High — Category and daily-theme organization are absent from the model and selection path.**  
Severity: high.  
Evidence: product schema has no category/theme [db_manager.py#L34-L50](db_manager.py#L34-L50); importer mapping has no category [product_importer.py#L15-L24](product_importer.py#L15-L24); selection is newest eligible product [automation_engine.py#L923-L953](automation_engine.py#L923-L953).  
Impact: the stated “one daily theme, no random mixing” policy cannot be enforced or audited.  
Recommended fix: add a small operator-approved category taxonomy and theme/date selection; leave uncategorized records unqueued pending review.

**DATA-02 — High — Currency is inferred from language instead of preserved product data.**  
Severity: high.  
Evidence: import normalization strips symbols [product_importer.py#L90-L115](product_importer.py#L90-L115); formatter assumes shekels for Hebrew and dollars otherwise [utils.py#L87-L98](utils.py#L87-L98).  
Impact: displayed currency can be wrong even when numeric values look valid.  
Recommended fix: retain source currency/raw price strings at ingestion; do not guess or convert. If currency is unknown, block ready-to-publish and request human verification.

**DATA-03 — Medium — Duplicate product detection differs between scrape and import.**  
Severity: medium.  
Evidence: scraper deduplicates by AliExpress ID [aliexpress_fetcher.py#L104-L127](aliexpress_fetcher.py#L104-L127); import derives IDs from title plus affiliate link [product_importer.py#L120-L137](product_importer.py#L120-L137); DB uniqueness is only on AliExpress ID [db_manager.py#L36-L38](db_manager.py#L36-L38).  
Impact: equivalent products can appear more than once; exact-title matches are not proof that items are duplicates.  
Recommended fix: add a reviewable duplicate candidate report using stable source IDs/link identity; merge only after human confirmation.

**DATA-04 — Medium — Failed image downloads can leave selectable product records.**  
Severity: medium.  
Evidence: download helper returns empty string on failure [utils.py#L208-L221](utils.py#L208-L221); selection filters `NULL` image paths rather than empty strings [automation_engine.py#L928-L931](automation_engine.py#L928-L931).  
Impact: a record without usable media may enter a posting cycle.  
Recommended fix: store explicit image status, validate file existence before queueing, and make missing-media records visible for recovery.

**DATA-05 — Medium — Scraped price parsing and discount derivation can misread source text.**  
Severity: medium.  
Evidence: first numeric match and derived discount logic [aliexpress_fetcher.py#L140-L158](aliexpress-fetcher.py#L140-L158).  
Impact: ranges/markup changes can produce incorrect numeric values or claims. Existing aggregate DB checks do not prove source accuracy.  
Recommended fix: preserve the exact source representation; reject ambiguous ranges and require a person to verify values. Never recalculate/alter affiliate prices or discount claims in exported content.

**DATA-06 — Critical — Image/video assets were removed from the current app workspace.**  
Severity: critical.  
Evidence: `temp_images/` currently contains zero image/video files (workspace check on 2026-12-25); preceding recursive cleanup reported 45,147 matching files removed with zero deletion errors. The app downloads/stores image paths [utils.py#L182-L221](utils.py#L182-L221) and selects local image paths [automation_engine.py#L928-L931](automation_engine.py#L928-L931). No Git-tracked media deletions were found.  
Impact: local product media and runtime/package image assets may be unavailable; image posting and visual verification can fail. The exact count of DB rows whose referenced files are missing was not established.  
Recommended fix: before further posting, restore user assets from a verified backup where available; otherwise reacquire only the specific product media through the existing approved importer. Recheck each path and keep the original product/affiliate data unchanged. Review the virtual environment separately before rebuilding it; do not bulk-delete by extension again.

**DATA-07 — Low — No `tiny.cc` links were found in inspected source or aggregate DB fields.**  
Severity: low/informational observation, not a defect.  
Evidence: source search found no `tiny.cc` literal; aggregate `affiliate_link`/`source_url` query returned zero matches.  
Impact: no dead-short-link issue is evidenced; link liveness was not tested.  
Recommended fix: none unless a later import identifies such links; do not rewrite links during validation.

**DATA-08 — Medium — Current database has many exact-title groups, but no evidence justifies automatic merging.**  
Severity: medium.  
Evidence: read-only aggregate query of `data/app.db` found 1,089 exact-title duplicate groups covering 2,351 rows; no duplicate AliExpress IDs or affiliate-link values were found.  
Impact: browsing may be repetitive, but exact title equality alone can combine variants or separate offers incorrectly.  
Recommended fix: show candidate groups for manual review; never merge, replace, or rewrite URLs/prices based only on title similarity.

#### Publishing agent

**PUB-01 — Critical — Facebook/Instagram browser-based posting must be retired.**  
Severity: critical.  
Evidence: Facebook UI posting [automation_engine.py#L420-L603](automation_engine.py#L420-L603) [automation_engine.py#L633-L700](automation_engine.py#L633-L700); Instagram UI posting [automation_engine.py#L710-L848](automation_engine.py#L710-L848); saved state [session_manager.py#L59-L85](session_manager.py#L59-L85).  
Impact: current method risks account locks and poor reach and has uncertain success detection.  
Recommended fix: disable all Playwright publishing paths for Facebook Page, Group, and Instagram. Do not add stealth/evasion. Export ready drafts for the assistant; retain Telegram Bot API.

**PUB-02 — High — Existing preview is not an approval/export queue.**  
Severity: high.  
Evidence: preview API exposes a few product fields [app_main.py#L376-L390](app_main.py#L376-L390) [db_manager.py#L232-L251](db_manager.py#L232-L251); UI renders only title/image [static/app.js#L145-L160](static/app.js#L145-L160); run action starts automation [app_main.py#L248-L264](app_main.py#L248-L264).  
Impact: operators cannot inspect exact destination captions/links, approve a revision, or export auditable content before posting.  
Recommended fix: implement the SQLite-backed approval/export queue described in section 5; separate drafting, approval, export, and delivery confirmation.

**PUB-03 — High — GitHub shop sync can publish unapproved content and unsafe generated HTML.**  
Severity: high.  
Evidence: sync is invoked after imports/cycles [app_main.py#L393-L412](app_main.py#L393-L412) [automation_engine.py#L1104-L1106](automation_engine.py#L1104-L1106); generated markup interpolates fields [github_uploader.py#L62-L75](github_uploader.py#L62-L75) and API calls lack explicit timeout [github_uploader.py#L104-L128](github_uploader.py#L104-L128).  
Impact: imported products may be published before review and malformed content may break or inject into the shop.  
Recommended fix: retain the shop, escape HTML/validate URL schemes, set bounded timeouts, use least-privilege GitHub credentials, and sync only approved product records after explicit confirmation.

**PUB-04 — Medium — Telegram health check does not verify destination posting readiness.**  
Severity: medium.  
Evidence: test endpoint uses `getMe` [telegram_poster.py#L184-L205](telegram_poster.py#L184-L205); actual send path uses configured destination and fallbacks [telegram_poster.py#L83-L175](telegram_poster.py#L83-L175).  
Impact: token validity may be mistaken for channel permission/readiness.  
Recommended fix: label identity/token check accurately; add an explicit, operator-confirmed destination test with clear result and no silent retries.

**PUB-05 — High — YouTube automation may publish despite the stated “log/helper” scope.**  
Severity: high.  
Evidence: automation calls YouTube uploader and records its result [automation_engine.py#L1058-L1096](automation_engine.py#L1058-L1096); helper selects Public and clicks Done [youtube_poster.py#L75-L118](youtube_poster.py#L75-L118).  
Impact: an unexpected browser workflow can publish publicly and be recorded successful without a durable remote receipt.  
Recommended fix: default to disabling automated YouTube publish until the owner confirms scope; preserve logs/helpers as requested and require a clear approval/receipt path if re-enabled.

**PUB-06 — Medium — Queue/export delivery needs an explicit idempotency and reconciliation boundary.**  
Severity: medium.  
Evidence: `post_log` stores local status but no remote post ID/receipt [db_manager.py#L52-L63](db_manager.py#L52-L63); current preview has no export state [app_main.py#L376-L390](app_main.py#L376-L390).  
Impact: repeated exports or uncertain assistant delivery can become duplicate posts.  
Recommended fix: immutable queue item/revision IDs, deterministic dedupe key, exported timestamp/hash, and a human or trusted assistant confirmation back into `published`/`uncertain` states.

#### UX/dashboard agent

**UX-01 — High — Run Now bypasses review and queues direct publishing.**  
Severity: high.  
Evidence: preview is five-item display [static/index.html#L69-L74](static/index.html#L69-L74); Run Now invokes a cycle [app_main.py#L248-L251](app_main.py#L248-L251) that proceeds to platform calls [automation_engine.py#L995-L1006](automation_engine.py#L995-L1006).  
Impact: no per-post approval checkpoint.  
Recommended fix: replace the action with Prepare Drafts; require explicit destination-specific approval before export or Telegram send.

**UX-02 — Medium — Queue fetch errors are displayed as an empty queue.**  
Severity: medium.  
Evidence: `apiGet()` returns null on error [static/app.js#L42-L49](static/app.js#L42-L49); preview renderer treats null and empty alike [static/app.js#L149-L153](static/app.js#L149-L153).  
Impact: operators may miss API/database failures.  
Recommended fix: distinct loading, empty, error, and retry states.

**UX-03 — Medium — Full Logs tab is empty and failure rows omit useful details.**  
Severity: medium.  
Evidence: empty viewer [static/index.html#L224-L228](static/index.html#L224-L228); polling updates another element [static/app.js#L133-L143](static/app.js#L133-L143); grouped API omits `error_msg` [app_main.py#L147-L171](app_main.py#L147-L171); history uses status icons [static/app.js#L110-L128](static/app.js#L110-L128).  
Impact: operators cannot diagnose failed posts from the dashboard.  
Recommended fix: populate or remove the tab, show safe error detail and next step, and keep logs redacted.

**UX-04 — Medium — API failures can be silent after user actions.**  
Severity: medium.  
Evidence: `apiPost()` returns null on fetch errors [static/app.js#L52-L60](static/app.js#L52-L60); `runNow()` does not inspect the response [static/app.js#L273-L276](static/app.js#L273-L276).  
Impact: users cannot tell whether actions succeeded or failed.  
Recommended fix: check HTTP status/body and show accessible success/failure feedback.

**UX-05 — Medium — Settings controls do not match actual behavior or explain schedule semantics.**  
Severity: medium.  
Evidence: scraping toggle UI [static/index.html#L179-L179](static/index.html#L179-L179) but cycle forces it off [automation_engine.py#L908-L912](automation_engine.py#L908-L912); settings labels lack associations [static/index.html#L127-L150](static/index.html#L127-L150).  
Impact: misleading controls and weaker accessibility.  
Recommended fix: align settings with implemented behavior, connect labels, document timezone/end-hour semantics, and validate numeric ranges.

**UX-06 — Low — Stats and small-screen/accessibility states need clearer semantics.**  
Severity: low.  
Evidence: product-level and post-row metrics use different denominators [db_manager.py#L188-L226](db_manager.py#L188-L226); narrow layout hides overflow [style.css#L28-L32](style.css#L28-L32) and history table has seven columns [static/index.html#L90-L100](static/index.html#L90-L100); tabs are anchors with click-only panel changes [static/index.html#L24-L28](static/index.html#L24-L28) [static/app.js#L9-L24](static/app.js#L9-L24).  
Impact: metrics can be misread and keyboard/mobile users may lose context.  
Recommended fix: define denominators/time windows, add explicit status text, semantic tabs, responsive table/nav treatment, and reduced-motion handling.

## 4. Improvement roadmap

All roadmap work maps to findings above. This is a plan only; none of these implementation tasks were performed during review.

### Phase 1 — Contain safety and secrets first

- **Goal:** Eliminate immediate credential/session exposure and prevent unauthenticated remote control.
- **Tasks:**
  1. Rotate/revoke the source credential and configured Telegram/GitHub credentials; invalidate Facebook/Instagram browser sessions and check whether any credential/session was shared or used elsewhere (SEC-01, SEC-02, ARCH-01).
  2. Remove secret values from tracked settings/source, relocate to ignored access-controlled local config or environment-backed secret storage, and coordinate repository-history cleanup; never paste values into reports (SEC-01, SEC-02).
  3. Bind to `127.0.0.1` by default; if remote access is required, add authentication, CSRF protections, and explicit allowlisting before enabling it (SEC-03).
  4. Return only non-secret allowlisted settings from every response; test with dummy credentials and assert values never appear in JSON, logs, or errors (SEC-04).
  5. Restrict import to bounded uploads or canonical paths under a dedicated import directory; validate size, file type, row count, and fields (SEC-05).
  6. Escape imported/logged text for its rendering context; validate schemes for href/src and generated shop HTML (SEC-06, PUB-03).
  7. Remove token-fragment diagnostics and ensure errors/logging redact secrets (SEC-07, REL-09).
- **Files touched:** `app_main.py`, `config.py`, `utils.py`, `product_importer.py`, `static/app.js`, `github_uploader.py`, `test_telegram.py`, `find_tg_id.py`, `.gitignore`, plus local settings/session storage policy. Git-history cleanup must be coordinated; it is not a routine source edit.
- **Risks:** History rewrite can disrupt collaborators; rotating credentials can temporarily stop integrations; adding auth can lock out dashboard users if recovery is not planned.
- **How to verify:** Unit/API tests with dummy secrets; confirm only loopback binds by default; unauthenticated/CSRF mutation requests denied; path escape and oversized import rejected; inert markup renders as text; redacted logs contain no token fragments; credential and browser-state history review completed without printing values.
- **Effort:** L.

### Phase 2 — Restore media and make stored data/retries safe

- **Goal:** Restore usable product assets and remove duplicate/ambiguous delivery behavior before enabling publication.
- **Tasks:**
  1. Restore `temp_images/` from a verified backup if available; otherwise reacquire only needed media through the existing importer and validate local references. Do not restore or regenerate any affiliate URL, price, discount, or claim (DATA-06, DATA-04).
  2. Add media existence/status checks; missing/empty paths cannot become ready-to-publish (DATA-04).
  3. Add a shared cycle lock and atomically claim per-destination work (REL-01, ARCH-03).
  4. Define delivery state, bounded backoff, uncertain result handling, and idempotent retry behavior, including Telegram ambiguous responses (REL-02, REL-03, REL-06, PUB-06).
  5. Persist scheduler intent/last-run, validate active day/hour/timezone settings, and document missed-run/overnight behavior (REL-04, REL-05, UX-05).
  6. Make settings writes validated and atomic; provide SQLite backup/restore and integrity checks; add appropriate post-log constraints/migrations (REL-07, REL-08).
  7. Reconcile imports with required runtime dependencies using existing pinned requirements; no unreviewed upgrade sweep (SEC-08).
- **Files touched:** `utils.py`, `product_importer.py`, `db_manager.py`, `automation_engine.py`, `telegram_poster.py`, `app_main.py`, `config.py`, `requirements.txt`, and focused tests/backup documentation.
- **Risks:** DB migrations can alter existing records; image reacquisition may not reproduce the exact original file; retries can duplicate if uncertain delivery is treated as failure. Take and verify a SQLite backup first; uncertain delivery must require review.
- **How to verify:** Restore from a copy/backup in tests; inspect path validity; prove two overlapping cycle requests cannot claim the same item; simulate success, rejection, timeout-before-acceptance, and timeout-after-acceptance; test overnight/timezone boundaries; restore a backup into a disposable DB and run integrity checks.
- **Effort:** L.

### Phase 3 — Retire Meta Playwright and add the export/approval queue

- **Goal:** Stop Playwright posting to Facebook and Instagram and hand approved Meta posts to the existing assistant through a deterministic JSON queue.
- **Tasks:**
  1. Disable/remove Facebook Page, Facebook Group, and Instagram Playwright publish routes from automation; remove them from automatic cycles. Do not improve stealth/evasion. Retire/invalidate saved Meta sessions after confirming they are no longer needed (PUB-01, SEC-02).
  2. Add SQLite queue records with immutable item/revision IDs, destination, exact source snapshot, localized captions, approval audit, export hash/time, idempotency key, and delivery state (PUB-02, PUB-06).
  3. Change scheduled/manual runs to prepare drafts only. Dashboard shows exact destination, title, caption, image, price/currency/discount, and affiliate link; operator approves a specific immutable revision before export (PUB-02, UX-01).
  4. Export only approved Meta items as JSON; never rewrite/shorten/normalize the affiliate link. Require the assistant or operator to report delivery confirmation; uncertain results cannot be blindly re-exported (PUB-06).
  5. Preserve Telegram Bot API publishing in-app, with its own destination health/readiness and reviewable retry behavior (PUB-04, REL-03).
  6. Do not include YouTube in this new Meta queue until owner scope is confirmed (PUB-05).
- **Files touched:** `automation_engine.py`, `app_main.py`, `db_manager.py`, `session_manager.py`, `config.py`, `static/index.html`, `static/app.js`, `static/style.css`, `telegram_poster.py`, plus queue schema/API/UI tests.
- **Risks:** Assistant permissions may not include Groups; export/import disagreement can lose status; approval can become stale if content is edited. Bind approval to a revision and default unsupported targets to draft-only.
- **How to verify:** Assert no Facebook/Instagram Playwright path is reachable from a scheduler/manual action; exact link byte-equality from DB snapshot through JSON export; approval invalidated on revision change; duplicate export produces same idempotency key and not a second queue item; assistant confirmation changes only the matching item/revision; Telegram path remains the official Bot API.
- **Effort:** L.

### Phase 4 — Add categories, theme selection, and source-faithful content

- **Goal:** Make the stated organized-niche/daily-theme policy enforceable and avoid misleading product data.
- **Tasks:**
  1. Define and approve a small category taxonomy; add category/theme fields and a daily theme selection view (DATA-01).
  2. Preserve original price strings and source currency on new imports; mark existing records with unknown currency for review rather than guessing; do not recalculate/rewrite saved prices, discount, or claims (DATA-02, DATA-05).
  3. Add a duplicate-candidate report; no automatic merges; preserve source IDs and exact affiliate URLs (DATA-03, DATA-08).
  4. Review caption generation so platform/language variants are explicit, platform-specific, and operator-visible. Do not invent product claims or rewrite affiliate URLs (DATA-02, PUB-02).
- **Files touched:** `db_manager.py`, `product_importer.py`, `aliexpress_fetcher.py`, `automation_engine.py`, `utils.py`, dashboard templates/JS/CSS, and data migration tests.
- **Risks:** Existing rows lack source currency/category; backfilling can introduce invented values. Leave unknown fields unset and require operator review.
- **How to verify:** Migration preserves existing product IDs/links/prices/discount fields byte-for-byte or value-for-value; unknown currency cannot reach ready-to-publish; daily theme filters selection deterministically; duplicate report is advisory only.
- **Effort:** M.

### Phase 5 — Safe shop sync and actionable dashboard states

- **Goal:** Keep the existing shop and dashboard useful while making publication state visible and safe.
- **Tasks:**
  1. Gate shop sync behind an explicit approval/publish action; escape generated HTML and validate URL schemes; add request timeouts and least-privilege GitHub credentials (PUB-03).
  2. Distinguish loading/empty/error states, populate or remove the empty Logs tab, surface safe per-platform error detail and retry guidance (UX-02, UX-03, UX-04).
  3. Align preview with selected destination/content; replace misleading scraping/token messages; clarify settings semantics (ARCH-02, UX-05).
  4. Clarify stat denominators/time windows, add text labels for statuses, semantic keyboard-operable tabs, mobile layouts, labels, and reduced-motion behavior (UX-06).
- **Files touched:** `github_uploader.py`, `app_main.py`, `static/index.html`, `static/app.js`, `static/style.css`, `config.py`, and dashboard/API tests.
- **Risks:** New confirmation steps can make shop updates less immediate; retain a clear preview and explain exactly which approved records will sync.
- **How to verify:** Inert markup cannot execute in dashboard/shop; unsupported URL schemes rejected; timeout/failure leaves explicit state; dashboard shows distinct empty/error states; keyboard/screen-reader/mobile manual checks; stats match documented queries.
- **Effort:** M.

### Phase 6 — Confirm YouTube scope and finish operational readiness

- **Goal:** Resolve the mismatch between documented YouTube tracking and source-level automated publishing, and make deployment behavior supportable.
- **Tasks:**
  1. Keep YouTube posting disabled by default until the owner confirms whether browser upload is intended; if retained, require explicit approval and a verifiable remote receipt (PUB-05, REL-02).
  2. Complete deployment checklist for loopback/auth, secret handling, backups, SQLite integrity, dependency setup, schedule restoration, and recovery procedures (SEC-03, REL-04, REL-07, SEC-08).
  3. Add regression tests for all phases and a manual operator runbook; test only with dummy credentials and a disposable copy of the database.
- **Files touched:** `youtube_poster.py`, `youtube_uploader.py`, `automation_engine.py`, `app_main.py`, `requirements.txt`, tests, README/runbook.
- **Risks:** Video tooling has undeclared dependencies; do not run uploads during verification. Validate with mocks and local fixtures only.
- **How to verify:** Automated tests prove disabled-by-default behavior; mocks assert no external publish call; explicit owner approval required to re-enable; runbook exercises backup/restore and local startup without posting.
- **Effort:** M.

## 5. Export queue specification

The queue is a proposed design, not existing app behavior. One item represents one immutable product revision for one target account. Meta items are exported for the assistant; Telegram stays in-app. `facebook_group` may be exported only if the assistant’s approved permissions support it. Price fields are source snapshots, not values to normalize or recalculate. An unknown source currency or missing local image blocks transition to `ready_to_publish`.

### JSON Schema for one ready-to-publish post

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "AliExpress Affiliate Ready Post",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "schema_version",
    "queue_item_id",
    "revision",
    "created_at",
    "product",
    "destination",
    "captions",
    "scheduled_at",
    "status",
    "approval",
    "dedupe_key"
  ],
  "properties": {
    "schema_version": { "const": 1 },
    "queue_item_id": { "type": "string", "format": "uuid" },
    "revision": { "type": "integer", "minimum": 1 },
    "created_at": { "type": "string", "format": "date-time" },
    "product": {
      "type": "object",
      "additionalProperties": false,
      "required": [
        "product_id",
        "product_code",
        "category",
        "title",
        "prices",
        "discount_percent",
        "affiliate_link",
        "image_path"
      ],
      "properties": {
        "product_id": { "type": "integer", "minimum": 1 },
        "product_code": { "type": ["string", "null"] },
        "category": { "type": "string", "minLength": 1 },
        "title": { "type": "string", "minLength": 1 },
        "prices": {
          "type": "object",
          "additionalProperties": false,
          "required": ["original", "sale", "currency"],
          "properties": {
            "original": { "type": ["string", "null"] },
            "sale": { "type": ["string", "null"] },
            "currency": {
              "type": ["string", "null"],
              "pattern": "^[A-Z]{3}$"
            }
          }
        },
        "discount_percent": { "type": ["number", "null"], "minimum": 0, "maximum": 100 },
        "affiliate_link": { "type": "string", "minLength": 1 },
        "image_path": { "type": "string", "minLength": 1 }
      }
    },
    "destination": {
      "type": "object",
      "additionalProperties": false,
      "required": ["platform", "account_ref", "language"],
      "properties": {
        "platform": {
          "enum": ["facebook_page", "facebook_group", "instagram"]
        },
        "account_ref": { "type": "string", "minLength": 1 },
        "language": { "enum": ["en", "he"] }
      }
    },
    "captions": {
      "type": "object",
      "description": "Snapshot of available channel/language captions; the destination-language entry must exist and be non-empty.",
      "additionalProperties": false,
      "properties": {
        "facebook_page": {
          "type": "object",
          "additionalProperties": false,
          "properties": { "en": { "type": "string" } }
        },
        "facebook_group": {
          "type": "object",
          "additionalProperties": false,
          "properties": { "he": { "type": "string" } }
        },
        "instagram": {
          "type": "object",
          "additionalProperties": false,
          "properties": { "en": { "type": "string" } }
        },
        "telegram": {
          "type": "object",
          "additionalProperties": false,
          "properties": { "he": { "type": "string" } }
        }
      }
    },
    "scheduled_at": { "type": ["string", "null"], "format": "date-time" },
    "status": { "const": "ready_to_publish" },
    "approval": {
      "type": "object",
      "additionalProperties": false,
      "required": ["approved_by", "approved_at", "approved_revision"],
      "properties": {
        "approved_by": { "type": "string", "minLength": 1 },
        "approved_at": { "type": "string", "format": "date-time" },
        "approved_revision": { "type": "integer", "minimum": 1 }
      }
    },
    "dedupe_key": { "type": "string", "minLength": 1 }
  }
}
```

**Additional semantic validation (required alongside the schema):**

- `approval.approved_revision` must equal `revision`; any edit creates a new revision and returns it to `pending_approval`.
- `destination.language` must map to a non-empty caption for that destination. Caption text must be reviewed as content; do not invent product claims.
- `product.affiliate_link` is copied byte-for-byte from the source record. No shortener, rewrite, canonicalization, trimming, or parameter alteration. Tests compare the exported UTF-8 bytes with the stored source string.
- `prices.original`, `prices.sale`, and `discount_percent` are snapshots, not recalculated fields. Preserve exact stored/source values; unknown or ambiguous values block readiness rather than being guessed.
- `image_path` must be a relative path under the approved media root, exist at export time, and not escape the root. Do not embed browser cookies or local absolute paths in export JSON.
- Do not export credentials, tokens, cookies, or local session paths.

### Status lifecycle

```text
draft -> pending_approval -> approved -> ready_to_publish -> exported -> published
                     |           |                 |             |
                     +-> rejected+-> cancelled     +-> failed    +-> uncertain
```

- `draft`: content is being prepared; not exportable.
- `pending_approval`: awaits operator review.
- `approved`: the specific revision is approved but has not yet passed readiness validation.
- `ready_to_publish`: all required fields/media exist, approval matches the revision, and export is allowed.
- `exported`: JSON was written; store export timestamp and content hash in SQLite. This does not mean the external post was published.
- `published`: only after an assistant/operator confirmation tied to this queue item and revision; store remote post ID if available.
- `rejected` / `cancelled`: terminal for this revision; a changed post becomes a new revision.
- `failed`: a definite external rejection/error; retry follows bounded policy.
- `uncertain`: request may have succeeded but no reliable receipt exists; require human reconciliation before retry/export.

### Dedupe rule

Use a deterministic dedupe identity over `(product_code or stable product_id, destination.platform, destination.account_ref)`. Default policy: allow at most one active item per identity (`pending_approval`, `approved`, `ready_to_publish`, `exported`, or `uncertain`) and at most one confirmed publication for that identity in a rolling 30-day window. Failed/rejected/cancelled attempts remain in the audit history; an explicit operator retry creates a new revision/attempt and retains the same product/destination identity. Exporting the same item/revision twice must return the same content hash/idempotency identity and must not create another post. Owner may choose a different repeat window in section 6.

## 6. What not to change

- **Keep Telegram on the official Bot API** inside this app; improve status/idempotency, but do not replace it with browser automation.
- **Keep Python, FastAPI, SQLite, and the existing static dashboard.** The review found no evidence that a framework rewrite is needed.
- **Keep the shop site and GitHub sync capability**, but make sync explicit, escaped, timed out, least-privileged, and approval-aware.
- **Keep the current product/source identifiers and affiliate URLs.** Never regenerate, shorten, normalize, or rewrite URLs. Never invent or silently recalculate prices, discounts, currencies, or product claims.
- **Keep the AliExpress fetcher and CSV/Excel importer as ingestion options** only after securing paths, validating input, preserving source price/currency, and making media status explicit.
- **Keep SQLite product/post history** and migrate additively with a verified backup; do not replace the storage stack.
- **Do not add stealth/evasion to Playwright.** Retire Facebook/Instagram Playwright posting as decided.
- **Do not automatically merge same-title products or auto-correct imported content.** Surface candidates for human review.

## 7. Open questions

1. **Can the assistant’s approved Meta API permissions publish to the Facebook Group as well as the Page and Instagram account?** Recommended default: export Page and Instagram; make Group draft-only until permission/policy support is verified.
2. **Should YouTube browser publishing remain active?** Source code currently performs upload automation, while the project context says dashboard log tracking/helper scripts. Recommended default: disable automated publishing until explicitly confirmed.
3. **What schedule timezone and end-hour convention should the dashboard use?** Recommended default: a single explicit configured IANA timezone; end time exclusive; missed runs are skipped unless the owner elects a queued catch-up.
4. **Is a 30-day per-product/per-destination duplicate window acceptable?** Recommended default: 30 days, one active queue item at a time, with an explicit override/audit record for intentional repeats.
5. **What category taxonomy and daily theme calendar should be used?** Recommended default: a small owner-approved category list; uncategorized products remain out of the publish queue.
6. **Where should missing product media be recovered from?** Recommended default: verified backup first, then reacquire through the existing approved importer; do not alter product IDs, affiliate links, price, or discount data.
7. **Does the dashboard need remote-LAN access?** Recommended default: no, bind to loopback; add authenticated remote access only if explicitly required.
8. **Should Telegram posts require the same approval queue as Meta exports?** Recommended default: preserve scheduled Bot API behavior only after the safety/reliability phases; show a preview and configurable operator approval before send if channel risk warrants it.

## 8. Acceptance checklist

### Phase 1 — Safety and secrets
- [ ] Exposed source/config credentials rotated or revoked; browser sessions invalidated.
- [ ] No credential values or browser-state files are tracked or present in reviewed Git history/shared clones; verification output is redacted.
- [ ] Dashboard binds to loopback by default; remote access requires authentication and CSRF defense.
- [ ] Settings responses contain only allowlisted non-secret fields.
- [ ] Import accepts only bounded uploads or paths contained under its dedicated directory.
- [ ] Imported content renders as text; generated HTML escapes all contexts and rejects unsafe URL schemes.
- [ ] No helper, log, API response, or error prints token values or fragments.

### Phase 2 — Media and reliability
- [ ] Product images needed by existing records are restored/reacquired and checked; missing paths cannot enter a ready queue.
- [ ] Concurrent manual/scheduled cycles cannot claim the same destination item.
- [ ] Unknown delivery is represented as `uncertain`; no blind retries after ambiguous success.
- [ ] Scheduler settings validate timezone, day, hour, overnight, and missed-run rules.
- [ ] Settings save atomically; SQLite backup restores successfully and passes integrity check.
- [ ] Requirements install reproducibly from the declared pinned set in an isolated offline verification environment.

### Phase 3 — Meta export queue
- [ ] Facebook Page, Facebook Group, and Instagram Playwright publish paths are disabled; no stealth/evasion logic is added.
- [ ] Draft preparation does not publish; approval is required for the exact revision.
- [ ] Export matches the JSON Schema and excludes secrets, cookies, and absolute local paths.
- [ ] Affiliate link bytes and stored price/discount values are unchanged from source snapshots.
- [ ] Re-export is idempotent; status only becomes `published` after confirmation.
- [ ] Telegram Bot API remains available and is tested with dummy/local mocks.

### Phase 4 — Content and categories
- [ ] Category/theme are required before a product is eligible for the matching daily theme.
- [ ] Currency is source-backed; unknown currency/ambiguous prices block readiness.
- [ ] Duplicate candidates are review-only; no automatic merge or URL rewriting occurs.
- [ ] Platform/language captions are visible and approved before export/send.

### Phase 5 — Shop/dashboard UX
- [ ] GitHub shop sync requires explicit approval and uses escaped content, URL validation, bounded timeouts, and least-privilege credentials.
- [ ] Dashboard distinguishes loading, empty, error, success, failure, and uncertain states.
- [ ] Logs and post failures show actionable, redacted details.
- [ ] Controls match backend behavior; labels, keyboard navigation, status text, reduced motion, and mobile layouts are verified.
- [ ] Statistics show documented denominator/time window and reconcile with database queries.

### Phase 6 — YouTube and operations
- [ ] YouTube automation remains disabled unless explicitly approved; no live upload is used for testing.
- [ ] Startup, recovery, backup/restore, schedule restoration, and credential rotation procedures are documented.
- [ ] Regression tests cover the reviewed security, concurrency, data-integrity, queue lifecycle, and export invariants.
- [ ] No phase is considered complete based only on a successful UI click; persisted state and expected database/API result are verified.
