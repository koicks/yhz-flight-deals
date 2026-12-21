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
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import alerts as A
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


def plan_period_key(today: date, renewal_day: int) -> str:
    """Local search count key for the SerpApi plan period (which renews on
    `renewal_day` of each month, not on the 1st): the month the period started in."""
    if today.day >= renewal_day:
        return today.strftime("%Y-%m")
    prev = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
    return prev.strftime("%Y-%m")


def paced_budget(acct: dict, today: date, per_run: int) -> tuple[int, str]:
    """How many searches this run may use, so the plan never runs out before it renews.

    Spreads the searches left evenly over the days until renewal (one run a day).
    """
    left = acct.get("total_searches_left")
    if left is None:
        left = acct.get("plan_searches_left")
    if left is None:
        return per_run, "account info missing; using normal budget"
    renew = acct.get("plan_renewal_date")
    try:
        renew_d = date.fromisoformat(str(renew)[:10])
    except ValueError:
        # No renewal date: assume the calendar month.
        nxt = date(today.year + (today.month == 12), today.month % 12 + 1, 1)
        renew_d = nxt
    days = max((renew_d - today).days, 1)
    budget = max(0, min(per_run, left // days))
    return budget, f"{left} searches left, {days} day(s) until renewal on {renew_d}"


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
    ap.add_argument("--dates-only", type=int, metavar="N",
                    help="skip explore searches and price checks; fetch date grids for up to N current deals")
    args = ap.parse_args(argv)
    if args.dates_only:
        args.checks_only = 0

    cfg = load_json(ROOT / "config.json", None)
    today = date.fromisoformat(args.today) if args.today else date.today()
    history = load_json(DATA / "history.json", {"routes": {}})
    insights = load_json(DATA / "insights.json", {})
    dates = load_json(DATA / "dates.json", {})
    usage = load_json(DATA / "usage.json", {})
    # Counted per SerpApi plan period (renews on the 20th), so the backup cap
    # matches the real quota if the account check ever fails.
    month_key = plan_period_key(today, cfg.get("plan_renewal_day", 1))
    used = usage.get(month_key, 0)

    per_run = args.dates_only or args.checks_only or cfg["max_searches_per_run"]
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
    old_page = load_json(SITE_DATA / "deals.json", {})
    used_before = used
    if not args.rebuild:
        if budget <= 0:
            print("Monthly search cap reached; rebuilding from saved data only.")
        else:
            key = serpapi.get_api_key()
            try:
                paced, why = paced_budget(serpapi.account(key), today, per_run)
                print(f"SerpApi: {why}; this run may use {paced}")
                budget = min(budget, paced)
            except Exception as e:  # account check is best-effort
                print(f"Could not read SerpApi account ({e}); using local cap", file=sys.stderr)
            if args.checks_only or args.dates_only:
                searches = []
                fares = load_json(DATA / "latest.json", [])
            for s, p in searches:
                if budget <= 0:  # explores come first; whatever is left goes to price checks
                    print("Search budget used up for today; skipping the remaining searches.")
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

            if not (args.checks_only or args.dates_only) and fares:
                fares = D.cheapest_per_route(fares)
                D.update_history(history, fares, today, cfg["keep_history_days"])

            n_checks = 0 if args.dates_only else budget if args.checks_only else min(cfg["price_checks_per_run"], budget)
            spent = 0

            def price_check(f):
                nonlocal used, spent
                used += 1
                spent += 1
                try:
                    ins = D.parse_price_insights(serpapi.search(flights_params(f, cfg), key))
                    if ins:
                        ins.update(checked=today.isoformat(), depart=f["depart"], **{"return": f["return"]})
                        insights[f["key"]] = ins
                        print(f"Price check {f['key']}: { {k: v for k, v in ins.items() if k != 'history'} }")
                    else:
                        # Remember we asked, or the same route would use up a search every day.
                        insights[f["key"]] = {"history": [], **insights.get(f["key"], {}), "checked": today.isoformat()}
                        print(f"Price check {f['key']}: Google returned no price insights")
                except serpapi.SerpApiError as e:
                    errors.append(f"price check {f['key']}: {e}")
                    print("ERROR price check", f["key"], e, file=sys.stderr)

            def current_deals():
                return D.evaluate(fares, history, insights, today, cfg["deal_rules"])

            deal_keys = {f["key"] for f in current_deals() if f["deal"]}
            for f in D.pick_price_checks(fares, insights, today, n_checks, deal_keys=deal_keys):
                price_check(f)

            # Date grids for new deals: every other departure date still at a deal price.
            n_dates = budget if args.dates_only else min(cfg.get("date_checks_per_run", 0), budget - spent)
            if n_dates > 0 and fares:
                for f in D.pick_date_checks(current_deals(), dates, today, n_dates):
                    start, end = D.calendar_window(f, today)
                    used += 1
                    spent += 1
                    try:
                        data = serpapi.search({
                            "engine": "google_flights_calendar", "departure_id": cfg["origin"],
                            "arrival_id": f["dest"], "type": 1, "round_trip_days": f["nights"],
                            "date_range_start": start, "date_range_end": end,
                            "currency": cfg["currency"], "gl": cfg["gl"], "hl": cfg["hl"]}, key)
                        prices = D.parse_calendar(data)
                        dates[D.date_key(f)] = {"checked": today.isoformat(), "prices": prices}
                        print(f"Date grid {D.date_key(f)}: {len(prices)} dates")
                    except serpapi.SerpApiError as e:
                        errors.append(f"date grid {D.date_key(f)}: {e}")
                        print("ERROR date grid", D.date_key(f), e, file=sys.stderr)
            # Today's share of searches not needed for date grids goes to learning more usual prices.
            if not (args.checks_only or args.dates_only):
                for f in D.pick_price_checks(fares, insights, today, budget - spent):
                    price_check(f)

            # forget grids older than 2 weeks
            old = (today - timedelta(days=14)).isoformat()
            dates = {k: v for k, v in dates.items() if v.get("checked", "") >= old}

            usage[month_key] = used
            save_json(DATA / "dates.json", dates)
            save_json(DATA / "history.json", history)
            save_json(DATA / "insights.json", insights)
            save_json(DATA / "usage.json", usage)
            if fares:
                save_json(DATA / "latest.json", fares)

    if not fares:
        fares = load_json(DATA / "latest.json", [])

    evaluated = D.evaluate(fares, history, insights, today, cfg["deal_rules"], dates, cfg["origin"], cfg["currency"])
    seen = D.track_deal_age(evaluated, load_json(DATA / "deal_seen.json", {}), today)
    D.add_trends(evaluated, history, today, insights=insights)
    if not args.rebuild:
        save_json(DATA / "deal_seen.json", seen)
        sent = load_json(DATA / "alerts.json", {})
        alert_cfg = cfg.get("alerts") or {}
        to_send = A.pick_alerts(evaluated, sent, today, alert_cfg.get("min_pct", 40))
        if to_send:
            print(f"{len(to_send)} new deal(s) at {alert_cfg.get('min_pct', 40)}%+ off: "
                  + ", ".join(f"{f['city']} ${f['price']}" for f in to_send))
            delivered = False
            channels = (("email", lambda: A.send(A.build_email(to_send, cfg.get("site_url", ""), cfg["origin"]))),
                        ("phone", lambda: A.send_push(to_send, cfg.get("site_url", ""))))
            for name, fn in channels:
                try:
                    delivered = fn() or delivered
                except Exception as e:  # never fail the scan because of alerts
                    errors.append(f"{name} alert: {type(e).__name__}")
                    print(f"ERROR sending {name} alert:", type(e).__name__, file=sys.stderr)  # no details: logs are public
            if delivered:
                save_json(DATA / "alerts.json", A.mark_sent(sent, to_send, today))

    # "Updated" means when prices were last fetched, so a rebuild from saved data keeps the old time.
    now = datetime.now(timezone.utc).isoformat(timespec="minutes")
    searched = used > used_before
    page = {
        "origin": cfg["origin"],
        "currency": cfg["currency"],
        "updated": now if searched else old_page.get("updated", now),
        "scan_date": today.isoformat() if searched else old_page.get("scan_date", today.isoformat()),
        "searches_used_this_month": used,
        "search_cap": cfg["monthly_search_cap"],
        "deal_min_pct": cfg["deal_rules"]["deal_min_pct"],
        "history_min_days": cfg["deal_rules"]["history_min_days"],
        "routes_tracked": len(history.get("routes", {})),
        "errors": errors,
        "fares": evaluated,
    }
    save_json(SITE_DATA / "deals.json", page, indent=None)
    n_deals = sum(f["deal"] for f in evaluated)
    print(f"Wrote {len(evaluated)} fares ({n_deals} deals). Searches used in the plan period from {month_key}: {used}")
    return 1 if errors and not fares else 0


if __name__ == "__main__":
    sys.exit(main())
