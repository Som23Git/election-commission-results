#!/usr/bin/env python3
"""
ECI Tamil Nadu Assembly Election 2026 — Live Scraper
Polls all 12 paginated trend pages every 2 minutes and writes a single
data.json that the dashboard reads.

results.eci.gov.in is fronted by Akamai; plain urllib/requests often get HTTP 403.
Install dependencies (includes TLS impersonation via curl-cffi):

    pip install -r requirements.txt

Run:
    python3 scraper.py
Stop with Ctrl+C.
"""

import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup

BASE = "https://results.eci.gov.in/ResultAcGenMay2026/statewiseS22{}.htm"
INDEX_URL = "https://results.eci.gov.in/ResultAcGenMay2026/statewiseS221.htm"
PAGES = list(range(1, 13))
INTERVAL_SECONDS = 120  # 2 minutes
OUTPUT_FILE = Path(__file__).parent / "data.json"
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


def _fetch_curl_cffi(url: str, timeout: int) -> str:
    """Use libcurl + Chrome JA3/TLS impersonation (bypasses Akamai 403 on urllib)."""
    from curl_cffi import requests as cf_requests

    last_err: str | None = None
    for impersonate in ("chrome131", "chrome124", "chrome120", "safari17_0"):
        try:
            r = cf_requests.get(
                url,
                impersonate=impersonate,
                timeout=timeout,
                headers={"Accept-Language": "en-IN,en;q=0.9"},
            )
            if r.status_code == 200:
                return r.text
            last_err = f"HTTP {r.status_code} ({impersonate})"
        except Exception as e:
            last_err = f"{e} ({impersonate})"
            continue
    raise OSError(last_err or "curl_cffi: all impersonate profiles failed")


def _fetch_urllib(url: str, timeout: int) -> str:
    """Fallback only; often blocked with 403 by Akamai."""
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-IN,en;q=0.9",
        "Referer": INDEX_URL,
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin",
        "Sec-Fetch-User": "?1",
        "Upgrade-Insecure-Requests": "1",
    }
    req = Request(url, headers=headers)
    try:
        with urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", errors="replace")
    except HTTPError as e:
        if e.code == 403:
            raise URLError(
                "HTTP Error 403: Forbidden — ECI uses Akamai bot checks. "
                "Install curl-cffi: pip install curl-cffi"
            ) from e
        raise


def fetch(url: str, timeout: int = 30) -> str:
    """Fetch HTML; prefers curl-cffi so Akamai accepts the TLS fingerprint."""
    try:
        return _fetch_curl_cffi(url, timeout)
    except ImportError:
        return _fetch_urllib(url, timeout)


def clean_text(s: str) -> str:
    return re.sub(r"\s+", " ", s or "").strip()


def parse_page(html: str) -> tuple[list[dict], str | None]:
    """
    Parse one ECI page. The structure: a single big table where each
    constituency row has 9 cells. The 4th and 6th cells contain nested
    tables for leading/trailing party blocks; we extract just the party
    name (the first non-empty link/cell text inside the nested table).
    Returns (rows, last_updated_string).
    """
    soup = BeautifulSoup(html, "html.parser")

    # Status updated timestamp lives in a footer-ish line: "Last Updated at HH:MM ... On DD/MM/YYYY"
    last_updated = None
    text = soup.get_text(" ", strip=True)
    m = re.search(r"Last Updated at\s+([0-9: APM]+?)\s+On\s+(\d{2}/\d{2}/\d{4})", text)
    if m:
        last_updated = f"{m.group(1).strip()} on {m.group(2)}"

    # ECI wraps the grid in <thead> + <tbody>. The first <tr> is a status line (colspan th),
    # so table.find("tr") never contained "Constituency" — look for a <th> label instead.
    target_table = None
    for table in soup.find_all("table"):
        for th in table.find_all("th"):
            if "constituency" in clean_text(th.get_text(" ")).lower():
                target_table = table
                break
        if target_table:
            break
    if target_table is None:
        return [], last_updated

    tbody = target_table.find("tbody")
    row_iter = (
        tbody.find_all("tr", recursive=False)
        if tbody
        else target_table.find_all("tr", recursive=False)
    )

    rows: list[dict] = []
    for tr in row_iter:
        # Data rows only: direct <td> cells (skip header rows that use <th>).
        tds = tr.find_all("td", recursive=False)
        if len(tds) < 9:
            continue

        constituency = clean_text(tds[0].get_text(" "))
        const_no = clean_text(tds[1].get_text(" "))
        # Skip header / empty separator rows
        if not constituency or constituency.lower() == "constituency":
            continue
        if not const_no.isdigit():
            continue

        leading_candidate = clean_text(tds[2].get_text(" "))
        leading_party = extract_party(tds[3])
        trailing_candidate = clean_text(tds[4].get_text(" "))
        trailing_party = extract_party(tds[5])
        margin_raw = clean_text(tds[6].get_text(" "))
        round_raw = clean_text(tds[7].get_text(" "))
        status = clean_text(tds[8].get_text(" "))

        margin = None
        if margin_raw and margin_raw != "-":
            try:
                margin = int(re.sub(r"[^\d]", "", margin_raw))
            except ValueError:
                margin = None

        rows.append(
            {
                "constituency": constituency,
                "const_no": int(const_no),
                "leading_candidate": leading_candidate or None,
                "leading_party": leading_party,
                "trailing_candidate": trailing_candidate or None,
                "trailing_party": trailing_party,
                "margin": margin,
                "round": round_raw if round_raw and round_raw != "-" else None,
                "status": status,
            }
        )

    return rows, last_updated


