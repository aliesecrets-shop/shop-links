# Ali Secrets Autopilot

Local-first affiliate publishing for the AliExpress shop. Import an affiliate feed, review curated picks, generate and validate site pages, then prepare or send channel posts. The dashboard defaults to dry-run and binds to `127.0.0.1`.

## Start

1. Run `setup.bat` once to create the virtual environment and install dependencies.
2. Run `start.bat` and open <http://127.0.0.1:8000>.
3. Upload an AliExpress `.xls`, `.xlsx`, or `.csv` feed on the Feed tab.
4. Review picks and generated previews before enabling any live publishing.

The **Run now** action processes the current workflow. In dry-run, site output stays in the local preview and channel delivery is simulated. Turning off dry-run is an explicit live action: approved site pages can be pushed to the configured GitHub repository and due posts may be sent using configured channel credentials. Keep the dashboard open only on the local computer.

## Channels

Supported API integrations are Telegram, Facebook Page, Instagram Graph API, Bluesky, and Mastodon. Facebook Groups are prepared as manual posts. Channel credentials are write-only in the dashboard. On Windows, the Telegram bot token is stored in Windows Credential Manager for the current Windows user; other secrets remain in local runtime storage. Do not commit credentials or runtime data.

The first Autopilot read migrates an existing Telegram token from local settings into Credential Manager and removes its plaintext copies. Run `setup.bat` to install the required `keyring` dependency. The token is available only to the Windows account that saved it.

## Safety and publishing

- The `data/`, browser profiles, feed inbox, generated previews, database files, and virtual environment are local runtime state. `.gitignore` prevents new untracked runtime files from being added, but **does not remove files already tracked by Git**.
- This repository has previously tracked dashboard databases and browser-session/profile files. Treat those as exposed; do not push current local data/profile changes. Untracking them and removing any sensitive history requires a deliberate repository cleanup and credential/session rotation.
- GitHub Pages deploys an explicit allowlist: the approved root `index.html` and `logo.png`, plus Autopilot's generated `picks/`, `he/`, `c/`, `all/`, `img/`, `feed.xml`, `sitemap.xml`, and `robots.txt`. Dashboard code and runtime data are not included. The legacy uploader is disabled because it could overwrite the curated shop page. Use Autopilot's validated site-first publisher instead.
- No live post, GitHub push, or credential rotation is performed by setup or startup.

## Development notes

- Python dependencies are listed in `requirements.txt`; spreadsheet import requires `openpyxl` and `xlrd`, and image generation uses Pillow.
- The legacy dashboard and browser-based posting code remain in the repository for reference, but `start.bat` launches the new Autopilot. Do not start the legacy app for posting.
- The autopilot API is local-only and requires its custom header for state-changing requests. Do not expose it through a tunnel or bind it to a public interface.
