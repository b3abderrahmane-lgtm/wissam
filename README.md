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

GitHub's own `schedule:` trigger is best effort: about once an hour in November
2026, and only 1 to 6 times a day since December. With `golook=2`, a GO older than
two 15m candles is never sent, so most signals were lost, not just late.

`Wissam Clock` (`.github/workflows/clock.yml`) fixes this inside GitHub, with no
outside service and no token to make:

- one job stays awake and, 5 seconds after each 15m close (00, 15, 30, 45 UTC),
  starts `Wissam Cascade` and `Wissam Funnel`;
- at the 5m closes in between (05, 10, 20, 25, … UTC) it starts `Wissam Cascade`
  in `ok` mode, which only checks the OK on 5m for the coins waiting after a GO
  (and the SIR on 15m for the coins waiting after an OK),
  so an OK reaches Telegram within about a minute of its 5m candle closing;
- after 5 h 30 it starts the next clock and stops, before GitHub's 6-hour limit;
- an hourly `schedule:` restarts the chain if it ever breaks.

Start it once from Actions → Wissam Clock → Run workflow. To stop it, disable the
Wissam Clock workflow in the Actions tab (… → Disable workflow).

The clock keeps one GitHub runner busy all day. The repository is public, so this
costs nothing, but GitHub's terms frown on heavy use of runners for work outside
building the project; if GitHub ever objects, disable the clock.
