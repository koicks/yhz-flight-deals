"""Email and phone push alerts for big deals.

Recipients and the mail login come from environment variables (GitHub
secrets), never from files in this public repo:

    ALERT_TO        comma-separated recipient addresses
    SMTP_USERNAME   the sending account (e.g. a Gmail address)
    SMTP_PASSWORD   its app password
    SMTP_HOST       optional, default smtp.gmail.com
    SMTP_PORT       optional, default 465 (SSL)

    NTFY_TOPIC      private ntfy.sh topic name for phone push notifications

Each channel is skipped quietly when its secrets are missing. A deal is marked
sent if at least one channel delivered it.
"""
from __future__ import annotations

import html
import json
import os
import smtplib
import ssl
import urllib.request
from datetime import date, timedelta
from email.message import EmailMessage

REALERT_DROP = 0.05   # alert again for the same route only if 5%+ cheaper than last alert
FORGET_DAYS = 30      # after this, a route can alert again at any price


def pick_alerts(evaluated: list[dict], sent: dict, today: date, min_pct: int) -> list[dict]:
    """Deals at or above min_pct that we haven't already emailed about."""
    cutoff = (today - timedelta(days=FORGET_DAYS)).isoformat()
    best: dict[str, dict] = {}
    for f in evaluated:
        if not f.get("deal") or (f.get("pct_below") or 0) < min_pct:
            continue
        k = f["key"]
        if k not in best or f["price"] < best[k]["price"]:
            best[k] = f
    out = []
    for k, f in best.items():
        prev = sent.get(k)
        if prev and prev["date"] >= cutoff and f["price"] > prev["price"] * (1 - REALERT_DROP):
            continue
        out.append(f)
    out.sort(key=lambda f: -f["pct_below"])
    return out


def mark_sent(sent: dict, deals: list[dict], today: date) -> dict:
    cutoff = (today - timedelta(days=FORGET_DAYS)).isoformat()
    sent = {k: v for k, v in sent.items() if v["date"] >= cutoff}
    for f in deals:
        sent[f["key"]] = {"price": f["price"], "date": today.isoformat()}
    return sent


def _money(n) -> str:
    return f"${round(n):,}"


def _day(s: str) -> str:
    d = date.fromisoformat(s)
    return d.strftime("%a %b ") + str(d.day)


def build_email(deals: list[dict], site_url: str, origin: str) -> EmailMessage:
    top = deals[0]
    subject = (f"{origin} deal: {top['city']} {_money(top['price'])} ({top['pct_below']}% off)"
               + (f" + {len(deals) - 1} more" if len(deals) > 1 else ""))
    text_lines, rows = [], []
    for f in deals:
        stops = "Nonstop" if f.get("stops") == 0 else (f"{f['stops']} stop{'s' if f['stops'] != 1 else ''}" if f.get("stops") is not None else "")
        more = len(f.get("other_dates") or [])
        line = (f"{f['city']}, {f['country']}: {_money(f['price'])} round trip, {f['pct_below']}% under the usual "
                f"{_money(f['usual_price'])}. {_day(f['depart'])} to {_day(f['return'])}. {f.get('airline', '')} {stops}."
                + (f" Also on {more} other dates." if more else ""))
        text_lines.append(line + "\n" + (f.get("google_flights_url") or ""))
        e = lambda s: html.escape(str(s or ""))
        rows.append(f"""<tr><td style="padding:12px 0;border-bottom:1px solid #e3e6ea">
          <div style="font-size:18px;font-weight:700">{e(f['city'])} <span style="color:#5d6673;font-weight:400">{e(f['country'])}</span></div>
          <div style="font-size:24px;font-weight:700">{e(_money(f['price']))} <span style="font-size:14px;color:#c63a17">{e(f['pct_below'])}% off · usually {e(_money(f['usual_price']))}</span></div>
          <div style="color:#5d6673">{e(_day(f['depart']))} to {e(_day(f['return']))} · {e(f.get('airline'))} · <b style="color:{'#137a48' if f.get('stops') == 0 else '#5d6673'}">{e(stops)}</b>{e(f' · also on {more} other dates' if more else '')}</div>
          <div style="margin-top:6px"><a href="{e(f.get('google_flights_url'))}" style="color:#0b3954;font-weight:700">See it on Google Flights</a></div>
        </td></tr>""")
    msg = EmailMessage()
    msg["Subject"] = subject
    msg.set_content("\n\n".join(text_lines) + f"\n\nAll deals: {site_url}\n")
    msg.add_alternative(f"""<div style="font-family:Arial,sans-serif;max-width:560px;color:#0e1b24">
      <div style="background:#0b3954;color:#fff;padding:14px 18px;font-size:20px;font-weight:700">
        <span style="background:#ff5e3a;padding:0 6px;border-radius:4px">{html.escape(origin)}</span> Flight Deals</div>
      <p>New deal{'s' if len(deals) > 1 else ''} from Halifax, well under the usual price:</p>
      <table style="width:100%;border-collapse:collapse">{''.join(rows)}</table>
      <p><a href="{html.escape(site_url)}" style="color:#0b3954;font-weight:700">See all deals</a></p>
      <p style="color:#5d6673;font-size:12px">Prices change fast. Confirm on Google Flights before booking.</p></div>""",
                      subtype="html")
    return msg


