// Drawn scenes behind each destination: shown while its photo loads, or instead of it when there is none.
"use strict";
const SCENES = {
  beach: () => `<linearGradient id="A" x2="0" y2="1"><stop stop-color="#2aa7c9"/><stop offset="1" stop-color="#bfeae2"/></linearGradient>
    <rect width="400" height="300" fill="url(#A)"/><circle cx="292" cy="74" r="30" fill="#fff3c4"/>
    <path d="M0 150h400v90H0z" fill="#0f8ba8"/><path d="M0 176q50-9 100 0t100 0 100 0 100 0v70H0z" fill="#1aa3b8"/>
    <path d="M0 206q60-12 130-2t150-4 120 4v96H0z" fill="#8fdcd3"/><path d="M0 222q90-16 190 2t210-8v84H0z" fill="#f2d9a2"/>
    <path d="M0 262q120-24 260 2t140 2v34H0z" fill="#e3c07c"/>
    <path d="M84 270q-6-78 26-142l9 4q-28 62-20 138z" fill="#6d4a2f"/>
    <g fill="#14614b"><path d="M114 128q-46-34-92 2 48-12 92-2z"/><path d="M114 128q-36 0-62 48 26-32 62-48z"/><path d="M114 128q24-44 82-30-46 4-82 30z"/><path d="M114 128q50-6 72 40-28-32-72-40z"/><path d="M114 128q-14-46-60-56 40 22 60 56z"/></g>`,
  city: () => `<linearGradient id="A" x2="0" y2="1"><stop stop-color="#274b7a"/><stop offset="1" stop-color="#f3a66b"/></linearGradient>
    <rect width="400" height="300" fill="url(#A)"/><circle cx="300" cy="150" r="34" fill="#ffd9a0"/>
    <path d="M0 176h34v-34h30v22h28v-52h26v40h30v-24h34v44h26v-66h24v50h34v-30h30v44h30v-22h34v26h40v130H0z" fill="#8a6a86"/>
    <path d="M0 214h26v-60h40v36h22v-88l16-18 16 18v78h34v-46h44v60h28v-96h36v70h28v-34h42v48h30v-26h38v144H0z" fill="#2b3458"/>
    <g fill="#ffd58a"><path d="M36 166h6v8h-6zM50 182h6v8h-6zM98 118h6v8h-6zM98 142h6v8h-6zM110 160h6v8h-6zM166 160h6v8h-6zM182 178h6v8h-6zM238 128h6v8h-6zM252 150h6v8h-6zM238 172h6v8h-6zM302 160h6v8h-6zM318 182h6v8h-6zM364 184h6v8h-6z"/></g>
    <path d="M0 246h400v54H0z" fill="#1b2747"/><path d="M270 256h60v4h-60zM280 268h40v3h-40zM40 262h70v3H40z" fill="#f3a66b" opacity=".6"/>`,
  oldtown: () => `<linearGradient id="A" x2="0" y2="1"><stop stop-color="#6aa9cf"/><stop offset="1" stop-color="#fbe3c4"/></linearGradient>
    <rect width="400" height="300" fill="url(#A)"/><path d="M0 196q80-50 170-22t230-24v150H0z" fill="#9dbb95"/>
    <path d="M286 214v-94l15-52 15 52v94z" fill="#c9a27c"/><path d="M301 68l15 52v94h-13z" fill="#a37c5c"/><path d="M282 120h38l-19-54z" fill="#7a3f35"/><circle cx="301" cy="138" r="8" fill="#fff3da"/>
    <g><path d="M20 230v-62h62v62z" fill="#e8b37d"/><path d="M12 170l39-32 39 32z" fill="#b4492f"/><path d="M82 230v-82h54v82z" fill="#f2d3a3"/><path d="M75 150l34-30 34 30z" fill="#c75a38"/><path d="M136 230v-54h70v54z" fill="#dd9470"/><path d="M128 178l43-30 43 30z" fill="#9c3d2a"/><path d="M206 230v-74h56v74z" fill="#f0c48d"/><path d="M198 158l36-30 36 30z" fill="#bb4f32"/><path d="M322 230v-66h58v66z" fill="#eab98b"/><path d="M314 166l37-30 37 30z" fill="#b4492f"/></g>
    <g fill="#5a4a5c"><path d="M36 186h10v16H36zM56 186h10v16H56zM96 166h10v16H96zM114 166h10v16h-10zM154 192h10v14h-10zM178 192h10v14h-10zM220 174h10v16h-10zM240 174h10v16h-10zM340 182h10v16h-10zM358 182h10v16h-10z"/></g>
    <path d="M0 228h400v72H0z" fill="#3f7f93"/><path d="M0 228h400v9H0z" fill="#d9c5a5"/><path d="M40 256h90v3H40zM190 266h110v3H190zM90 280h70v3H90z" fill="#fbe3c4" opacity=".55"/>`,
  north: () => `<linearGradient id="A" x2="0" y2="1"><stop stop-color="#143a5c"/><stop offset="1" stop-color="#9ed0cf"/></linearGradient>
    <rect width="400" height="300" fill="url(#A)"/><path d="M-10 92q90-66 200-26t220-46v36q-110 62-220 34T-10 132z" fill="#6fe0b4" opacity=".5"/>
    <path d="M0 210l70-82 44 44 62-96 74 104 46-54 104 90v90H0z" fill="#56809a"/><path d="M176 76l34 48-20 6-14-12-18 14-12-10zM70 128l22 22-14 6-20-10zM296 126l26 24-18 2-22-6z" fill="#f4fbff"/>
    <path d="M0 236q110-28 210-8t190-10v82H0z" fill="#e6f2f5"/><path d="M0 262q130-20 240-2t160-4v44H0z" fill="#c3dbe4"/>
    <g fill="#1d4a4d"><path d="M50 262l18-54 18 54zM88 268l14-42 14 42zM320 262l18-56 18 56zM356 270l13-40 13 40z"/></g>`,
  desert: () => `<linearGradient id="A" x2="0" y2="1"><stop stop-color="#c65a4b"/><stop offset="1" stop-color="#fbd08f"/></linearGradient>
    <rect width="400" height="300" fill="url(#A)"/><circle cx="110" cy="122" r="36" fill="#ffeec2"/>
    <path d="M150 214v-40q0-44 44-58l4-16 4 16q44 14 44 58v40z" fill="#8a3f47"/><path d="M198 100l4 16q44 14 44 58v40h-24q6-70-24-114z" fill="#6d2f3d"/>
    <path d="M132 214v-94l8-22 8 22v94zM250 214v-94l8-22 8 22v94z" fill="#7a3742"/>
    <path d="M0 222q100-34 210-8t190-14v100H0z" fill="#e59a55"/><path d="M0 258q140-34 250-4t150-10v56H0z" fill="#c9743f"/>`,
};
let artId = 0;
function art(f) {
  const c = continentOf(f);
  const scene = f.lat > 58 ? "north" : c === "caribbean-latin-america" || c === "oceania" ? "beach" :
    c === "north-america" ? (f.lat < 29 ? "beach" : "city") : c === "europe" ? "oldtown" : "desert";
  const id = "art" + ++artId;  // each copy needs its own gradient id
  return `<svg class="art" viewBox="0 0 400 300" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${SCENES[scene]().replace(/id="A"/, `id="${id}"`).replace(/url\(#A\)/, `url(#${id})`)}</svg>`;
}
