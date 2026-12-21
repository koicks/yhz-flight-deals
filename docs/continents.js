// Shared by index.html and table.html: which continent a destination is in.
const EUROPE = new Set(["United Kingdom","Ireland","France","Spain","Portugal","Italy","Germany","Netherlands","Belgium","Switzerland","Austria","Denmark","Norway","Sweden","Finland","Iceland","Greece","Croatia","Czechia","Poland","Hungary","Malta","Türkiye","Turkey","Slovenia","Slovakia","Romania","Bulgaria","Estonia","Latvia","Lithuania","Luxembourg","Montenegro","Albania","Serbia","Bosnia and Herzegovina","North Macedonia","Cyprus","Monaco"]);

const CONTINENTS = [
  ["north-america", "North America", "Canada and the US, from quick hops to the West Coast."],
  ["caribbean-latin-america", "Caribbean & Latin America", "Beaches, all-inclusives and points south."],
  ["europe", "Europe", "Across the Atlantic, often cheaper than flying west."],
  ["asia-middle-east", "Asia & Middle East", "Long-haul trips east."],
  ["africa", "Africa", "Long-haul trips to Africa."],
  ["oceania", "Oceania", "Australia, New Zealand and the Pacific."],
];
const C_BY_COUNTRY = {
  "north-america": ["United States","Canada","Greenland","Saint Pierre and Miquelon","Bermuda"],
  "caribbean-latin-america": ["Mexico","Cuba","Dominican Republic","Jamaica","Bahamas","The Bahamas","Aruba","St. Lucia","Saint Lucia","Barbados","Turks and Caicos Islands","Costa Rica","Puerto Rico","Curaçao","Antigua and Barbuda","Cayman Islands","Belize","Panama","Colombia","Sint Maarten","Grenada","U.S. Virgin Islands","British Virgin Islands","Saint Kitts and Nevis","St. Kitts and Nevis","Guatemala","Honduras","El Salvador","Nicaragua","Brazil","Argentina","Chile","Peru","Ecuador","Uruguay","Paraguay","Bolivia","Venezuela","Trinidad and Tobago","Guadeloupe","Martinique","Haiti","Bonaire","Saint Martin","St. Vincent and the Grenadines","Dominica","Anguilla"],
  "europe": [...EUROPE, "Russia", "Ukraine", "Moldova", "Belarus", "Georgia", "Armenia", "Azerbaijan", "Faroe Islands", "Gibraltar", "Andorra", "San Marino", "Liechtenstein", "Kosovo"],
  "africa": ["Nigeria","Ghana","Morocco","Egypt","Kenya","South Africa","Ethiopia","Senegal","Tanzania","Tunisia","Algeria","Côte d'Ivoire","Cape Verde","Cabo Verde","Rwanda","Uganda","Cameroon","Mauritius","Seychelles","Namibia","Zimbabwe","Zambia","Madagascar","Liberia","Sierra Leone","Gambia","Togo","Benin","Angola"],
  "oceania": ["Australia","New Zealand","Fiji","French Polynesia","Samoa","Tonga","Vanuatu","New Caledonia","Cook Islands","Guam"],
};
const C_LOOKUP = {};
for (const [k, list] of Object.entries(C_BY_COUNTRY)) for (const c of list) C_LOOKUP[c] = k;
function continentOf(f) {
  if (C_LOOKUP[f.country]) return C_LOOKUP[f.country];
  const {lat, lon} = f;
  if (lat == null || lon == null) return "asia-middle-east";
  if (lon < -30) return lat > 24 ? "north-america" : "caribbean-latin-america";
  if (lon > 110 && lat < 0) return "oceania";
  if (lon < 60 && lat > 35) return "europe";
  if (lon < 52 && lat < 33 && !(lon > 34 && lat > 12)) return "africa";
  return "asia-middle-east";
}
