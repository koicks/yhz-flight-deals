"""Turn raw SerpApi results into fares, keep price history, and flag deals.

Everything here is pure (no network) so it can be unit tested.
"""
from __future__ import annotations

import math
import statistics
import urllib.parse
from datetime import date, datetime, timedelta, timezone

TRIP_BUCKETS = {1: "weekend", 2: "1 week", 3: "2 weeks"}


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #
def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def google_flights_url(origin: str, dest: str, depart: str, ret: str | None, currency: str) -> str:
    q = f"Flights to {dest} from {origin} on {depart}"
    if ret:
        q += f" through {ret}"
    return "https://www.google.com/travel/flights?" + urllib.parse.urlencode({"q": q, "curr": currency})


def parse_explore(data: dict, search: dict, cfg: dict) -> list[dict]:
    """Convert a google_travel_explore response into a list of fare dicts."""
    origin = cfg["origin"]
    bucket = TRIP_BUCKETS.get(int(search.get("travel_duration", 2)), "1 week")
    fares = []
    for d in data.get("destinations") or []:
        price = d.get("flight_price")
        code = (d.get("destination_airport") or {}).get("code")
        if not price or not code or code == origin:
            continue
        gps = d.get("gps_coordinates") or {}
        dist = None
        if "latitude" in gps and "longitude" in gps:
            dist = round(haversine_km(tuple(cfg["origin_coords"]), (gps["latitude"], gps["longitude"])))
        depart, ret = d.get("start_date"), d.get("end_date")
        nights = None
        if depart and ret:
            nights = (date.fromisoformat(ret) - date.fromisoformat(depart)).days
        fares.append({
            "key": f"{code}|{bucket}",
            "dest": code,
            "city": d.get("name") or code,
            "country": d.get("country") or "",
            "lat": gps.get("latitude"),
            "lon": gps.get("longitude"),
            "distance_km": dist,
            "trip": bucket,
            "depart": depart,
            "return": ret,
            "nights": nights,
            "price": int(round(price)),
            "stops": d.get("number_of_stops"),
            "airline": d.get("airline") or "",
            "duration_min": d.get("flight_duration"),
            "thumbnail": d.get("thumbnail"),
            "found_by": search.get("label", ""),
            "google_flights_url": google_flights_url(origin, code, depart, ret, cfg["currency"]) if depart else None,
        })
    return fares


def cheapest_per_route(fares: list[dict]) -> list[dict]:
    """Keep the cheapest fare per route, remembering every search that found it
    (so a beach trip stays tagged "Beaches" even if a broader search was cheaper)."""
    best: dict[str, dict] = {}
    labels: dict[str, list[str]] = {}
    for f in fares:
        seen = labels.setdefault(f["key"], [])
        if f.get("found_by") and f["found_by"] not in seen:
            seen.append(f["found_by"])
        if f["key"] not in best or f["price"] < best[f["key"]]["price"]:
            best[f["key"]] = f
    out = []
    for k, f in best.items():
        out.append({**f, "found_in": labels[k]})
    return sorted(out, key=lambda f: f["price"])


# --------------------------------------------------------------------------- #
# Bags (rule of thumb for each airline's cheapest fare)
# --------------------------------------------------------------------------- #
# What the cheapest fare usually includes. True = included, False = extra fee.
# Long-haul means Europe/Africa/Asia (east of 30°W). Sources, checked Dec 2026:
#   Air Canada Economy Basic: personal item only within Canada/US/sun;
#     carry-on on other international routes. aircanada.com "Economy Basic"
#   WestJet UltraBasic: personal item only, carry-on to/from Europe or Asia.
#     westjet.com/en-ca/baggage/carry-on
#   Porter Basic: personal item only, carry-on to/from Europe and Africa.
#     flyporter.com "Our Fare Options"
#   Flair: personal item only; carry-on and checked bags extra.
#   Air Transat Eco Budget: personal item only, carry-on to/from Europe and
#     Africa. airtransat.com "Our fare classes"
# None of these include a checked bag in the cheapest fare.
BAG_RULES = {
    "Air Canada": lambda long_haul: long_haul,
    "WestJet": lambda long_haul: long_haul,
    "Porter Airlines": lambda long_haul: long_haul,
    "Flair Airlines": lambda long_haul: False,
    "Air Transat": lambda long_haul: long_haul,
}


