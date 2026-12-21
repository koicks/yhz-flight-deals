// Run: node --test tests/lib.test.js
const test = require("node:test");
const assert = require("node:assert");
const L = require("../docs/lib.js");

const SCAN = "2026-12-21";
const fare = (o = {}) => ({dest: "YUL", city: "Montreal", country: "Canada", lat: 45.5, lon: -73.6, deal: true, stops: 0, nights: 7, history_days: 1,
  usual_price: 400, price: 300, pct_below: 25, depart: "2027-04-12", return: "2027-04-19", bags: {carry_on: false}, other_dates: [], ...o});
const other = (depart, price) => ({depart, return: L.addDays(depart, 7), price});

test("dates don't shift with the time zone, and cross month ends", () => {
  assert.equal(L.day("2027-01-01"), "Jan 1");
  assert.equal(L.addDays("2026-12-28", 7), "2027-01-04");
  assert.deepEqual(L.monthsBetween("2026-12", "2027-02"), ["2026-12", "2027-01", "2027-02"]);
});

test("continents", () => {
  const c = (country, lat, lon) => L.continentOf({country, lat, lon});
  assert.equal(c("Turks & Caicos Islands", 21.8, -72.3), "caribbean-latin-america");
  assert.equal(c("United States", 25.8, -80.2), "north-america");
  assert.equal(c("United Kingdom", 51.5, -0.4), "europe");
  assert.equal(c("United Arab Emirates", 25.2, 55.4), "asia-middle-east");
  assert.equal(c("Ghana", 5.6, -0.2), "africa");
});

test("filters and one card per destination", () => {
  const fares = [fare(), fare({price: 310}), fare({dest: "AUA", city: "Aruba", lat: 12, lon: -70, country: "Aruba", stops: 2, nights: 6, price: 200}), fare({dest: "X", deal: false})];
  const dests = o => L.pickDeals(fares, o, SCAN).map(d => d.f.dest);
  assert.deepEqual(dests({}), ["AUA", "YUL"]);
  assert.deepEqual(dests({nonstop: true}), ["YUL"]);
  assert.deepEqual(dests({week: true}), ["YUL"]);
  assert.deepEqual(dests({region: "caribbean-latin-america"}), ["AUA"]);
  assert.deepEqual(dests({saved: new Set(["AUA"])}), ["AUA"]);
  assert.deepEqual(dests({carry: true}), []);
});

test("month view shows the cheapest dates in that month", () => {
  const f = fare({dates_checked: SCAN, other_dates: [other("2027-05-03", 310), other("2027-05-10", 305)]});
  const [d] = L.pickDeals([f], {month: "2027-05"}, SCAN);
  assert.deepEqual([d.pair.depart, d.pair.price], ["2027-05-10", 305]);
  assert.deepEqual(L.cheapestByMonth([f], "2027-03-21").map(m => m.price), [undefined, 300, 305]);
});

test("an older price below today's fare is labelled, not advertised", () => {
  const f = fare({dates_checked: "2026-12-20", other_dates: [other("2027-05-03", 280), other("2027-05-10", 310)]});
  assert.deepEqual(L.dealPairs(f, SCAN).map(p => p.seen), [undefined, "2026-12-20", "2026-12-20"]);
  assert.deepEqual(L.currentPairs(f, SCAN).map(p => p.price), [300, 310]);
});

test("text is safe and searchable", () => {
  assert.equal(L.esc(`<img src=x onerror="a">`), "&lt;img src=x onerror=&quot;a&quot;&gt;");
  assert.equal(L.plain("Cancún"), "cancun");
  assert.match(L.googleUrl(fare(), {depart: "2027-04-12", ret: "2027-04-19"}, "YHZ", "CAD"), /^https:\/\/www\.google\.com\/travel\/flights\?q=Flights\+to\+YUL\+from\+YHZ\+on\+2027-04-12\+through\+2027-04-19&curr=CAD$/);
});

test("verdicts", () => {
  const v = (pct_below, o) => L.verdict({deal: false, history_days: 1, pct_below, ...o}).tone;
  assert.deepEqual([v(null), v(12), v(0), v(-10), v(22)], ["none", "good", "mid", "bad", "mid"]);
});
