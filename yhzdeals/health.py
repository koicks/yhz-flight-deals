"""Health alerts: push to the ntfy phone channel when the daily scan breaks.

    python -m yhzdeals.health                 # check the site data (run on its own schedule)
    python -m yhzdeals.health --scan-failed   # called by the scan workflow when a step fails

Uses no SerpApi searches. Quietly does nothing if the NTFY_TOPIC secret is missing.
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .alerts import NTFY_SERVER

ROOT = Path(__file__).resolve().parent.parent
STALE_AFTER = timedelta(days=2)


def problems(site: dict, now: datetime) -> list[str]:
    out = []
    try:
        updated = datetime.fromisoformat(site["updated"])
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        if now - updated > STALE_AFTER:
            out.append(f"The site hasn't updated since {updated:%b %d}. The daily scan may have stopped.")
    except (KeyError, ValueError, TypeError):
        out.append("The site's deal data is missing its update time.")
    errs = site.get("errors") or []
    if errs:
        first = str(errs[0])[:160]
        out.append(f"The last scan hit {len(errs)} error(s), e.g. {first}")
    return out


def push(title: str, message: str, click: str = "") -> bool:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        print("NTFY_TOPIC secret missing; not sending a health alert.")
        return False
    body = {"topic": topic, "title": title, "message": message, "tags": ["warning"], "priority": 4}
    if click:
        body["click"] = click
    req = urllib.request.Request(NTFY_SERVER, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        r.read()
    print("Sent health alert.")  # never print the topic: logs are public
    return True


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan-failed", action="store_true")
    args = ap.parse_args(argv)
    run_url = os.environ.get("RUN_URL", "")
    if args.scan_failed:
        push("YHZ Deals: daily scan failed",
             "Today's scan didn't finish, so the site may show old deals. Tap to see what went wrong.", run_url)
        return 0
    try:
        site = json.loads((ROOT / "docs" / "data" / "deals.json").read_text())
    except (OSError, ValueError):
        site = {}
    found = problems(site, datetime.now(timezone.utc))
    if found:
        print("\n".join(found))
        push("YHZ Deals: something needs a look", "\n".join(found),
             "https://github.com/koicks/yhz-flight-deals/actions")
    else:
        print("All good.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