def bag_info(airline: str, dest_lon: float | None) -> dict:
    """Return {"personal": bool|None, "carry_on": bool|None, "checked": bool|None}.

    None means we don't know (an airline we have no rule for)."""
    names = [a.strip() for a in airline.replace(" and ", ",").split(",") if a.strip()]
    if not names or any(n not in BAG_RULES for n in names):
        return {"personal": None, "carry_on": None, "checked": None}
    long_haul = dest_lon is not None and dest_lon > -30
    carry = all(BAG_RULES[n](long_haul) for n in names)  # most restrictive airline wins
    return {"personal": True, "carry_on": carry, "checked": False}


# --------------------------------------------------------------------------- #
# History
# --------------------------------------------------------------------------- #
def update_history(history: dict, fares: list[dict], today: date, keep_days: int) -> None:
    routes = history.setdefault("routes", {})
    day = today.isoformat()
    for f in fares:
        r = routes.setdefault(f["key"], {"city": f["city"], "country": f["country"], "prices": {}})
        r["city"], r["country"] = f["city"], f["country"]
        prev = r["prices"].get(day)
        r["prices"][day] = f["price"] if prev is None else min(prev, f["price"])
    cutoff = (today - timedelta(days=keep_days)).isoformat()
    for r in routes.values():
        r["prices"] = {d: p for d, p in r["prices"].items() if d >= cutoff}


def history_baseline(history: dict, key: str, today: date, window_days: int) -> tuple[float | None, int]:
    """Median of daily prices in the window, excluding today. Returns (median, n_days)."""
    r = history.get("routes", {}).get(key)
    if not r:
        return None, 0
    start = (today - timedelta(days=window_days)).isoformat()
    vals = [p for d, p in r["prices"].items() if start <= d < today.isoformat()]
    if not vals:
        return None, 0
    return statistics.median(vals), len(vals)


def insight_for(insights: dict, f: dict) -> dict:
    """Google's view of this route, for the same trip length only (a weekend
    fare compared to a week-long trip's typical range would look like a deal)."""
    return insights.get(f["key"]) or {}


# --------------------------------------------------------------------------- #
# Google price insights (from a google_flights search)
# --------------------------------------------------------------------------- #
def parse_price_insights(data: dict) -> dict | None:
    pi = data.get("price_insights")
    if not pi:
        return None
    rng = pi.get("typical_price_range") or [None, None]
    points = [p for p in (pi.get("price_history") or []) if isinstance(p, list) and len(p) == 2 and p[1]]
    hist = [p[1] for p in points]
    series = [[datetime.fromtimestamp(p[0], timezone.utc).date().isoformat(), p[1]]
              for p in points if isinstance(p[0], (int, float))]
    return {
        "lowest_price": pi.get("lowest_price"),
        "price_level": pi.get("price_level"),
        "typical_low": rng[0],
        "typical_high": rng[1] if len(rng) > 1 else None,
        # Google's own day-by-day price for this trip over the last ~2 months
        "history_median": round(statistics.median(hist)) if hist else None,
        "history_points": len(hist),
        "history": series,  # kept so the site can chart it from day one
    }


def pick_price_checks(fares: list[dict], insights: dict, today: date, n: int, recheck_days: int = 14,
                      deal_keys: set[str] | frozenset[str] = frozenset()) -> list[dict]:
    """Choose which fares to spend a google_flights search on.

    Current deals (`deal_keys`) whose Google price history we don't have come
    first, so their charts fill in. Then routes never checked (or not
    recently): nonstops before
    connections, since those are the most sought after; then the cheapest per
    kilometre, since that is where real deals tend to hide. One per destination.
    """
    if n <= 0:
        return []
    cutoff = (today - timedelta(days=recheck_days)).isoformat()

    def wants_history(f):
        return f["key"] in deal_keys and "history" not in insight_for(insights, f)

    def stale(f):
        return insight_for(insights, f).get("checked", "") < cutoff or wants_history(f)

    cands = [f for f in fares if stale(f) and f.get("depart") and f.get("distance_km")]
    cands.sort(key=lambda f: (not wants_history(f), f.get("stops") != 0, f["price"] / max(f["distance_km"], 1)))
    picked, seen = [], set()
    for f in cands:
        if f["dest"] in seen:
            continue
        seen.add(f["dest"])
        picked.append(f)
        if len(picked) >= n:
            break
    return picked