def extract_party(td) -> str | None:
    """
    The party cell looks like a nested table where the party name is the
    first meaningful piece of text (before "Party Wise State Trends").
    """
    if td is None:
        return None
    # Get full text, then take everything before the trends boilerplate.
    raw = td.get_text(" ", strip=True)
    if not raw:
        return None
    # Strip the trends suffix that always follows.
    raw = re.split(r"i?\s*Party Wise State Trends", raw, maxsplit=1)[0]
    raw = clean_text(raw)
    return raw or None


def aggregate(all_rows: list[dict]) -> dict:
    """Compute party-wise leading/won/trailing counts and ranked margins."""
    party_stats: dict[str, dict[str, int]] = {}
    for r in all_rows:
        lp = r["leading_party"]
        tp = r["trailing_party"]
        status = (r["status"] or "").lower()
        is_won = "won" in status or "result declared" in status
        if lp:
            party_stats.setdefault(lp, {"leading": 0, "won": 0, "trailing": 0})
            if is_won:
                party_stats[lp]["won"] += 1
            else:
                party_stats[lp]["leading"] += 1
        if tp:
            party_stats.setdefault(tp, {"leading": 0, "won": 0, "trailing": 0})
            party_stats[tp]["trailing"] += 1

    # Top 20 margins
    ranked = [r for r in all_rows if r["margin"] is not None]
    ranked.sort(key=lambda x: x["margin"], reverse=True)

    return {
        "party_stats": [
            {"party": k, **v} for k, v in sorted(
                party_stats.items(),
                key=lambda kv: (kv[1]["won"] + kv[1]["leading"]),
                reverse=True,
            )
        ],
        "top_margins": ranked[:20],
    }


def scrape_once() -> dict:
    """Scrape all 12 pages and return a dashboard-ready payload."""
    deduped: dict[int, dict] = {}  # const_no -> row (later pages overwrite)
    page_status = []
    for p in PAGES:
        url = BASE.format(p)
        try:
            html = fetch(url)
            rows, last_updated = parse_page(html)
            for r in rows:
                deduped[r["const_no"]] = r
            page_status.append({"page": p, "rows": len(rows), "last_updated": last_updated, "ok": True})
            print(f"  page {p:>2}: {len(rows):>3} rows  (eci updated: {last_updated})")
        except (URLError, TimeoutError, Exception) as e:
            page_status.append({"page": p, "rows": 0, "last_updated": None, "ok": False, "error": str(e)})
            print(f"  page {p:>2}: FAILED — {e}")
        time.sleep(0.5)  # gentle pacing between pages

    all_rows = sorted(deduped.values(), key=lambda r: r["const_no"])
    agg = aggregate(all_rows)

    return {
        "scraped_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scraped_at_local": datetime.now().astimezone().isoformat(timespec="seconds"),
        "total_constituencies": 234,
        "rows_with_data": len(all_rows),
        "rows_with_margin": sum(1 for r in all_rows if r["margin"] is not None),
        "page_status": page_status,
        "rows": all_rows,
        **agg,
    }


def write_atomic(path: Path, payload: dict) -> None:
    """Write JSON atomically so the dashboard never reads a partial file."""
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def main() -> int:
    print(f"ECI scraper → {OUTPUT_FILE}")
    print(f"Polling every {INTERVAL_SECONDS}s. Ctrl+C to stop.\n")
    try:
        import curl_cffi  # noqa: F401
    except ImportError:
        print(
            "Note: curl-cffi is not installed. urllib fallback often gets HTTP 403 from ECI.\n"
            "      Run: pip install curl-cffi\n"
        )
    while True:
        started = time.time()
        print(f"[{datetime.now().strftime('%H:%M:%S')}] scraping…")
        try:
            payload = scrape_once()
            write_atomic(OUTPUT_FILE, payload)
            print(
                f"  ✓ wrote {payload['rows_with_data']} constituencies "
                f"({payload['rows_with_margin']} with margins)\n"
            )
        except Exception as e:
            print(f"  ✗ scrape failed entirely: {e}\n")

        elapsed = time.time() - started
        sleep_for = max(5, INTERVAL_SECONDS - elapsed)
        try:
            time.sleep(sleep_for)
        except KeyboardInterrupt:
            print("\nbye.")
            return 0


if __name__ == "__main__":
    sys.exit(main())
