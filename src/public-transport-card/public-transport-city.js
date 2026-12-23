// ── The city under the network map ───────────────────────────────────────────────────────────────────────────────────
// Water, parks, main streets and railways in flat pale tints, drawn from the vector tiles Home Assistant serves itself
// for its own map (OpenStreetMap, Shortbread schema, since Home Assistant 2026.12): the card asks Home Assistant, which
// asks OpenStreetMap. On an older Home Assistant, or when the tiles do not come, there is no city and the map stays.

// A tile covers between this many pixels and twice as many; a view asks for so many tiles at most.
var TRANSPORT_CITY_TILE = 400;
var TRANSPORT_CITY_TILES = 16;
var TRANSPORT_CITY_ZOOM = 14;
// The tiles kept in memory, for all the cards of the page.
var TRANSPORT_CITY_KEPT = 48;
var TRANSPORT_CITY_CACHE = new Map();
// What is kept of a tile: for a layer and a kind of feature, the class it is drawn with (`*`: any kind).
var TRANSPORT_CITY_CLASSES = {
  ocean: { '*': 'water' },
  water_polygons: { '*': 'water' },
  water_lines: { river: 'river', canal: 'river' },
  land: Object.fromEntries(['forest', 'park', 'garden', 'grass', 'grassland', 'golf_course', 'village_green', 'recreation_ground', 'cemetery', 'grave_yard', 'meadow', 'heath', 'scrub', 'wood'].map((k) => [k, 'green'])),
  streets: { motorway: 'major', trunk: 'major', primary: 'street', secondary: 'minor', tertiary: 'small', rail: 'rail', light_rail: 'rail', narrow_gauge: 'rail', monorail: 'rail' },
};
// The classes in drawing order, and the pixels per kilometre from which the finer streets show.
var TRANSPORT_CITY_ORDER = ['green', 'water', 'river', 'small', 'minor', 'street', 'major', 'rail'];
var TRANSPORT_CITY_FROM = { minor: 14, small: 45 };

// Longitude and latitude on the square world of web maps (0 to 1, from the north-west).
export function transportMercator(lat, lon) {
  var s = Math.sin((Math.max(-85, Math.min(85, lat)) * Math.PI) / 180);
  return [(lon + 180) / 360, 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)];
}

// The fields of a protocol buffer message: [number, value], a value being a number or the bytes of a nested message.
function transportProto(bytes) {
  var out = [];
  var at = 0;
  var varint = () => {
    var value = 0;
    var shift = 1;
    for (;;) {
      if (at >= bytes.length) throw new Error('truncated tile');
      var b = bytes[at++];
      value += (b & 127) * shift;
      if (b < 128) return value;
      shift *= 128;
    }
  };
  while (at < bytes.length) {
    var tag = varint();
    var type = tag & 7;
    if (type === 0) out.push([tag >> 3, varint()]);
    else if (type === 2) {
      var size = varint();
      out.push([tag >> 3, bytes.subarray(at, at + size)]);
      at += size;
    } else if (type === 1) at += 8;
    else if (type === 5) at += 4;
    else throw new Error('unreadable tile');
  }
  return out;
}

function transportVarints(bytes) {
  var out = [];
  var value = 0;
  var shift = 1;
  for (var b of bytes) {
    value += (b & 127) * shift;
    if (b < 128) {
      out.push(value);
      value = 0;
      shift = 1;
    } else shift *= 128;
  }
  return out;
}

// The lines and rings of a feature, as flat lists of coordinates between 0 and 1 across the tile.
function transportCityParts(codes, extent) {
  var parts = [];
  var x = 0;
  var y = 0;
  var i = 0;
  while (i < codes.length) {
    var command = codes[i] & 7;
    var count = codes[i++] >> 3;
    if (command === 7) continue;
    for (; count > 0 && i + 1 < codes.length; count--) {
      x += (codes[i] >>> 1) ^ -(codes[i] & 1);
      y += (codes[i + 1] >>> 1) ^ -(codes[i + 1] & 1);
      i += 2;
      if (command === 1) parts.push([]);
      parts[parts.length - 1].push(x / extent, y / extent);
    }
  }
  return parts;
}

// A vector tile, cut down to what the city is drawn with: the parts by class.
export function transportCityTile(bytes) {
  var text = new TextDecoder();
  var out = {};
  for (var [field, layer] of transportProto(bytes)) {
    if (field !== 3) continue;
    var fields = transportProto(layer);
    var kinds = TRANSPORT_CITY_CLASSES[text.decode(fields.find((f) => f[0] === 1)?.[1])];
    if (!kinds) continue;
    var key = fields.filter((f) => f[0] === 3).findIndex((f) => text.decode(f[1]) === 'kind');
    var values = fields.filter((f) => f[0] === 4).map((f) => transportProto(f[1]).find((v) => v[0] === 1)?.[1]);
    var extent = fields.find((f) => f[0] === 5)?.[1] || 4096;
    for (var [kind, feature] of fields) {
      if (kind !== 2) continue;
      var parts = transportProto(feature);
      var tags = transportVarints(parts.find((f) => f[0] === 2)?.[1] || []);
      var at = tags.findIndex((v, i) => i % 2 === 0 && v === key);
      var name = at >= 0 && values[tags[at + 1]] ? text.decode(values[tags[at + 1]]) : '';
      var cls = kinds[name] || kinds['*'];
      if (cls) (out[cls] = out[cls] || []).push(...transportCityParts(transportVarints(parts.find((f) => f[0] === 4)?.[1] || []), extent));
    }
  }
  return out;
}