# --------------------------------------------------------------------------- #
# Deal detection
# --------------------------------------------------------------------------- #
def usual_price(f: dict, history: dict, insights: dict, today: date, rules: dict) -> tuple[float | None, str | None]:
    """Best estimate of what this route normally costs, and where it came from.

    It is the median daily price over the last `history_window_days` (60). Days
    before we started scanning a route are filled in from Google, when a price
    check gave us its view: its own daily price history, or failing that the
    bottom of its typical range. (The middle of a wide range like $570-1,100
    would overstate the discount.) Using only our own few days would make any
    sale that lasts a week "the usual price" and hide it.

    Routes Google knows nothing about need `history_min_days` of our own.
    """
    window = rules["history_window_days"]
    start = (today - timedelta(days=window)).isoformat()
    own = {d: p for d, p in history.get("routes", {}).get(f["key"], {}).get("prices", {}).items()
           if start <= d < today.isoformat()}
    ins = insight_for(insights, f)
    google = source = None
    if ins.get("history_median") and ins.get("history_points", 0) >= 7:
        google, source = ins["history_median"], "Google's recent price history"
    elif ins.get("typical_low") and ins.get("typical_high"):
        google, source = ins["typical_low"], "the bottom of Google's typical price range"

    if google is None:
        if len(own) < rules["history_min_days"]:
            return None, None
        return statistics.median(own.values()), f"our last {len(own)} days of prices"
    values = list(own.values()) + [p for d, p in ins.get("history") or [] if start <= d < today.isoformat() and d not in own]
    values += [google] * (window - len(values))
    if len(own) >= rules["history_min_days"]:
        source = f"{source} and our last {len(own)} days of prices" if len(own) < window else f"our last {len(own)} days of prices"
    return statistics.median(values), source


def evaluate(fares: list[dict], history: dict, insights: dict, today: date, rules: dict,
             dates: dict | None = None, origin: str = "YHZ", currency: str = "CAD") -> list[dict]:
    """Annotate each fare with its usual price, % under it, and a `deal` flag.

    A fare is a deal only when it is at least `deal_min_pct` under its usual
    price AND, if Google has given us a typical range, below the bottom of it.
    Fares with no usual price yet are never deals, and fares that have already
    departed (saved data from an earlier day) are dropped.
    """
    min_pct = rules["deal_min_pct"] / 100
    out = []
    for f in fares:
        if f.get("depart") and f["depart"] <= today.isoformat():
            continue
        f = dict(f)
        _, n = history_baseline(history, f["key"], today, rules["history_window_days"])
        f["history_days"] = n
        usual, source = usual_price(f, history, insights, today, rules)
        f["usual_price"] = round(usual) if usual else None
        f["usual_source"] = source
        ins = insight_for(insights, f)
        if ins.get("typical_low"):
            f["google_typical"] = [ins["typical_low"], ins.get("typical_high")]

        pct = (usual - f["price"]) / usual if usual else None
        f["pct_below"] = round(pct * 100) if pct is not None else None
        below_google = not ins.get("typical_low") or f["price"] <= ins["typical_low"]
        f["deal"] = bool(pct is not None and pct >= min_pct and below_google)
        f["deal_reason"] = f"{f['pct_below']}% under the usual ${f['usual_price']:,}" if f["deal"] else ""
        f["price_per_km"] = round(f["price"] / f["distance_km"], 3) if f.get("distance_km") else None
        f["bags"] = bag_info(f.get("airline") or "", f.get("lon"))
        grid = (dates or {}).get(date_key(f)) if f["deal"] else None
        f["other_dates"] = other_dates(f, grid, min_pct, today, origin, currency, google_low=ins.get("typical_low"))
        if grid and grid.get("prices"):
            f["dates_checked"] = grid.get("checked")
            f["calendar"] = [[p["depart"], p["price"]] for p in grid["prices"] if p["depart"] > today.isoformat()]
        # Only today's grid may set the headline: an older one can hold a price that is already gone.
        if f["other_dates"] and f["other_dates"][0]["price"] < f["price"] and grid.get("checked") == today.isoformat():
            f = promote_cheapest_dates(f)
        out.append(f)
    out.sort(key=lambda f: (not f["deal"], -(f["pct_below"] if f["pct_below"] is not None else -999), f["price"]))
    return out


# --------------------------------------------------------------------------- #
# Other dates (Google Flights calendar / date grid)
# --------------------------------------------------------------------------- #
def date_key(f: dict) -> str:
    return f"{f['dest']}|{f.get('nights')}"


def calendar_window(f: dict, today: date, days: int = 42) -> tuple[str, str]:
    dep = date.fromisoformat(f["depart"])
    start = max(dep - timedelta(days=days), today + timedelta(days=1))
    return start.isoformat(), (dep + timedelta(days=days)).isoformat()


def parse_calendar(data: dict) -> list[dict]:
    out = []
    for p in data.get("prices") or []:
        if p.get("outbound_date") and p.get("return_date") and p.get("price"):
            out.append({"depart": p["outbound_date"], "return": p["return_date"], "price": int(p["price"])})
    return out


