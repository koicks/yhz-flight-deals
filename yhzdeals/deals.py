"""Turn raw SerpApi results into fares, keep price history, and flag deals.

Everything here is pure (no network) so it can be unit tested.
"""
from __future__ import annotations

import math
import statistics
import urllib.parse
from datetime import date, timedelta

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


# --------------------------------------------------------------------------- #
# Google price insights (from a google_flights search)
# --------------------------------------------------------------------------- #
def parse_price_insights(data: dict) -> dict | None:
    pi = data.get("price_insights")
    if not pi:
        return None
    rng = pi.get("typical_price_range") or [None, None]
    return {
        "lowest_price": pi.get("lowest_price"),
        "price_level": pi.get("price_level"),
        "typical_low": rng[0],
        "typical_high": rng[1] if len(rng) > 1 else None,
    }


def pick_price_checks(fares: list[dict], insights: dict, today: date, n: int, recheck_days: int = 14) -> list[dict]:
    """Choose which fares to spend a google_flights search on.

    Prefer routes we have never checked (or not recently), and among those the
    cheapest per kilometre, since that is where real deals tend to hide.
    """
    cutoff = (today - timedelta(days=recheck_days)).isoformat()

    def stale(f):
        i = insights.get(f["key"])
        return i is None or i.get("checked", "") < cutoff

    cands = [f for f in fares if stale(f) and f.get("depart") and f.get("distance_km")]
    cands.sort(key=lambda f: f["price"] / max(f["distance_km"], 1))
    return cands[:n]


# --------------------------------------------------------------------------- #
# Deal detection
# --------------------------------------------------------------------------- #
def evaluate(fares: list[dict], history: dict, insights: dict, today: date, rules: dict) -> list[dict]:
    """Annotate each fare with baseline info and a `deal` flag + reason."""
    drop = rules["history_drop_pct"] / 100
    margin = rules.get("google_low_margin_pct", 0) / 100
    out = []
    for f in fares:
        f = dict(f)
        reasons = []
        pct_below = None

        median, n = history_baseline(history, f["key"], today, rules["history_window_days"])
        f["usual_price"] = round(median) if median else None
        f["history_days"] = n
        if median and n >= rules["history_min_days"]:
            pct = (median - f["price"]) / median
            pct_below = pct
            if pct >= drop:
                reasons.append(f"{round(pct * 100)}% below its usual ${round(median)}")

        ins = insights.get(f["key"])
        if ins and ins.get("typical_low"):
            f["google_typical"] = [ins["typical_low"], ins.get("typical_high")]
            f["google_level"] = ins.get("price_level")
            if f["price"] < ins["typical_low"] * (1 - margin):
                reasons.append(f"below Google's typical ${ins['typical_low']}-{ins.get('typical_high')}")
            if pct_below is None:
                # Conservative: measure against the bottom of Google's typical range.
                low = ins["typical_low"]
                pct_below = (low - f["price"]) / low
                if f["usual_price"] is None:
                    f["usual_price"] = round(low)
        if ins and ins.get("price_level") == "low" and ins.get("depart") == f["depart"] \
                and ins.get("return") == f["return"] and "below Google" not in " ".join(reasons):
            reasons.append("Google rates this price as low")

        f["pct_below"] = round(pct_below * 100) if pct_below is not None else None
        f["price_per_km"] = round(f["price"] / f["distance_km"], 3) if f.get("distance_km") else None
        f["deal"] = bool(reasons)
        f["deal_reason"] = "; ".join(reasons)
        out.append(f)
    out.sort(key=lambda f: (not f["deal"], -(f["pct_below"] or -999), f["price"]))
    return out
