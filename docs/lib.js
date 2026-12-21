// Pure helpers shared by the page and its tests (tests/lib.test.js). No DOM here.
"use strict";

// ---- Continents ---------------------------------------------------------- //
const CONTINENTS = [
  ["north-america", "North America"],
  ["caribbean-latin-america", "Caribbean & Latin America"],
  ["europe", "Europe"],
  ["asia-middle-east", "Asia & Middle East"],
  ["africa", "Africa"],
  ["oceania", "Oceania"],
];
// Only the countries that the coordinate rules in continentOf() would get wrong or that sit near a border.
const BY_COUNTRY = {
  "north-america": ["United States", "Canada", "Greenland", "Saint Pierre and Miquelon", "Bermuda"],
  "caribbean-latin-america": ["Mexico", "Cuba", "Bahamas", "The Bahamas"],
  "europe": ["Iceland", "Portugal", "Spain", "Greece", "Malta", "Cyprus", "Türkiye", "Turkey", "Russia", "Georgia", "Armenia", "Azerbaijan"],
  "africa": ["Morocco", "Tunisia", "Algeria", "Egypt", "Ethiopia", "Kenya", "Tanzania", "Madagascar", "Mauritius", "Seychelles", "Cape Verde", "Cabo Verde"],
  "oceania": ["Australia", "New Zealand", "Fiji", "French Polynesia", "Samoa", "Tonga", "Vanuatu", "New Caledonia", "Cook Islands", "Guam"],
};
const COUNTRY = Object.fromEntries(Object.entries(BY_COUNTRY).flatMap(([id, list]) => list.map(c => [c, id])));
function continentOf({country, lat, lon}) {
  if (COUNTRY[country]) return COUNTRY[country];
  if (lat == null || lon == null) return "asia-middle-east";
  if (lon < -30) return lat > 28 ? "north-america" : "caribbean-latin-america";
  if (lon > 110 && lat < 0) return "oceania";
  if (lon < 60 && lat > 35) return "europe";
  if (lon < 52 && lat < 33 && !(lon > 34 && lat > 12)) return "africa";
  return "asia-middle-east";
}

// ---- Dates (plain "YYYY-MM-DD" strings, never shifted by time zone) ------- //
const utc = s => new Date(s + "T00:00:00Z");
const addDays = (s, n) => new Date(utc(s).getTime() + n * 864e5).toISOString().slice(0, 10);
const fmt = (s, opts) => utc(s).toLocaleDateString("en-CA", {timeZone: "UTC", ...opts}).replace(/\.(?=\s|,|$)/g, "");
const day = s => s ? fmt(s, {month: "short", day: "numeric"}) : "";
const weekday = s => s ? fmt(s, {weekday: "short", month: "short", day: "numeric"}) : "";
const monthOf = s => (s || "").slice(0, 7);
const monthName = (m, style = "long") => fmt(m + "-01", style === "long" ? {month: "long", year: "numeric"} : {month: "short"});
function monthsBetween(a, b) {
  const out = [];
  for (let [y, m] = a.split("-").map(Number); ; m === 12 ? (y++, m = 1) : m++) {
    const k = `${y}-${String(m).padStart(2, "0")}`;
    if (k > b || out.length > 24) return out;
    out.push(k);
  }
}

