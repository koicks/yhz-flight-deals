"use strict";
{
const $ = id => document.getElementById(id);
const store = {  // conveniences only: the page works without storage
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};

let data = {fares: []}, fares = [], deals = [], loaded = false;
const saved = new Set(store.get("yhz-saved", []));
const opts = {region: "", month: "", nonstop: false, week: false, carry: false, saved: false, sort: store.get("yhz-sort", "pct")};
const link = (f, pair) => googleUrl(f, pair, data.origin || "YHZ", data.currency || "CAD");
const byCode = code => fares.filter(f => f.dest.toLowerCase() === code).sort((a, b) => !!b.deal - !!a.deal || a.price - b.price)[0];

// ---- Small pieces ---------------------------------------------------------- //
const HEART = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20S4 15 4 9.2A4.2 4.2 0 0 1 12 7a4.2 4.2 0 0 1 8 2.2C20 15 12 20 12 20z"/></svg>';
const BAG_ICON = {
  personal: '<path d="M6 9h12l-1 11H7zM9 9V7a3 3 0 0 1 6 0v2"/>',
  carry_on: '<rect x="7" y="7" width="10" height="12" rx="2"/><path d="M10 7V3h4v4M9 21v-2M15 21v-2"/>',
  checked: '<rect x="4" y="7" width="16" height="13" rx="2"/><path d="M9 7V4h6v3M8 10v7M16 10v7"/>',
};
const BAG_NAME = {personal: "Personal item", carry_on: "Carry-on", checked: "Checked bag"};
const bagIcon = (kind, v) => `<span class="bag ${v === true ? "" : v === false ? "no" : "ask"}"><svg viewBox="0 0 24 24" aria-hidden="true">${BAG_ICON[kind]}</svg></span>`;
const bagIcons = f => `<span class="bags">${Object.keys(BAG_NAME).map(k => bagIcon(k, (f.bags || {})[k])).join("")}</span>`;
function bagWords(f) {
  const b = f.bags || {};
  if (b.personal == null) return "Bags: check on Google Flights";
  const names = v => Object.keys(BAG_NAME).filter(k => b[k] === v).map(k => BAG_NAME[k].toLowerCase());
  return `Usually includes a ${names(true).join(" and ")}. Extra: ${names(false).join(", ")}`;
}
const heart = f => `<button type="button" class="heart ${saved.has(f.dest) ? "on" : ""}" data-save="${esc(f.dest)}" aria-label="${saved.has(f.dest) ? "Remove" : "Save"} ${esc(f.city)}">${HEART}</button>`;
function picture(f) {
  const ok = typeof f.thumbnail === "string" && /^https:\/\/encrypted-tbn\d*\.gstatic\.com\//.test(f.thumbnail);
  return art(f) + (ok ? `<img class="photo" src="${esc(f.thumbnail)}" alt="" loading="lazy">` : "");
}
// A photo that can't load gives way to the drawing under it.
addEventListener("error", e => { if (e.target.matches?.(".photo")) e.target.remove(); }, true);

let toastTimer;
function toast(text) { $("toast").textContent = text; clearTimeout(toastTimer); toastTimer = setTimeout(() => $("toast").textContent = "", 3500); }

// ---- Best deal, map, stats --------------------------------------------------- //
function drawBest() {
  const top = pickDeals(deals, {region: opts.region}, data.scan_date)[0];
  if (!top) {
    const name = (CONTINENTS.find(c => c[0] === opts.region) || [, "anywhere"])[1];
    $("best").innerHTML = `<p class="kicker">Today from Halifax</p><h1>No deals to ${esc(name)} today</h1><p class="facts">Only fares well under their usual price are listed. We check again tomorrow morning.</p>`;
    return;
  }
  const {f, pair, pct} = top;
  $("best").innerHTML = `<p class="kicker">Today's best deal from Halifax</p>
    <h1>${esc(f.city)}</h1>
    <p class="pr"><span class="big">${money(pair.price)}</span><s>${money(f.usual_price)}</s><span class="off">${esc(pct)}% off</span></p>
    <p class="facts">${esc(day(pair.depart))} to ${esc(day(pair.ret))}, ${esc(plural(f.nights, "night"))}. ${esc(stopsText(f.stops))}${f.airline ? " on " + esc(f.airline) : ""}.</p>
    <button type="button" class="cta" data-open="${esc(f.dest)}">See dates and details</button>`;
}

function drawMap() {
  const svg = $("map"), W = svg.clientWidth, H = svg.clientHeight;
  if (!W || !H) return;
  const home = project(44.8808, -63.5086);
  const picks = pickDeals(deals, {region: opts.region}, data.scan_date).filter(d => d.f.lat != null)
    .map(d => ({...d, xy: project(d.f.lat, d.f.lon)}));
  const dots = [...new Map(fares.filter(f => f.lat != null && (!opts.region || continentOf(f) === opts.region)).map(f => [f.dest, project(f.lat, f.lon)])).values()];
  // Zoom to Halifax plus the deals (or, with no deals, to every destination in the region).
  const pts = [home, ...(picks.length ? picks.map(p => p.xy) : dots)];
  const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const phone = W < 700, padX = phone ? 70 : 110, padY = phone ? 34 : 52;
  const s = Math.min((W - 2 * padX) / Math.max(x1 - x0, 200), (H - 2 * padY) / Math.max(y1 - y0, 150), 1.1);
  const ox = W / 2 - (x0 + x1) / 2 * s, oy = H / 2 - (y0 + y1) / 2 * s;
  const at = ([x, y]) => [x * s + ox, y * s + oy];
  const [hx, hy] = at(home);
  // Price tags: try each side of the dot, skipping spots that overlap another tag or the edge.
  const boxes = [[hx - 9, hy - 9, hx + 9, hy + 9]];
  const free = b => b[0] >= 4 && b[2] <= W - 4 && b[1] >= 4 && b[3] <= H - 4 && !boxes.some(o => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]);
  const place = (x, y, w, h) => {
    for (const [l, t] of [[x + 9, y - h / 2], [x - 9 - w, y - h / 2], [x - w / 2, y - h - 9], [x - w / 2, y + 9]]) {
      const b = [l, t, l + w, t + h];
      if (free(b)) { boxes.push(b); return b; }
    }
  };
  const ends = picks.map(p => at(p.xy));
  for (const [x, y] of ends) boxes.push([x - 5, y - 5, x + 5, y + 5]);
  const homeBox = place(hx, hy, 50, 18);
  let lines = "", tags = "";
  picks.forEach((p, i) => {
    const [x, y] = ends[i], cx = (hx + x) / 2, cy = (hy + y) / 2 - Math.hypot(x - hx, y - hy) * .18;
    lines += `<path d="M${hx} ${hy}Q${cx} ${cy} ${x} ${y}"/>`;
    let text = `${p.f.city} ${money(p.pair.price)}`, b = place(x, y, text.length * 7.6 + 18, 26);
    if (!b) { text = money(p.pair.price); b = place(x, y, text.length * 8 + 16, 26); }
    tags += `<circle cx="${x}" cy="${y}" r="5" fill="#ff6b43" stroke="#fff" stroke-width="1.5"/>`;
    if (b) tags += `<g class="tag" role="button" tabindex="0" data-open="${esc(p.f.dest)}" aria-label="${esc(p.f.city)}, ${money(p.pair.price)}"><rect x="${b[0]}" y="${b[1]}" width="${b[2] - b[0]}" height="26" rx="6"/><text x="${(b[0] + b[2]) / 2}" y="${b[1] + 18}" text-anchor="middle">${esc(text)}</text></g>`;
  });
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.innerHTML = `<defs><linearGradient id="fade"><stop stop-color="#fff" stop-opacity="0"/><stop offset=".22" stop-color="#fff"/></linearGradient><mask id="edge"><rect width="${W}" height="${H}" fill="${phone ? "#fff" : "url(#fade)"}"/></mask></defs>
    <g mask="url(#edge)"><path d="${LAND}" transform="translate(${ox} ${oy}) scale(${s})" fill="var(--land)"/>
    <g fill="#bfe0ea" opacity=".55">${dots.map(p => { const [x, y] = at(p); return `<circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="2"/>`; }).join("")}</g></g>
    <g fill="none" stroke="#ff6b43" stroke-width="2.5" stroke-linecap="round">${lines}</g>
    <g class="home"><circle cx="${hx}" cy="${hy}" r="7" fill="#ffc145" stroke="#0b3954" stroke-width="2"/>${homeBox ? `<text x="${homeBox[0]}" y="${homeBox[1] + 14}">Halifax</text>` : ""}</g>${tags}`;
}

