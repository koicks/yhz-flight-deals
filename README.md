# YHZ Flight Deals

Cheap flights out of Halifax Stanfield (YHZ), found daily from Google Flights data via [SerpApi](https://serpapi.com).

## How it works

1. **Scan (daily, GitHub Actions).** Four searches of SerpApi's [Google Travel Explore API](https://serpapi.com/google-travel-explore-api) ask "where can I fly from YHZ, and what's the cheapest fare?" for the next 6 months: anywhere for a week, the Caribbean, beach trips, and Europe. Each returns dozens of destinations with their cheapest dates.
2. **Price checks (1 a day).** [Google Flights](https://serpapi.com/google-flights-api) searches on routes we haven't checked in 2 weeks, nonstops first. Google returns its typical price range and ~2 months of daily price history for that trip.
3. **History.** The cheapest price per destination and trip length is saved every day in `data/history.json` (kept 180 days).
4. **Usual price.** The median daily price over the last 60 days. Days before we started scanning a route are filled in from Google's price history or, failing that, the bottom of its typical range (the middle of a wide range would overstate the discount). Our own scans outweigh Google's after about a month, so a sale that lasts a week or two still counts as a deal. Routes Google knows nothing about need 5 days of our own prices.
5. **Deals.** A fare is a deal only when it is **at least 20% under its usual price** and, if Google gave a typical range, **below the bottom of it**. Only deals are shown on the site.
6. **Other dates (up to 2 a day).** For each new deal, one [Google Flights Calendar](https://serpapi.com/google-flights-calendar-api) search fetches the price for every departure date within 6 weeks either side, same trip length. Every date pair still at a deal price (by the same rule as the headline fare) is listed on the card. Reused for 3 days, or checked again sooner if it holds a cheaper price than today's fare. Only a grid fetched today can set a deal's headline price; older prices are labelled with the day they were seen.
7. **Leftover searches.** Any of the day's share not needed for date grids goes to extra price checks.
8. **Website** (`docs/`, no build step). Today's best deal beside a route map, then a continent dropdown, filters, the cheapest deal by month and the deal cards. Opening a deal shows a price calendar, bag rules, price history, and share and save buttons. `#table` is the sortable table, and "Look up any destination" covers fares that aren't deals.

| File | What it does |
|---|---|
| `index.html`, `app.css`, `app.js` | The page: both views, the deal details and navigation |
| `lib.js` | Filters, dates, continents and other logic without a page, tested in `tests/lib.test.js` |
| `art.js`, `land.js` | Drawn scenes used when a photo can't load; coastlines for the map |
| `sw.js` | Opens the home-screen app offline with the last prices seen |
| `table.html` | Sends old links to `#table` |

Budget: 7 searches a day (4 explore + 1 price check + up to 2 date grids), at most 217 in a 31-day month, inside SerpApi's free 250. Before each run the scanner asks SerpApi (free call) how many searches are left and when the plan renews, and spreads what's left evenly over the remaining days, so it slows down instead of running out. If nothing is left, it skips searching and just rebuilds the page from saved data. A local cap (`monthly_search_cap` in `config.json`, counted per plan period starting on `plan_renewal_day`) is a backup if the account check fails.

To apply a code change to the site without spending searches, run the workflow with "rebuild" ticked. To fetch date grids for today's deals right away, run the workflow with "dates_only" set to a number. To learn usual prices faster, run **Actions → Daily deal scan → Run workflow** with "checks_only" set to a number (e.g. 30). That spends up to that many searches on price checks only; the pacing above still applies, so on a tight month it may do fewer. SerpApi's free plan allows 50 searches an hour.

## Alerts (phone push and email)

**Phone push (easiest):** add a repository secret `NTFY_TOPIC` with a long random name, install the free [ntfy](https://ntfy.sh) app, and subscribe to that same name. Each 50%+ deal arrives as a notification that opens Google Flights. Keep the name private: anyone who knows it can read the alerts.

**Health alerts:** the same `NTFY_TOPIC` channel gets a warning if the daily scan fails, if the site data is more than 2 days old, or if the last scan logged errors (checked daily by the separate Health check workflow, which uses no searches).

**Email:**

When a deal is **50% or more** off (`alerts.min_pct` in `config.json`), the daily scan sends it. A route is only emailed again if it gets 5%+ cheaper, or after 30 days. Set these repository secrets (Settings → Secrets and variables → Actions); the repo is public, so addresses and passwords must never go in the code:

- `ALERT_TO`: recipients, comma-separated
- `SMTP_USERNAME`: the Gmail address that sends the alerts
- `SMTP_PASSWORD`: a Gmail [app password](https://myaccount.google.com/apppasswords) for that account (needs 2-Step Verification)
- Optional `SMTP_HOST` / `SMTP_PORT` for a non-Gmail provider (defaults `smtp.gmail.com` / `465`)

Without them, alerts are skipped and nothing else changes.

## Setup

1. **Add your SerpApi key as a secret** (never commit it): repo **Settings → Secrets and variables → Actions → New repository secret**, name `SERPAPI_KEY`.
2. **Run the first scan:** **Actions → Daily deal scan → Run workflow**. After that it runs every morning on its own.
3. **Turn on the website:** **Settings → Pages → Build and deployment → Deploy from a branch → `main` / `/docs`**. (GitHub Pages on a private repo needs a paid GitHub plan; on the free plan, make the repo public. The key stays secret either way.)

## Run locally

Python 3.10+, no extra packages.

```bash
export SERPAPI_KEY=your_key_here
python -m yhzdeals.scan --dry-run   # show the planned searches, uses no credits
python -m yhzdeals.scan             # real scan (~7 credits)
python -m yhzdeals.scan --rebuild   # recompute deals from saved data, no credits
python -m http.server -d docs 8000  # open http://localhost:8000
python -m unittest discover tests
node --test tests/lib.test.js
```

## Tuning

Everything is in `config.json`: the searches, the per-run and monthly caps, how many price checks to do, and the deal thresholds (`deal_min_pct`, `history_min_days`, `history_window_days`).