// ---- Text ----------------------------------------------------------------- //
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const money = n => n == null ? "" : "$" + Math.round(n).toLocaleString("en-CA");
const stopsText = n => n === 0 ? "Nonstop" : n === 1 ? "1 stop" : n != null ? n + " stops" : "";
const duration = m => m ? `${Math.floor(m / 60)}h ${String(m % 60).padStart(2, "0")}m` : "";
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const plain = s => String(s ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();  // "Cancún" matches "cancun"

function googleUrl(f, pair, origin, currency) {
  const q = `Flights to ${f.dest} from ${origin} on ${pair.depart}` + (pair.ret ? ` through ${pair.ret}` : "");
  return "https://www.google.com/travel/flights?" + new URLSearchParams({q, curr: currency});
}

// ---- Fares ---------------------------------------------------------------- //
const pctUnder = (f, price) => f.usual_price ? Math.round((f.usual_price - price) / f.usual_price * 100) : null;

/** Every date pair at a deal price: the headline first, then the others.
 *  `seen` is set (to a date) when the price comes from an earlier day's date check. */
function dealPairs(f, scanDate) {
  const seen = f.dates_checked && scanDate && f.dates_checked < scanDate ? f.dates_checked : null;
  return [{depart: f.depart, ret: f.return, price: f.price, main: true, approx: !!f.details_from_other_dates}]
    .concat((f.other_dates || []).map(d => ({depart: d.depart, ret: d.return, price: d.price, seen, approx: true})));
}
/** Pairs safe to advertise: an older price that is lower than today's fare may already be gone. */
const currentPairs = (f, scanDate) => dealPairs(f, scanDate).filter(p => !p.seen || p.price >= f.price);

/** The deals matching the filters, each with the date pair to show on its card. */
function pickDeals(fares, opts, scanDate) {
  const {region, month, nonstop, week, carry, saved, sort} = opts;
  const out = [];
  for (const f of fares) {
    if (!f.deal || (region && continentOf(f) !== region) || (nonstop && f.stops !== 0) || (week && f.nights !== 7) ||
        (carry && !(f.bags && f.bags.carry_on)) || (saved && !saved.has(f.dest))) continue;
    const pairs = currentPairs(f, scanDate).filter(p => !month || monthOf(p.depart) === month);
    if (!pairs.length) continue;
    const pair = month ? pairs.reduce((a, b) => b.price < a.price ? b : a) : pairs[0];
    out.push({f, pair, pct: pctUnder(f, pair.price)});
  }
  const by = {
    pct: (a, b) => b.pct - a.pct || a.pair.price - b.pair.price,
    price: (a, b) => a.pair.price - b.pair.price,
    soon: (a, b) => a.pair.depart.localeCompare(b.pair.depart),
  };
  out.sort(by[sort] || by.pct);
  const seen = new Set();  // one card per destination
  return out.filter(d => !seen.has(d.f.dest) && seen.add(d.f.dest));
}

/** Cheapest deal leaving in each month, from `first` to the last month with one. */
function cheapestByMonth(fares, scanDate) {
  const best = {};
  for (const f of fares) if (f.deal) for (const p of currentPairs(f, scanDate)) {
    const m = monthOf(p.depart);
    if (!best[m] || p.price < best[m].price) best[m] = {price: p.price, city: f.city};
  }
  const last = Object.keys(best).sort().pop();
  return last ? monthsBetween(monthOf(scanDate), last).map(m => ({month: m, ...best[m]})) : [];
}

/** Plain-words verdict on a fare that isn't a deal. */
function verdict(f, minDays = 5) {
  const p = f.pct_below;
  if (p == null) return {tone: "none", text: "Still learning", note: `Day ${Math.min(f.history_days + 1, minDays)} of ${minDays}`};
  if (!f.deal && p >= 20) return {tone: "mid", text: `${p}% under, but not unusual`};  // still inside Google's typical range
  if (p >= 5) return {tone: "good", text: `${p}% under usual`};
  if (p > -5) return {tone: "mid", text: "About usual"};
  return {tone: "bad", text: `${-p}% over usual`};
}

// ---- Map projection (must match land.js) ---------------------------------- //
function project(lat, lon) {
  const r = Math.PI / 180, a = lat * r, a0 = 42 * r, d = (lon + 45) * r;
  const cosc = Math.sin(a0) * Math.sin(a) + Math.cos(a0) * Math.cos(a) * Math.cos(d);
  const k = 1000 * Math.sqrt(2 / (1 + cosc));
  return [k * Math.cos(a) * Math.sin(d), -k * (Math.cos(a0) * Math.sin(a) - Math.sin(a0) * Math.cos(a) * Math.cos(d))];
}

if (typeof module !== "undefined") module.exports = {CONTINENTS, continentOf, addDays, day, monthsBetween, monthName, esc, plain,
  googleUrl, dealPairs, currentPairs, pickDeals, cheapestByMonth, verdict, project};