function drawStats() {
  const all = pickDeals(deals, {region: opts.region}, data.scan_date);
  const watched = new Set(fares.map(f => f.dest)).size;
  const when = data.updated ? new Date(data.updated).toLocaleString("en-CA", {weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}) : "";
  $("stats").innerHTML = `<span><b>${all.length}</b>${all.length === 1 ? "deal" : "deals"} today</span>
    <span><b>${all.filter(d => d.f.stops === 0).length}</b>nonstop</span>
    <span><b>${watched}</b>places checked</span>${when ? `<span class="when">Prices from ${esc(when)}</span>` : ""}`;
  const known = new Set(fares.filter(f => f.usual_price).map(f => f.dest)).size;
  const old = data.updated && Date.now() - new Date(data.updated) > 36 * 36e5;
  $("notice").hidden = !old && !(watched && known / watched < .6);
  $("notice").textContent = old ? `These prices are from ${when}. The morning scan hasn't run since, so check before you count on them.` :
    `Still learning. We know the usual price for ${known} of ${watched} places so far, and a fare can only be called a deal once we do. Each morning adds more.`;
}

// ---- Deal cards ---------------------------------------------------------------- //
function card({f, pair, pct}) {
  const n = currentPairs(f, data.scan_date).length - 1;
  return `<article class="card">${picture(f)}
    <button type="button" class="open" data-open="${esc(f.dest)}" data-depart="${esc(pair.depart)}">
      <span class="tags"><span class="off">${esc(pct)}% off</span>${f.stops === 0 ? '<span class="ns">Nonstop</span>' : ""}${f.days_listed === 0 ? '<span class="new">New</span>' : ""}</span>
      <span class="city">${esc(f.city)}</span>
      <span class="pr"><span class="big">${money(pair.price)}</span><s>${money(f.usual_price)}</s></span>
      <span>${esc(day(pair.depart))} to ${esc(day(pair.ret))}, ${esc(plural(f.nights, "night"))}</span>
      <span class="foot"><span>${n > 0 ? "+" + plural(n, "more date") : esc(stopsText(f.stops))}</span>${bagIcons(f)}</span>
    </button>${heart(f)}</article>`;
}