def send(msg: EmailMessage) -> bool:
    to = [a.strip() for a in os.environ.get("ALERT_TO", "").split(",") if a.strip()]
    user, pw = os.environ.get("SMTP_USERNAME", "").strip(), os.environ.get("SMTP_PASSWORD", "").strip()
    if not (to and user and pw):
        print("Email alerts not set up (ALERT_TO / SMTP_USERNAME / SMTP_PASSWORD secrets missing); skipping.")
        return False
    host = os.environ.get("SMTP_HOST", "").strip() or "smtp.gmail.com"
    port = int(os.environ.get("SMTP_PORT", "").strip() or 465)
    msg["From"] = f"YHZ Flight Deals <{user}>"
    msg["To"] = ", ".join(to)
    with smtplib.SMTP_SSL(host, port, context=ssl.create_default_context(), timeout=30) as s:
        s.login(user, pw)
        s.send_message(msg)
    print(f"Sent deal alert to {len(to)} recipient(s).")  # never print the addresses: logs are public
    return True


NTFY_SERVER = "https://ntfy.sh"
PUSH_MAX = 5


def build_pushes(deals: list[dict], site_url: str, topic: str) -> list[dict]:
    """One ntfy notification per deal (JSON publish, so accented city names are fine)."""
    out = []
    for f in deals[:PUSH_MAX]:
        stops = "Nonstop" if f.get("stops") == 0 else ""
        more = len(f.get("other_dates") or [])
        body = (f"{_money(f['price'])} round trip, usually {_money(f['usual_price'])}. "
                f"{_day(f['depart'])} to {_day(f['return'])}. {f.get('airline') or ''} {stops}".strip()
                + "." + (f" Also on {more} other dates." if more else ""))
        msg = {"topic": topic,
               "title": f"{f['city']} {_money(f['price'])} ({f['pct_below']}% off)",
               "message": body,
               "tags": ["airplane"],
               "click": f.get("google_flights_url") or site_url}
        if site_url:
            msg["actions"] = [{"action": "view", "label": "Details and dates", "url": f"{site_url}#deal-{f['dest'].lower()}"},
                              {"action": "view", "label": "All deals", "url": site_url}]
        out.append(msg)
    extra = deals[PUSH_MAX:]
    if extra:  # every deal gets marked as alerted, so the rest go in one summary push
        names = ", ".join(f"{f['city']} {_money(f['price'])}" for f in extra[:8])
        out.append({"topic": topic,
                    "title": f"{len(extra)} more deal{'s' if len(extra) != 1 else ''} from Halifax",
                    "message": names + (" and more" if len(extra) > 8 else "") + ".",
                    "tags": ["airplane"],
                    "click": site_url or "https://www.google.com/travel/flights"})
    return out


def send_push(deals: list[dict], site_url: str) -> bool:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        print("Phone alerts not set up (NTFY_TOPIC secret missing); skipping.")
        return False
    for m in build_pushes(deals, site_url, topic):
        req = urllib.request.Request(NTFY_SERVER, data=json.dumps(m).encode(),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=30) as r:
            r.read()
    print(f"Sent phone alert(s) for {len(deals)} deal(s).")  # never print the topic: logs are public
    return True
