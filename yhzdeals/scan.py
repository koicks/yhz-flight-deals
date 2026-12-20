"""Daily scan: search fares out of YHZ, update history, write the deals page data.

Usage:
    python -m yhzdeals.scan              # real run (needs SERPAPI_KEY)
    python -m yhzdeals.scan --dry-run    # show which searches would run, spend nothing
    python -m yhzdeals.scan --rebuild    # recompute deals from saved data, no searches
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

from . import deals as D
from . import serpapi

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SITE_DATA = ROOT / "docs" / "data"


def load_json(path: Path, default):
    if path.exists():
        return json.loads(path.read_text())
    return default


def save_json(path: Path, obj, indent=1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=indent, ensure_ascii=False) + "\n")


def rotate_month(today: date) -> int:
    """Cycle through the next 6 calendar months, one per day."""
    offset = today.toordinal() % 6
    return (today.month - 1 + offset) % 12 + 1


def explore_params(search: dict, cfg: dict, today: date) -> dict:
    month = search.get("month", 0)
    if month == "rotate":
        month = rotate_month(today)
    return {
        "engine": "google_travel_explore",
        "departure_id": cfg["origin"],
        "currency": cfg["currency"],
        "gl": cfg["gl"],
        "hl": cfg["hl"],
        "travel_duration": search.get("travel_duration", 2),
        "month": month,
        "interest": search.get("interest"),
        "arrival_area_id": search.get("arrival_area_id"),
        "stops": search.get("stops"),
    }


def flights_params(f: dict, cfg: dict) -> dict:
    return {
        "engine": "google_flights",
        "departure_id": cfg["origin"],
        "arrival_id": f["dest"],
        "outbound_date": f["depart"],
        "return_date": f["return"],
        "type": 1,
        "currency": cfg["currency"],
        "gl": cfg["gl"],
        "hl": cfg["hl"],
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--today", help="override date (YYYY-MM-DD), for testing")
    ap.add_argument("--checks-only", type=int, metavar="N",
                    help="skip the explore searches; spend N searches on Google price checks "
                         "for today's fares (to learn usual prices faster)")
    args = ap.parse_args(argv)

    cfg = load_json(ROOT / "config.json", None)
    today = date.fromisoformat(args.today) if args.today else date.today()
    history = load_json(DATA / "history.json", {"routes": {}})
    insights = load_json(DATA / "insights.json", {})
    usage = load_json(DATA / "usage.json", {})
    month_key = today.strftime("%Y-%m")
    used = usage.get(month_key, 0)

    per_run = args.checks_only if args.checks_only else cfg["max_searches_per_run"]
    budget = min(per_run, cfg["monthly_search_cap"] - used)
    searches = [(s, explore_params(s, cfg, today)) for s in cfg["explore_searches"]]

    if args.dry_run:
        print(f"Searches used this month: {used}/{cfg['monthly_search_cap']}; budget this run: {budget}")
        for s, p in searches:
            print(" explore:", s["label"], {k: v for k, v in p.items() if v is not None})
        print(f" + up to {cfg['price_checks_per_run']} google_flights price check(s)")
        return 0

    fares: list[dict] = []
    errors: list[str] = []
    if not args.rebuild:
        if budget <= 0:
            print("Monthly search cap reached; rebuilding from saved data only.")
        else:
            key = serpapi.get_api_key()
            if args.checks_only:
                searches = []
                fares = load_json(DATA / "latest.json", [])
            for s, p in searches:
                if budget <= cfg["price_checks_per_run"] and fares:
                    break  # keep room for price checks
                if budget <= 0:
                    break
                try:
                    data = serpapi.search(p, key)
                    budget -= 1
                    used += 1
                    got = D.parse_explore(data, s, cfg)
                    print(f"{s['label']}: {len(got)} destinations")
                    fares.extend(got)
                except serpapi.SerpApiError as e:
                    budget -= 1
                    used += 1
                    errors.append(f"{s['label']}: {e}")
                    print("ERROR", s["label"], e, file=sys.stderr)

            if not args.checks_only:
                fares = D.cheapest_per_route(fares)
                D.update_history(history, fares, today, cfg["keep_history_days"])

            n_checks = budget if args.checks_only else min(cfg["price_checks_per_run"], budget)
            for f in D.pick_price_checks(fares, insights, today, n_checks):
                try:
                    data = serpapi.search(flights_params(f, cfg), key)
                    used += 1
                    ins = D.parse_price_insights(data)
                    if ins:
                        ins.update(checked=today.isoformat(), depart=f["depart"], **{"return": f["return"]})
                        insights[f["key"]] = ins
                        print(f"Price check {f['key']}: {ins}")
                except serpapi.SerpApiError as e:
                    used += 1
                    errors.append(f"price check {f['key']}: {e}")
                    print("ERROR price check", f["key"], e, file=sys.stderr)

            usage[month_key] = used
            save_json(DATA / "history.json", history)
            save_json(DATA / "insights.json", insights)
            save_json(DATA / "usage.json", usage)
            if fares:
                save_json(DATA / "latest.json", fares)

    if not fares:
        fares = load_json(DATA / "latest.json", [])

    evaluated = D.evaluate(fares, history, insights, today, cfg["deal_rules"])
    page = {
        "origin": cfg["origin"],
        "currency": cfg["currency"],
        "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "scan_date": today.isoformat(),
        "searches_used_this_month": used,
        "search_cap": cfg["monthly_search_cap"],
        "routes_tracked": len(history.get("routes", {})),
        "errors": errors,
        "fares": evaluated,
    }
    save_json(SITE_DATA / "deals.json", page, indent=None)
    n_deals = sum(f["deal"] for f in evaluated)
    print(f"Wrote {len(evaluated)} fares ({n_deals} deals). Searches used in {month_key}: {used}")
    return 1 if errors and not fares else 0


if __name__ == "__main__":
    sys.exit(main())