function drawDeals() {
  const list = pickDeals(deals, {...opts, saved: opts.saved ? saved : null}, data.scan_date);
  const months = cheapestByMonth(opts.region ? deals.filter(f => continentOf(f) === opts.region) : deals, data.scan_date);
  if (opts.month && !months.some(m => m.month === opts.month && m.price)) opts.month = "";
  $("monthBox").hidden = !months.length;
  $("months").innerHTML = months.map(m => m.price
    ? `<button type="button" data-month="${m.month}" aria-pressed="${opts.month === m.month}"><span>${esc(monthName(m.month, "short"))}</span><span class="big">${money(m.price)}</span><span>${esc(m.city)}</span></button>`
    : `<button type="button" disabled><span>${esc(monthName(m.month, "short"))}</span><span>No deals yet</span></button>`).join("");
  for (const b of $("chips").children) b.setAttribute("aria-pressed", opts[b.dataset.f]);
  const filtered = !!opts.month || opts.nonstop || opts.week || opts.carry || opts.saved || opts.region;
  $("dealsTitle").textContent = (filtered ? `${plural(list.length, "deal")}` : "Deals") + (opts.month ? ` leaving in ${monthName(opts.month)}` : "");
  $("cards").innerHTML = list.map(card).join("") || `<div class="none"><h3>${opts.saved && !saved.size ? "Nothing saved yet" : "No deals match"}</h3>
    <p>${opts.saved && !saved.size ? "Tap the heart on any deal or destination to keep it here. Saved places stay on this device." : "Only fares well under their usual price are listed, so some mornings there's nothing."}</p></div>`;
  $("clear").hidden = !filtered;
  $("bagKey").hidden = !list.length;
  $("bagKey").innerHTML = `Bags, left to right: personal item, carry-on, checked. <span>${bagIcon("carry_on", true)} included</span><span>${bagIcon("carry_on", false)} costs extra</span><span>${bagIcon("carry_on", null)} check first</span>`;
}

