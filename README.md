# TN 2026 — Live Trends Dashboard

A small Python scraper + local HTML dashboard that polls all 12 ECI result pages
for the Tamil Nadu Assembly Election (May 2026) every 2 minutes and renders a
live, refreshing dashboard.

## What's in here

```
eci-dashboard/
├── scraper.py       # polls ECI every 2 min, writes data.json
├── dashboard.html   # auto-refreshing dashboard (reads data.json every 30s)
├── run.py           # convenience launcher (scraper + local server + browser)
└── data.json        # generated; the scraper writes this
```

## One-time setup (macOS)

```bash
cd ~/Downloads/eci-dashboard          # or wherever you put it
python3 -m pip install beautifulsoup4
```

That's the only dependency — everything else is stdlib.

## Run it

The simplest path:

```bash
python3 run.py
```

This starts the scraper, serves the dashboard at `http://localhost:8765/dashboard.html`,
and opens your browser. The scraper logs each page's row count to the terminal.
Press `Ctrl+C` to stop both.

### If you want them separate

In one terminal, run the scraper:
```bash
python3 scraper.py
```

In another, serve the directory:
```bash
python3 -m http.server 8765
```

Then open `http://localhost:8765/dashboard.html`. (You can't open the HTML
directly with `file://` — the browser blocks `fetch('data.json')` on local
files.)

## What you'll see

- **Top margins** — top 10 leading candidates by vote margin
- **Party standings** — won / leading / trailing counts as stacked bars
- **All constituencies** — sortable, searchable, party-filterable table

The dashboard polls `data.json` from disk every 30 seconds, so you'll see new
numbers within ~30s of each scrape completing. The scraper itself runs every
2 minutes (configurable: `INTERVAL_SECONDS` in `scraper.py`).

## Notes on ECI's data

- The 12 pages are paginated alphabetically by constituency name.
- ECI's CDN occasionally serves stale cached versions of individual pages —
  you'll see different "last updated" timestamps per page in the scraper logs.
  That's a cache quirk on their end, not a bug here.
- Margins on early rounds can flip dramatically as later rounds count postal
  ballots and stronghold areas — treat anything before round 10 as directional.
- Some constituencies appear on more than one page during pagination changes.
  The scraper de-dupes by constituency number, so the latest read wins.

## Tweaks

- Change polling interval: edit `INTERVAL_SECONDS` in `scraper.py`.
- Change dashboard refresh: edit the `setInterval(tick, 30_000)` in
  `dashboard.html`.
- Add more party short-codes / colors: extend `PARTY_COLORS` and `PARTY_SHORT`
  at the top of the `<script>` block in `dashboard.html`.
- Move to a different election: change the `BASE` URL template in `scraper.py`.
  The parser is generic to ECI's "trends and results" page layout.