def pick_date_checks(evaluated: list[dict], dates: dict, today: date, n: int, reuse_days: int = 3) -> list[dict]:
    """New deals (or ones whose date grid is older than `reuse_days`), biggest discount first.
    A grid from an earlier day with a cheaper price than today's fare is checked
    again right away, to find out whether that cheaper price still exists."""
    if n <= 0:
        return []
    cutoff = (today - timedelta(days=reuse_days)).isoformat()
    picked, seen = [], set()
    for f in evaluated:  # already sorted: deals first, biggest discount first
        if not f["deal"] or not f.get("nights") or not f.get("depart"):
            continue
        k = date_key(f)
        grid = dates.get(k, {})
        checked = grid.get("checked", "")
        cheaper = any(p["price"] < f["price"] and p["depart"] > today.isoformat() for p in grid.get("prices", []))
        if k in seen or (checked >= cutoff and not (cheaper and checked < today.isoformat())):
            continue
        seen.add(k)
        picked.append(f)
        if len(picked) >= n:
            break
    return picked


def other_dates(f: dict, cal: dict | None, min_pct: float, today: date, origin: str, currency: str,
                limit: int = 30, google_low: float | None = None) -> list[dict]:
    """Other departure dates (same trip length) that are still a deal by the same
    rule as the headline fare: min_pct under usual and, if known, at or below Google's typical low."""
    if not cal or not f.get("usual_price"):
        return []
    ceiling = f["usual_price"] * (1 - min_pct)
    if google_low:
        ceiling = min(ceiling, google_low)
    tomorrow = (today + timedelta(days=1)).isoformat()
    rows = [p for p in cal.get("prices", [])
            if p["price"] <= ceiling and p["depart"] >= tomorrow and p["depart"] != f["depart"]]
    rows.sort(key=lambda p: (p["price"], p["depart"]))
    return [{**p, "google_flights_url": google_flights_url(origin, f["dest"], p["depart"], p["return"], currency)}
            for p in rows[:limit]]


def promote_cheapest_dates(f: dict) -> dict:
    """The date grid found cheaper dates than the explore search: make the
    cheapest (earliest among ties) the headline, and move the original dates
    into the other-dates list. Airline and stops came from the original
    dates, so flag that they may differ."""
    best = f["other_dates"][0]
    original = {"depart": f["depart"], "return": f["return"], "price": f["price"],
                "google_flights_url": f["google_flights_url"]}
    rest = f["other_dates"][1:] + [original]
    rest.sort(key=lambda p: (p["price"], p["depart"]))
    g = dict(f, depart=best["depart"], **{"return": best["return"]}, price=best["price"],
             google_flights_url=best["google_flights_url"], other_dates=rest, details_from_other_dates=True)
    g["pct_below"] = round((g["usual_price"] - g["price"]) / g["usual_price"] * 100)
    g["deal_reason"] = f"{g['pct_below']}% under the usual ${g['usual_price']:,}"
    if g.get("distance_km"):
        g["price_per_km"] = round(g["price"] / g["distance_km"], 3)
    return g


# --------------------------------------------------------------------------- #
# Deal age and price trend (for the website)
# --------------------------------------------------------------------------- #
def track_deal_age(evaluated: list[dict], seen: dict, today: date) -> dict:
    """Record when each route first became a deal; forget routes that stop being one.
    Adds `first_seen` and `days_listed` (0 = new today) to each deal. Returns the new map."""
    now = {f["key"] for f in evaluated if f["deal"]}
    seen = {k: v for k, v in seen.items() if k in now}
    for f in evaluated:
        if f["deal"]:
            first = seen.setdefault(f["key"], today.isoformat())
            f["first_seen"] = first
            f["days_listed"] = (today - date.fromisoformat(first)).days
    return seen


def add_trends(evaluated: list[dict], history: dict, today: date, days: int = 60,
               insights: dict | None = None) -> None:
    """Attach the route's daily price (last `days` days) to each deal, as [[date, price], ...]:
    our own scans, with Google's history filling the days before we started."""
    start = (today - timedelta(days=days)).isoformat()
    routes = history.get("routes", {})
    for f in evaluated:
        if f["deal"]:
            prices = routes.get(f["key"], {}).get("prices", {})
            first = min(prices, default="9999")
            merged = {d: p for d, p in insight_for(insights or {}, f).get("history") or [] if d < first}
            merged.update(prices)
            f["trend"] = [[d, p] for d, p in sorted(merged.items()) if d >= start]