// ---- Look up --------------------------------------------------------------------- //
let showAll = false;
function drawLookup() {
  const q = plain($("find").value.trim());
  const best = [...new Map([...fares].sort((a, b) => b.price - a.price).map(f => [f.dest, f])).values()];
  const others = best.filter(f => !deals.some(d => d.dest === f.dest));
  let list = q ? best.filter(f => plain(`${f.city} ${f.country} ${f.dest}`).includes(q)) : others;
  const rank = f => (saved.has(f.dest) ? 1000 : 0) + (f.pct_below ?? -500);
  list.sort((a, b) => q || showAll ? a.city.localeCompare(b.city) : rank(b) - rank(a));
  const total = list.length;
  if (!q && !showAll) list = list.filter((f, i) => i < 6 || saved.has(f.dest));
  $("findNote").textContent = !loaded ? "" : q ? (total ? "" : "Nothing found. We only see places Google shows for about a week's trip, so a missing one may still have flights.") :
    showAll ? `All ${total} places without a deal today.` : "Closest to a deal today:";
  $("found").innerHTML = list.map(f => {
    const v = f.deal ? {tone: "good", text: `Deal: ${f.pct_below}% off`} : verdict(f, data.history_min_days);
    return `<li><button type="button" data-open="${esc(f.dest)}"><b>${esc(f.city)}${saved.has(f.dest) ? " ♥" : ""}</b><b class="r">${money(f.price)}</b>
      <small>${esc(day(f.depart))} to ${esc(day(f.return))}, ${esc(stopsText(f.stops).toLowerCase())}</small><small class="r ${v.tone}">${esc(v.text)}</small></button></li>`;
  }).join("");
  $("findAll").hidden = !!q || !others.length;
  $("findAll").textContent = showAll ? "Show fewer" : `Show all ${others.length} destinations`;
}

// ---- Deal details ------------------------------------------------------------------ //
let open = null;  // {f, pair, month}
function drawSheet() {
  const {f, pair} = open, pct = pctUnder(f, pair.price);
  const isDeal = f.deal && pct >= (data.deal_min_pct || 20);
  const v = verdict({...f, deal: isDeal, pct_below: pct}, data.history_min_days);
  const facts = [
    `<b>${f.stops === 0 ? '<span class="nst">Nonstop</span>' : esc(stopsText(f.stops))}</b>${f.airline ? " on " + esc(f.airline) : ""}${f.duration_min ? ", " + duration(f.duration_min) + " outbound" : ""}`,
    esc(bagWords(f)),
    `About <b>${money(pair.price * 2)}</b> for two`,
    f.deal && f.first_seen ? (f.days_listed === 0 ? "New today" : `Listed ${plural(f.days_listed, "day")}`) : "",
    !isDeal && pct > 0 && f.google_typical ? `Google calls ${money(f.google_typical[0])} to ${money(f.google_typical[1])} typical for this trip` : "",
    pair.approx ? "Airline, stops and bags are from this trip's other dates, so check them on Google." : "",
    pair.seen ? `This price was seen ${day(pair.seen)} and may have changed.` : "",
  ].filter(Boolean);
  $("sheetBody").innerHTML = `<div class="pic">${picture(f)}<h2 id="sheetTitle">${esc(f.city)} ${f.country !== f.city ? `<small>${esc(f.country)}</small>` : ""}</h2>
      <button type="button" class="round x" id="close" aria-label="Close"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5l14 14M19 5L5 19"/></svg></button></div>
    <div class="in"><p class="pr"><span class="big">${money(pair.price)}</span>${f.usual_price ? `<span>usually ${money(f.usual_price)}</span>` : ""}${isDeal ? `<span class="off">${esc(pct)}% off</span>` : `<span class="${v.tone}">${esc(pct == null ? "Usual price not known yet" : v.text)}</span>`}</p>
    <p class="when2">${esc(weekday(pair.depart))} to ${esc(weekday(pair.ret))}, ${esc(plural(f.nights, "night"))}</p>
    <ul class="list">${facts.map(t => `<li>${t}</li>`).join("")}</ul>
    ${calendar()}${trend(f)}
    <div class="acts"><a class="cta" href="${esc(link(f, pair))}" target="_blank" rel="noopener">Open on Google Flights</a>
      <button type="button" class="ghost" id="share">Share</button>
      <button type="button" class="ghost" data-save="${esc(f.dest)}" aria-pressed="${saved.has(f.dest)}">${saved.has(f.dest) ? "Saved" : "Save"}</button></div></div>`;
}

