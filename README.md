# YHZ Flight Deals

Cheap flights out of Halifax Stanfield (YHZ), found daily from Google Flights data via [SerpApi](https://serpapi.com).

## How it works

1. **Scan (daily, GitHub Actions).** Six searches of SerpApi's [Google Travel Explore API](https://serpapi.com/google-travel-explore-api) ask "where can I fly from YHZ, and what's the cheapest fare?" for the next 6 months: anywhere for a weekend, 1 week and 2 weeks, beach trips, Europe, and one specific month that rotates daily. Each search returns dozens of destinations with their cheapest dates.
2. **Price check (1 a day).** One [Google Flights](https://serpapi.com/google-flights-api) search on the best-value fare (lowest price per km) that hasn't been checked in 2 weeks. Google returns its "typical price range" for that route, which gives a baseline right away.
3. **History.** The cheapest price per destination and trip length is saved every day in `data/history.json` (kept 180 days).
4. **Deals.** A fare is flagged as a deal when it is **30% or more below its median price over the last 60 days** (once we have 5+ days of history), or **below Google's typical range**.
5. **Website.** `docs/index.html` is a static page that reads `docs/data/deals.json`, with search, month, trip length, max price and stops filters.

Budget: about 7 searches a day, roughly 210 a month, inside SerpApi's free 250. A hard cap (`monthly_search_cap` in `config.json`) stops scanning if it's ever reached.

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
```

## Tuning

Everything is in `config.json`: the searches, the per-run and monthly caps, how many price checks to do, and the deal thresholds (`history_drop_pct`, `history_min_days`, `history_window_days`).
