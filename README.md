# Wissam Cascade — phone app

Installable web app. Scans Binance USDT spot pairs on 15m, 1h, 4h and 1d,
and shows the cascades (a convergence on one timeframe plus an EMA cross on the one above).

## Put it online (needed once)

A phone can only install an app served over HTTPS, so these files must sit on a web address.
GitHub Pages is free and takes a few minutes:

1. github.com → New repository → name it `wissam` → Public → Create
2. Add file → Upload files → drag in every file from this folder → Commit
3. Settings → Pages → Source: `Deploy from a branch` → Branch: `main` / `(root)` → Save
4. Wait a minute, then open `https://<your-username>.github.io/wissam/`

## Install on the phone

Open that address in Chrome → menu (⋮) → **Install app** (or *Add to Home screen*).
It then opens full screen with its own icon, no browser bars.

## Auto scanning

Tick **Auto every 15m**. The app rescans on each 15-minute candle close and pushes
new cascades to Telegram.

Android freezes web apps that are not on screen, so this runs while the app is open.
For alerts that arrive with the app closed, run the Python scanner on a server
(GitHub Actions works and is free) and let Telegram do the notifying.

## Files

- `index.html` — the whole app
- `manifest.json` — name, icon, full-screen behaviour
- `sw.js` — caches the app shell so it opens offline; never caches prices
- `icon-*.png` — launcher icons

## Alerts on time (every 15 minutes)

GitHub's own `schedule:` trigger is best effort: in December 2026 it ran the scan
only every 3 to 9 hours. With `golook=2`, a GO older than two 15m candles is never
sent, so most signals were lost, not just late.

The fix is an outside clock that starts the scan through the GitHub API at each
15m candle close. The funnel then starts by itself after every scan (`workflow_run`).
The `schedule:` lines stay as a backup.

1. **Token.** github.com → Settings → Developer settings → Personal access tokens →
   Fine-grained tokens → Generate. Repository access: *Only select repositories* →
   `wissam`. Permissions → Repository → **Actions: Read and write** (nothing else).
   Copy the token.
2. **Clock.** Free account on cron-job.org → Create cronjob:
   - URL: `https://api.github.com/repos/b3abderrahmane-lgtm/wissam/actions/workflows/scan.yml/dispatches`
   - Schedule: every 15 minutes (minutes 0, 15, 30, 45)
   - Advanced → Request method: `POST`
   - Headers: `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`,
     `X-GitHub-Api-Version: 2022-11-28`
   - Request body: `{"ref":"main"}`
3. **Check.** GitHub answers `204 No Content`; a "Wissam Cascade" run, then a
   "Wissam Funnel" run, appear in the Actions tab within a minute.

The token only lets its holder start, cancel or delete Actions runs of this
repository; it cannot change code or read secrets. When it expires, make a new one
and paste it into the cron job.