/** Every price we know by departure date. Older data has no full grid, only the deal dates. */
function prices(f) {
  const m = new Map((f.calendar || []).map(([d, price]) => [d, {depart: d, ret: addDays(d, f.nights), price, approx: true}]));
  for (const p of dealPairs(f, data.scan_date)) if (p.main || !m.has(p.depart) || p.price < m.get(p.depart).price) m.set(p.depart, p);
  const seen = f.dates_checked && f.dates_checked < data.scan_date ? f.dates_checked : null;
  for (const p of m.values()) if (!p.main && seen) p.seen = seen;
  return m;
}
function calendar() {
  const {f, pair} = open, all = prices(f);
  if (all.size < 2) return "";
  const keys = [...all.keys()].sort(), months = monthsBetween(monthOf(keys[0]), monthOf(keys[keys.length - 1]));
  const m = open.month, i = months.indexOf(m), low = Math.min(...[...all.values()].map(p => p.price));
  const first = m + "-01", lead = utc(first).getUTCDay();
  let cells = "";
  for (let d = first; monthOf(d) === m; d = addDays(d, 1)) {
    const p = all.get(d), n = Number(d.slice(8));
    if (!p) { cells += `<i>${n}</i>`; continue; }
    const deal = pctUnder(f, p.price) >= (data.deal_min_pct || 20) && (!f.google_typical || p.price <= f.google_typical[0]);
    cells += `<button type="button" data-day="${d}" class="${p.price === low ? "low" : deal ? "d" : ""}"${d === pair.depart ? ' aria-current="date"' : ""} aria-label="Leave ${esc(day(d))}, ${money(p.price)}">${n}<small>${money(p.price)}</small></button>`;
  }
  return `<h3>Pick another day to leave</h3><p class="sub">Prices for ${esc(plural(f.nights, "night"))}. Shaded days are at a deal price${f.dates_checked ? `, as of ${esc(day(f.dates_checked))}` : ""}.</p>
    <div class="calhead"><button type="button" data-step="${esc(months[i - 1] || "")}" ${i > 0 ? "" : "disabled"} aria-label="Previous month">‹</button><span>${esc(monthName(m))}</span><button type="button" data-step="${esc(months[i + 1] || "")}" ${i < months.length - 1 ? "" : "disabled"} aria-label="Next month">›</button></div>
    <div class="cal">${["S", "M", "T", "W", "T", "F", "S"].map(x => `<span aria-hidden="true">${x}</span>`).join("")}${"<i></i>".repeat(lead)}${cells}</div>`;
}
function trend(f) {
  const t = (f.trend || []).filter(p => p[1] > 0);
  if (t.length < 5) return "";
  const W = 520, H = 90, vals = t.map(p => p[1]).concat(f.usual_price || []);
  const lo = Math.min(...vals), span = Math.max(Math.max(...vals) - lo, 1);
  const x = i => 4 + i * (W - 60) / (t.length - 1), y = v => 14 + (1 - (v - lo) / span) * (H - 26);
  return `<h3>Price over the last ${t.length} days</h3><svg class="trend" viewBox="0 0 ${W} ${H}" role="img" aria-label="From ${money(t[0][1])} to ${money(t[t.length - 1][1])}${f.usual_price ? ", usually " + money(f.usual_price) : ""}">
    ${f.usual_price ? `<path d="M4 ${y(f.usual_price)}H${W - 54}" stroke="currentColor" stroke-opacity=".5" stroke-dasharray="5 4"/><text x="${W - 48}" y="${y(f.usual_price) + 4}">Usual</text>` : ""}
    <polyline points="${t.map((p, i) => `${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ")}" fill="none" stroke="#e64a19" stroke-width="2.5" stroke-linejoin="round"/></svg>`;
}

function openSheet(code, depart) {
  const f = byCode(code);
  if (!f) { toast("We don't have a price for that place today."); return false; }
  const main = {depart: f.depart, ret: f.return, price: f.price, main: true, approx: !!f.details_from_other_dates};
  const pair = depart && prices(f).get(depart) || main;
  open = {f, pair, month: monthOf(pair.depart)};
  drawSheet();
  if (!$("sheet").open) { $("sheet").showModal(); document.documentElement.style.overflow = "hidden"; }
  $("sheet").scrollTop = 0;
  return true;
}
// The open deal is in the address (#deal-aua), so it can be shared and Back closes it.
let wanted = null, pushed = false;
function go(code, depart) { wanted = depart; pushed = true; location.hash = "deal-" + code.toLowerCase(); }
function close() { if (pushed) { pushed = false; history.back(); } else location.hash = view === "table" ? "table" : opts.region || "home"; }
async function share() {
  const {f, pair} = open, url = location.href.split("#")[0] + "#deal-" + f.dest.toLowerCase();
  const text = `${f.city} from Halifax for ${money(pair.price)} round trip, ${day(pair.depart)} to ${day(pair.ret)}`;
  try {
    if (navigator.share) await navigator.share({title: "YHZ flight deals", text, url});
    else { await navigator.clipboard.writeText(`${text}\n${url}`); toast("Copied. Paste it in a message."); }
  } catch (e) { if (e.name !== "AbortError") toast("Couldn't share from here."); }
}

// ---- Table ---------------------------------------------------------------------------- //
// key, label, right-aligned number?, hidden on phones?, sort value, cell html
const COLS = [
  ["city", "Destination", 0, 0, r => r.f.city, r => `<button type="button" data-open="${esc(r.f.dest)}" data-depart="${esc(r.p.depart)}">${esc(r.f.city)}</button>`],
  ["pct", "% off", 1, 0, r => r.pct, r => `<span class="pct">${r.pct}%</span>`],
  ["price", "Price", 1, 0, r => r.p.price, r => `<b>${money(r.p.price)}</b>`],
  ["usual", "Usual", 1, 1, r => r.f.usual_price, r => `<span class="dim">${money(r.f.usual_price)}</span>`],
  ["depart", "Leave", 0, 0, r => r.p.depart, r => `<span class="wide">${esc(weekday(r.p.depart))}</span><span class="m">${esc(day(r.p.depart))}</span>`],
  ["ret", "Return", 0, 1, r => r.p.ret, r => esc(weekday(r.p.ret))],
  ["nights", "Nights", 1, 1, r => r.f.nights, r => esc(r.f.nights)],
  ["stops", "Stops", 0, 1, r => r.f.stops ?? 9, r => `<span class="${r.f.stops === 0 ? "nst" : ""}">${esc(stopsText(r.f.stops))}</span>${r.p.approx ? "*" : ""}`],
  ["dur", "Flight time", 1, 1, r => r.f.duration_min ?? 1e5, r => duration(r.f.duration_min) + (r.p.approx ? "*" : "")],
  ["airline", "Airline", 0, 1, r => r.f.airline, r => esc(r.f.airline) + (r.p.approx ? "*" : "")],
  ["carry", "Carry-on", 0, 1, r => carryText(r.f), r => carryText(r.f)],
  ["country", "Country", 0, 1, r => r.f.country, r => esc(r.f.country)],
  ["listed", "Listed", 1, 1, r => r.f.days_listed ?? 999, r => r.f.days_listed == null ? "" : r.f.days_listed ? plural(r.f.days_listed, "day") : "New today"],
  ["seen", "Price from", 0, 1, r => r.p.seen || data.scan_date, r => esc(day(r.p.seen || data.scan_date))],
  ["link", "", 0, 1, null, r => `<a href="${esc(link(r.f, r.p))}" target="_blank" rel="noopener">Google Flights</a>`],
];
const carryText = f => { const c = (f.bags || {}).carry_on; return c == null ? "Check" : c ? "Included" : "Extra"; };
let tSort = store.get("yhz-table-sort", null);
if (!tSort || !COLS.some(c => c[0] === tSort.k && c[4])) tSort = {k: "pct", d: -1};

function tableRows() {
  const q = plain($("q").value.trim()), min = Number($("tPct").value), region = $("tRegion").value, month = $("tMonth").value;
  let rows = [];
  for (const f of deals) {
    if (region && continentOf(f) !== region || $("tNonstop").checked && f.stops !== 0) continue;
    if (q && !plain(`${f.city} ${f.country} ${f.dest} ${f.airline}`).includes(q)) continue;
    const pairs = dealPairs(f, data.scan_date).map(p => ({f, p, pct: pctUnder(f, p.price)})).filter(r => r.pct >= min && (!month || monthOf(r.p.depart) === month));
    const current = pairs.filter(r => !r.p.seen || r.p.price >= f.price);
    rows.push(...($("tBest").checked ? (current.length ? current : pairs).sort((a, b) => a.p.price - b.p.price).slice(0, 1) : pairs));
  }
  const get = COLS.find(c => c[0] === tSort.k)[4];
  return rows.sort((a, b) => {
    const x = get(a), y = get(b);
    return (typeof x === "number" ? x - y : String(x).localeCompare(String(y))) * tSort.d || b.pct - a.pct || a.p.price - b.p.price || a.p.depart.localeCompare(b.p.depart);
  });
}
function drawTable() {
  const rows = tableRows();
  $("hdr").innerHTML = COLS.map(([k, label, num, wide, get]) => {
    const on = k === tSort.k, cls = `${num ? "n " : ""}${wide ? "wide" : ""}`;
    return get ? `<th class="${cls}"${on ? ` aria-sort="${tSort.d > 0 ? "ascending" : "descending"}"` : ""}><button type="button" data-k="${k}">${label}${on ? (tSort.d > 0 ? " ▲" : " ▼") : ""}</button></th>` : `<th class="wide"><span hidden>Link</span></th>`;
  }).join("");
  $("body").innerHTML = rows.map(r => `<tr>${COLS.map(c => `<td class="${c[2] ? "n " : ""}${c[3] ? "wide" : ""}">${c[5](r)}</td>`).join("")}</tr>`).join("") ||
    `<tr><td colspan="${COLS.length}">${loaded ? "No deals match these filters." : "Loading…"}</td></tr>`;
  $("count").textContent = loaded ? `${plural(rows.length, "date pair")} across ${plural(new Set(rows.map(r => r.f.dest)).size, "destination")}` : "";
}
function csv() {
  const head = ["Destination", "Airport", "Country", "Depart", "Return", "Nights", "Price CAD", "Usual CAD", "% off", "Stops", "Flight time", "Airline", "Carry-on", "Price from", "Google Flights"];
  const cell = v => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const lines = [head, ...tableRows().map(({f, p, pct}) => [f.city, f.dest, f.country, p.depart, p.ret, f.nights, p.price, f.usual_price, pct,
    stopsText(f.stops), duration(f.duration_min), f.airline, carryText(f), p.seen || data.scan_date, link(f, p)])];
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob(["\ufeff" + lines.map(l => l.map(cell).join(",")).join("\r\n")], {type: "text/csv"}));  // BOM so Excel reads accents
  a.download = `yhz-deals-${data.scan_date || "today"}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ---- Loading and navigation --------------------------------------------------------------- //
let view = "home";
function draw() { drawBest(); drawStats(); drawMap(); drawDeals(); drawLookup(); drawTable(); }
function fillSelects() {
  const n = id => new Set(deals.filter(f => !id || continentOf(f) === id).map(f => f.dest)).size;
  const here = CONTINENTS.filter(([id]) => fares.some(f => continentOf(f) === id));
  $("region").innerHTML = `<option value="">All destinations (${n()})</option>` + here.map(([id, name]) => `<option value="${id}">${esc(name)} (${n(id)})</option>`).join("");
  const keep = [$("tRegion").value, $("tMonth").value];
  $("tRegion").innerHTML = '<option value="">All continents</option>' + here.map(([id, name]) => `<option value="${id}">${esc(name)}</option>`).join("");
  $("tMonth").innerHTML = '<option value="">Any month</option>' + [...new Set(deals.flatMap(f => dealPairs(f).map(p => monthOf(p.depart))))].sort().map(m => `<option value="${m}">${esc(monthName(m))}</option>`).join("");
  [$("tRegion").value, $("tMonth").value] = keep;
  $("minPct").textContent = data.deal_min_pct || 20;
}
function route() {
  const h = location.hash.slice(1);
  if (h.startsWith("deal-")) {
    if (loaded && !openSheet(h.slice(5), wanted)) history.replaceState(null, "", "#home");
    wanted = null;
    return;
  }
  pushed = false;
  if ($("sheet").open) $("sheet").close();
  view = h === "table" ? "table" : "home";
  if (view === "home") opts.region = CONTINENTS.some(c => c[0] === h) ? h : "";
  $("region").value = opts.region;
  if ($("region").selectedIndex < 0) $("region").value = opts.region = "";
  $("viewHome").hidden = view !== "home";
  $("viewTable").hidden = view !== "table";
  for (const [id, v] of [["tabHome", "home"], ["tabTable", "table"]]) v === view ? $(id).setAttribute("aria-current", "page") : $(id).removeAttribute("aria-current");
  draw();
}
async function load() {
  const r = await fetch("data/deals.json", {cache: "no-store"});
  if (!r.ok) throw new Error(r.status);
  data = await r.json();
  const today = new Date().toLocaleDateString("en-CA");  // hide trips that have left since the scan
  fares = (data.fares || []).filter(f => f && f.price && f.dest && f.depart && f.depart > today);
  deals = fares.filter(f => f.deal && f.usual_price);
  loaded = true;
  fillSelects();
}
async function refresh() {
  $("refresh").classList.add("spin"); $("refresh").disabled = true;
  const before = data.updated;
  try { await load(); route(); if (location.hash.startsWith("#deal-")) draw(); toast(before === data.updated ? "Up to date. The next scan runs around 7 AM." : "New prices loaded."); }
  catch { toast("Couldn't refresh. Check your connection."); }
  $("refresh").classList.remove("spin"); $("refresh").disabled = false;
}

document.addEventListener("click", e => {
  const b = e.target.closest("button,[data-open]");
  if (!b) { if (e.target === $("sheet")) close(); return; }
  const d = b.dataset;
  if (d.open) go(d.open, d.depart);
  else if (d.save) {
    saved.has(d.save) ? saved.delete(d.save) : saved.add(d.save);
    store.set("yhz-saved", [...saved]);
    drawDeals(); drawLookup();
    if ($("sheet").open) { drawSheet(); $("sheet").querySelector("[data-save]").focus(); }
    else document.querySelector(`.heart[data-save="${CSS.escape(d.save)}"]`)?.focus();
    toast(saved.has(d.save) ? "Saved on this device." : "Removed from saved.");
  }
  else if (d.f) { opts[d.f] = !opts[d.f]; drawDeals(); }
  else if (d.month) { opts.month = opts.month === d.month ? "" : d.month; const x = $("months").scrollLeft; drawDeals(); $("months").scrollLeft = x; $("months").querySelector(`[data-month="${d.month}"]`)?.focus(); }
  else if (d.day) { open.pair = prices(open.f).get(d.day); const y = $("sheet").scrollTop; drawSheet(); $("sheet").scrollTop = y; $("sheet").querySelector(`[data-day="${d.day}"]`).focus({preventScroll: true}); }
  else if (d.step) { open.month = d.step; const y = $("sheet").scrollTop; drawSheet(); $("sheet").scrollTop = y; }
  else if (d.k) {
    const numDown = ["pct", "usual"].includes(d.k);
    tSort = d.k === tSort.k ? {k: d.k, d: -tSort.d} : {k: d.k, d: numDown ? -1 : 1};
    store.set("yhz-table-sort", tSort); drawTable(); $("hdr").querySelector(`[data-k="${d.k}"]`).focus();
  }
  else if (b.id === "clear") { Object.assign(opts, {month: "", nonstop: false, week: false, carry: false, saved: false}); opts.region ? location.hash = "home" : drawDeals(); }
  else if (b.id === "findAll") { showAll = !showAll; drawLookup(); }
  else if (b.id === "close") close();
  else if (b.id === "share") share();
  else if (b.id === "csv") csv();
  else if (b.id === "refresh") refresh();
});
$("map").addEventListener("keydown", e => { const t = e.target.closest("[data-open]"); if (t && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); go(t.dataset.open); } });
$("sheet").addEventListener("cancel", e => { e.preventDefault(); close(); });
$("sheet").addEventListener("close", () => { document.documentElement.style.overflow = ""; open = null; });
$("region").addEventListener("change", e => { location.hash = e.target.value || "home"; });
$("sort").value = opts.sort;
$("sort").addEventListener("change", e => { opts.sort = e.target.value; store.set("yhz-sort", opts.sort); drawDeals(); });
$("find").addEventListener("input", drawLookup);
$("filters").addEventListener("input", drawTable);
$("filters").addEventListener("submit", e => e.preventDefault());
addEventListener("hashchange", route);
new ResizeObserver(drawMap).observe($("map"));

load().then(() => {
  const h = location.hash;
  if (h.startsWith("#deal-")) { $("tabHome").setAttribute("aria-current", "page"); draw(); }  // page behind a shared link
  route();
}).catch(err => {
  console.error(err);
  $("best").innerHTML = '<p class="kicker">Something went wrong</p><h1>Couldn\'t load today\'s deals</h1><p class="facts">Check your connection and tap the refresh button.</p>';
});

// Home-screen apps resume without reloading: after 30+ minutes away, load everything fresh.
let hiddenAt = 0;
document.addEventListener("visibilitychange", () => {
  if (document.hidden) hiddenAt = Date.now();
  else if (hiddenAt && Date.now() - hiddenAt > 30 * 60e3) location.reload();
});
if ("serviceWorker" in navigator && isSecureContext) navigator.serviceWorker.register("sw.js").catch(() => {});
}