// The tiles under a view { left, top, scale } (the world's place of its corner, the pixels across the world) of a size.
export function transportCityTiles(view, width, height) {
  var z = Math.max(0, Math.min(TRANSPORT_CITY_ZOOM, Math.floor(Math.log2(view.scale / TRANSPORT_CITY_TILE))));
  for (;; z--) {
    var n = Math.pow(2, z);
    var span = (from, size) => [Math.max(0, Math.floor(from * n)), Math.min(n - 1, Math.floor((from + size / view.scale) * n))];
    var [x0, x1] = span(view.left, width);
    var [y0, y1] = span(view.top, height);
    if (z === 0 || (x1 - x0 + 1) * (y1 - y0 + 1) <= TRANSPORT_CITY_TILES) break;
  }
  var out = [];
  for (var x = x0; x <= x1; x++) for (var y = y0; y <= y1; y++) out.push({ z: z, x: x, y: y });
  return out;
}

// The city as SVG paths, one per class, without the points closer than this to the one before nor the parks and ponds
// smaller than that (pixels), nor what is further out of the view than a finger drags it: the drawing stays light, and
// quiet under the plan.
var TRANSPORT_CITY_STEP = 2;
var TRANSPORT_CITY_SMALL = 7;
var TRANSPORT_CITY_AROUND = 150;
export function transportCityPaths(tiles, view, width, kilometre) {
  var paths = {};
  for (var { z, x, y, parts } of tiles) {
    var size = view.scale / Math.pow(2, z);
    var left = x * size - view.left * view.scale;
    var top = y * size - view.top * view.scale;
    for (var cls of TRANSPORT_CITY_ORDER) {
      if (!parts[cls] || kilometre < (TRANSPORT_CITY_FROM[cls] || 0)) continue;
      var area = cls === 'green' || cls === 'water';
      var out = (paths[cls] = paths[cls] || []);
      for (var part of parts[cls]) {
        var d = '';
        var count = 0;
        var px = Infinity;
        var py = Infinity;
        var [west, north, east, south] = [Infinity, Infinity, -Infinity, -Infinity];
        for (var i = 0; i < part.length; i += 2) {
          var cx = left + part[i] * size;
          var cy = top + part[i + 1] * size;
          var last = i === part.length - 2;
          if (Math.abs(cx - px) + Math.abs(cy - py) < (last && !area ? 0.1 : TRANSPORT_CITY_STEP)) continue;
          d += `${count++ ? 'L' : 'M'}${cx.toFixed(1)} ${cy.toFixed(1)}`;
          west = Math.min(west, cx);
          east = Math.max(east, cx);
          north = Math.min(north, cy);
          south = Math.max(south, cy);
          px = cx;
          py = cy;
        }
        if (east < -TRANSPORT_CITY_AROUND || south < -TRANSPORT_CITY_AROUND || west > width + TRANSPORT_CITY_AROUND || north > view.height + TRANSPORT_CITY_AROUND) continue;
        if (area && Math.max(east - west, south - north) < TRANSPORT_CITY_SMALL) continue;
        if (count > (area ? 2 : 1)) out.push(area ? `${d}Z` : d);
      }
    }
  }
  return TRANSPORT_CITY_ORDER.filter((c) => paths[c]?.length).map((c) => `<path class="${c}" d="${paths[c].join('')}"/>`).join('');
}

// The tiles of a view, from memory or from Home Assistant (null when it has none to give). `ask` gives the token of the
// tiles, `get` fetches; a tile that does not come is left out.
export async function transportCityLoad(tiles, ask, get) {
  var token = null;
  var key = (tile) => `${tile.z}/${tile.x}/${tile.y}`;
  if (tiles.some((tile) => !TRANSPORT_CITY_CACHE.has(key(tile)))) token = (await ask()).token;
  var found = await Promise.all(
    tiles.map(async (tile) => {
      var parts = TRANSPORT_CITY_CACHE.get(key(tile));
      if (!parts) {
        try {
          var answer = await get(`/api/map_tiles/vector/${key(tile)}.mvt`, { headers: { 'X-Map-Tiles-Token': token } });
          if (!answer.ok) return null;
          parts = transportCityTile(new Uint8Array(await answer.arrayBuffer()));
        } catch {
          return null;
        }
      }
      // The last ones used are the last ones forgotten.
      TRANSPORT_CITY_CACHE.delete(key(tile));
      TRANSPORT_CITY_CACHE.set(key(tile), parts);
      return Object.assign({ parts: parts }, tile);
    }),
  );
  while (TRANSPORT_CITY_CACHE.size > TRANSPORT_CITY_KEPT) TRANSPORT_CITY_CACHE.delete(TRANSPORT_CITY_CACHE.keys().next().value);
  found = found.filter(Boolean);
  return found.length ? found : null;
}
