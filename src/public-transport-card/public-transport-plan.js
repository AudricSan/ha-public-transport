// ── The drawing of the network map ───────────────────────────────────────────────────────────────────────────────────
// The network as a metro plan laid on its city: the stations stay near their true places, the lines run along eight
// directions where the places allow it, side by side where they share their way, with rounded bends; interchanges are
// capsules with a dot per line. Everything is in pixels of the card. Pure functions, tested on their own.
import { transportMercator } from "./public-transport-city.js";

// The room round the network, how far a station may be moved from its true place, the width of a line and the distance
// between two lines side by side, the most a bend is rounded.
var TRANSPORT_PLAN_PAD = 34;
var TRANSPORT_PLAN_SHIFT = 9;
export var TRANSPORT_PLAN_LINE = 5;
var TRANSPORT_PLAN_GAP = 6;
var TRANSPORT_PLAN_BEND = 8;
// Stations of one name closer than this (metres) are one interchange.
var TRANSPORT_PLAN_NEAR = 600;
// The colours of the lines the network gives none to.
var TRANSPORT_PLAN_COLORS = ['#0b7fab', '#d9480f', '#2b8a3e', '#862e9c', '#c2255c', '#5f3dc4', '#8a6100', '#087f5b'];

// The colour of a line alone: its own, or the first of ours.
export function transportPlanColor(line) {
  return /^#[0-9a-f]{6}$/i.test(line?.color || '') ? line.color : TRANSPORT_PLAN_COLORS[0];
}

// The colour of each line by its id: its own, or the one of ours the least used and the furthest from the others. The
// lines are taken by id, so that a line keeps its colour whatever their order (which follows the trains on their way).
export function transportPlanColors(lines) {
  var rgb = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  var apart = (a, b) => Math.hypot(...rgb(a).map((v, i) => v - rgb(b)[i]));
  var out = {};
  var bare = lines.filter((l) => {
    var color = transportPlanColor(l);
    if (color !== l.color) return true;
    out[l.id] = color;
    return false;
  });
  var own = Object.values(out);
  var given = [];
  for (var line of bare.sort((a, b) => (a.id < b.id ? -1 : 1))) {
    var used = own.concat(given);
    var ranked = TRANSPORT_PLAN_COLORS.map((c) => ({ color: c, times: given.filter((g) => g === c).length, far: Math.min(1000, ...used.map((u) => apart(c, u))) }));
    ranked.sort((a, b) => a.times - b.times || b.far - a.far);
    given.push((out[line.id] = ranked[0].color));
  }
  return out;
}

function transportPlanMetres(a, b) {
  return 111195 * Math.hypot(b.lat - a.lat, (b.lon - a.lon) * Math.cos((a.lat * Math.PI) / 180));
}

// The places of the map: the stations, those of one name (in either language) a short walk apart being one place
// (platforms, the stations of two lines or two companies). A station with no coordinates takes a place between its neighbours along a line (one with
// a neighbour on one side only is left out). Returns { list, of: place by station id }.
export function transportPlanPlaces(stations, paths) {
  var list = [];
  var of = {};
  var byName = new Map();
  var add = (s, lat, lon) => {
    var names = [s.name, s.second].filter(Boolean).map((n) => n.toLowerCase().replace(/[\s\-・.'’]/g, ''));
    var found = names.flatMap((n) => byName.get(n) || []).find((p) => transportPlanMetres(p, { lat, lon }) < TRANSPORT_PLAN_NEAR);
    if (!found) {
      found = { id: s.id, name: s.name, second: null, lat: lat, lon: lon, count: 0 };
      list.push(found);
    }
    for (var name of names) byName.set(name, [...new Set(byName.get(name)).add(found)]);
    found.lat += (lat - found.lat) / ++found.count;
    found.lon += (lon - found.lon) / found.count;
    found.second = found.second || s.second || null;
    of[s.id] = found;
  };
  var byId = {};
  for (var s of stations) {
    byId[s.id] = s;
    if (Number.isFinite(s.lat) && Number.isFinite(s.lon)) add(s, s.lat, s.lon);
  }
  var known = Object.assign({}, of);
  for (var path of paths) {
    var from = -1;
    path.forEach((id, i) => {
      if (!known[id]) return;
      for (var k = from + 1; from >= 0 && k < i; k++) {
        if (of[path[k]] || !byId[path[k]]) continue;
        var f = (k - from) / (i - from);
        var a = known[path[from]];
        add(byId[path[k]], a.lat + (known[id].lat - a.lat) * f, a.lon + (known[id].lon - a.lon) * f);
      }
      from = i;
    });
  }
  return { list: list, of: of };
}

// The view that holds every place in a drawing of this width: the world's place of its corner, the pixels across the
// world, and the height of the drawing (between two shares of the width, and no more than `tallest`).
export function transportPlanFit(places, width, tallest) {
  var points = places.map((p) => transportMercator(p.lat, p.lon));
  var low = (i) => points.reduce((m, p) => Math.min(m, p[i]), Infinity);
  var high = (i) => points.reduce((m, p) => Math.max(m, p[i]), -Infinity);
  var box = [low(0), low(1), high(0), high(1)];
  // A single station: a view of a few kilometres.
  var span = [Math.max(box[2] - box[0], 1e-4), Math.max(box[3] - box[1], 1e-4)];
  var room = width - 2 * TRANSPORT_PLAN_PAD;
  var height = Math.round(Math.max(width * 0.55, Math.min(width * 1.15, tallest, (span[1] * room) / span[0] + 2 * TRANSPORT_PLAN_PAD)));
  var scale = Math.min(room / span[0], (height - 2 * TRANSPORT_PLAN_PAD) / span[1]);
  return { left: (box[0] + box[2] - width / scale) / 2, top: (box[1] + box[3] - height / scale) / 2, scale: scale, height: height };
}

// The view closer or further by `factor` round the point (x, y) of the drawing, never further than `fit`, nor closer
// than a few streets, its middle always within the network's.
export function transportPlanZoom(view, fit, factor, x, y, width) {
  var scale = Math.max(fit.scale, Math.min(Math.max(fit.scale, 4e7), view.scale * factor));
  if (scale === fit.scale) return Object.assign({}, fit);
  return transportPlanHold({ left: view.left + x / view.scale - x / scale, top: view.top + y / view.scale - y / scale, scale: scale, height: fit.height }, fit, width);
}

// How a drawing made for one view is moved to stand in another, as an SVG transform.
export function transportPlanShift(from, to) {
  var s = to.scale / from.scale;
  return `matrix(${s} 0 0 ${s} ${((from.left - to.left) * to.scale).toFixed(1)} ${((from.top - to.top) * to.scale).toFixed(1)})`;
}

export function transportPlanHold(view, fit, width) {
  var hold = (at, size, from) => Math.max(from, Math.min(from + size / fit.scale - size / view.scale, at));
  return Object.assign({}, view, { left: hold(view.left, width, fit.left), top: hold(view.top, fit.height, fit.top) });
}

// The places moved a little so that the lines run along eight directions: each stretch turns to the nearest one (that of
// the line over its neighbours, so that a line stays straight over several stations), each place is held to its own.
function transportPlanSnap(points, edges) {
  var at = points.map((p) => p.slice());
  for (var round = 0; round < 60; round++) {
    var move = at.map(() => [0, 0, 0]);
    for (var e of edges) {
      var a = at[e.a];
      var b = at[e.b];
      var off = ((b[0] - a[0]) * -e.dir[1] + (b[1] - a[1]) * e.dir[0]) / 2;
      var shift = [-e.dir[1] * off, e.dir[0] * off];
      for (var [i, sign] of [[e.a, 1], [e.b, -1]]) {
        move[i][0] += shift[0] * sign;
        move[i][1] += shift[1] * sign;
        move[i][2]++;
      }
    }
    at.forEach((p, i) => {
      if (!move[i][2]) return;
      var dx = (p[0] + move[i][0] / move[i][2] - points[i][0]) * 0.97;
      var dy = (p[1] + move[i][1] / move[i][2] - points[i][1]) * 0.97;
      var far = Math.max(1, Math.hypot(dx, dy) / TRANSPORT_PLAN_SHIFT);
      p[0] = points[i][0] + dx / far;
      p[1] = points[i][1] + dy / far;
    });
  }
  return at;
}

function transportPlanDirection(a, b) {
  var turn = (Math.round(Math.atan2(b[1] - a[1], b[0] - a[0]) / (Math.PI / 4)) * Math.PI) / 4;
  return [Math.cos(turn), Math.sin(turn)];
}

// Where a line passes a place: on its own side of the shared way before and after (their crossing, or halfway when they
// are nearly in line or the crossing is far).
function transportPlanJoint(p, before, after) {
  var one = before || after;
  var other = after || before;
  var a = [p[0] + one[0], p[1] + one[1]];
  var b = [p[0] + other[0], p[1] + other[1]];
  var half = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  var cross = one[2] * other[3] - one[3] * other[2];
  if (Math.abs(cross) < 0.2) return half;
  var t = ((b[0] - a[0]) * other[3] - (b[1] - a[1]) * other[2]) / cross;
  var c = [a[0] + one[2] * t, a[1] + one[3] * t];
  return Math.hypot(c[0] - p[0], c[1] - p[1]) > 4 * TRANSPORT_PLAN_GAP ? half : c;
}

// A polyline with its bends rounded, as an SVG path.
export function transportPlanPath(points) {
  var f = (p) => `${p[0].toFixed(1)} ${p[1].toFixed(1)}`;
  var d = `M${f(points[0])}`;
  for (var i = 1; i < points.length - 1; i++) {
    var [a, b, c] = [points[i - 1], points[i], points[i + 1]];
    var toward = (o) => {
      var length = Math.hypot(o[0] - b[0], o[1] - b[1]) || 1;
      var cut = Math.min(TRANSPORT_PLAN_BEND, length / 2) / length;
      return [b[0] + (o[0] - b[0]) * cut, b[1] + (o[1] - b[1]) * cut];
    };
    d += `L${f(toward(a))}Q${f(b)} ${f(toward(c))}`;
  }
  return `${d}L${f(points[points.length - 1])}`;
}

// The plan of the lines over the places, in a view: the place of each station on each line (`at`), the tracks (`d` and
// their points, by line), the stops (a place with where each of its lines passes) and the ends of the lines.
export function transportPlanLayout(lines, places, view) {
  var index = new Map(places.list.map((p, i) => [p, i]));
  var points = places.list.map((p) => {
    var w = transportMercator(p.lat, p.lon);
    return [(w[0] - view.left) * view.scale, (w[1] - view.top) * view.scale];
  });
  var runs = [];
  var edges = new Map();
  var key = (a, b) => (a < b ? `${a}|${b}` : `${b}|${a}`);
  lines.forEach((line, l) => {
    for (var path of line.paths) {
      var stops = path.filter((id) => places.of[id]).map((id) => index.get(places.of[id])).filter((p, i, all) => p !== all[i - 1]);
      if (stops.length < 2) continue;
      runs.push({ line: l, stops: stops });
      for (var i = 1; i < stops.length; i++) {
        var [a, b] = [stops[i - 1], stops[i]];
        // The first line of a stretch gives it its way, which tells the sides of the others.
        if (!edges.has(key(a, b))) edges.set(key(a, b), { a: a, b: b, lines: [], dir: transportPlanDirection(points[stops[Math.max(0, i - 2)]], points[stops[Math.min(stops.length - 1, i + 1)]]) });
        var edge = edges.get(key(a, b));
        if (!edge.lines.includes(l)) edge.lines.push(l);
      }
    }
  });
  var spots = transportPlanSnap(points, [...edges.values()]);
  // The side of a line along a stretch: [offset x, offset y, direction x, direction y].
  var side = (l, a, b) => {
    var e = edges.get(key(a, b));
    var [p, q] = [spots[e.a], spots[e.b]];
    var length = Math.hypot(q[0] - p[0], q[1] - p[1]) || 1;
    var dir = [(q[0] - p[0]) / length, (q[1] - p[1]) / length];
    var off = (e.lines.indexOf(l) - (e.lines.length - 1) / 2) * TRANSPORT_PLAN_GAP;
    return [-dir[1] * off, dir[0] * off, dir[0], dir[1]];
  };
  var passed = places.list.map(() => new Map());
  var tracks = [];
  var ends = [];
  for (var { line: l, stops } of runs) {
    var track = stops.map((s, i) => transportPlanJoint(spots[s], i ? side(l, stops[i - 1], s) : null, i < stops.length - 1 ? side(l, s, stops[i + 1]) : null));
    stops.forEach((s, i) => {
      if (!passed[s].has(l)) passed[s].set(l, track[i]);
    });
    tracks.push({ line: l, points: track, d: transportPlanPath(track) });
    for (var [end, next] of [[0, 1], [stops.length - 1, stops.length - 2]]) {
      if (!ends.some((o) => o.line === l && o.stop === stops[end])) ends.push({ line: l, stop: stops[end], from: track[next], to: track[end] });
    }
  }
  // An end that another track of the line passes through is a junction, not the end of the line.
  ends = ends.filter((e) => new Set([...edges.values()].filter((x) => x.lines.includes(e.line) && (x.a === e.stop || x.b === e.stop)).map((x) => (x.a === e.stop ? x.b : x.a))).size === 1);
  var at = lines.map((_, l) => {
    var out = {};
    for (var id in places.of) {
      var i = index.get(places.of[id]);
      out[id] = passed[i].get(l) || spots[i];
    }
    return out;
  });
  return { at: at, tracks: tracks, ends: ends, stops: places.list.map((p, i) => ({ place: p, x: spots[i][0], y: spots[i][1], lines: [...passed[i].entries()].map(([l, q]) => ({ line: l, x: q[0], y: q[1] })) })) };
}

// The capsule of an interchange: a dot per line in a row, across the lines where they run side by side.
export function transportPlanCapsule(stop) {
  var n = stop.lines.length;
  var axis = [1, 0];
  var far = 3;
  for (var a of stop.lines) {
    for (var b of stop.lines) {
      var length = Math.hypot(b.x - a.x, b.y - a.y);
      if (length > far) {
        far = length;
        axis = [(b.x - a.x) / length, (b.y - a.y) / length];
      }
    }
  }
  var cx = stop.lines.reduce((sum, p) => sum + p.x, 0) / n;
  var cy = stop.lines.reduce((sum, p) => sum + p.y, 0) / n;
  return stop.lines
    .slice()
    .sort((p, q) => (p.x - q.x) * axis[0] + (p.y - q.y) * axis[1])
    .map((p, i) => ({ line: p.line, x: cx + axis[0] * (i - (n - 1) / 2) * TRANSPORT_PLAN_GAP * 1.35, y: cy + axis[1] * (i - (n - 1) / 2) * TRANSPORT_PLAN_GAP * 1.35 }));
}

// Whether the segment between two points passes through a box [left, top, right, bottom].
function transportPlanCrosses(a, b, box) {
  var from = 0;
  var to = 1;
  for (var i of [0, 1]) {
    var d = b[i] - a[i];
    var near = box[i] - a[i];
    var far = box[i + 2] - a[i];
    if (!d) {
      if (near > 0 || far < 0) return false;
      continue;
    }
    from = Math.max(from, Math.min(near / d, far / d));
    to = Math.min(to, Math.max(near / d, far / d));
  }
  return from < to;
}

// The width a text takes, about (a Japanese or Chinese character is a square).
export function transportPlanWide(text, size) {
  return Array.from(text).reduce((sum, ch) => sum + (ch.charCodeAt(0) > 0x2e7f ? 1 : 0.6), 0) * size;
}

function transportPlanFree(box, id, taken, width, height) {
  if (box[0] < 2 || box[1] < 2 || box[2] > width - 2 || box[3] > height - 2) return false;
  return !taken.some((o) => (id == null || o.id !== id) && box[0] < o.box[2] && box[2] > o.box[0] && box[1] < o.box[3] && box[3] > o.box[1]);
}

// A name cut to a width.
export function transportPlanCut(text, size, wide) {
  if (transportPlanWide(text, size) <= wide) return text;
  var chars = Array.from(text);
  while (chars.length > 1 && transportPlanWide(`${chars.join('').trimEnd()}…`, size) > wide) chars.pop();
  return `${chars.join('').trimEnd()}…`;
}

// The signs of the lines, at their ends and past them where there is room; a line with no end in sight has its sign
// beside its way. `names`: for each line, what its sign may say, the best first. `taken` ({ id, box }) is what they may not cover, and is given their boxes.
export function transportPlanSigns(plan, names, taken, width, height) {
  var out = [];
  var done = new Set();
  var wide = (text) => Math.max(16, transportPlanWide(text, 10) + 8);
  var put = (line, text, x, y) => {
    var w = wide(text);
    var box = [x - w / 2, y - 8, x + w / 2, y + 8];
    if (!transportPlanFree(box, null, taken, width, height)) return false;
    taken.push({ id: null, box: box });
    out.push({ line: line, text: text, x: x, y: y, w: w });
    done.add(line);
    return true;
  };
  for (let e of plan.ends) {
    if (e.to[0] < 0 || e.to[1] < 0 || e.to[0] > width || e.to[1] > height) continue;
    let way = Math.atan2(e.to[1] - e.from[1], e.to[0] - e.from[0]);
    names[e.line].some((text) => [0, 1, -1, 2, -2, 3, -3, 4].some((turn) => {
      var a = way + (turn * Math.PI) / 4;
      var far = Math.min((wide(text) / 2 + 9) / Math.max(1e-6, Math.abs(Math.cos(a))), 17 / Math.max(1e-6, Math.abs(Math.sin(a))));
      return put(e.line, text, e.to[0] + Math.cos(a) * far, e.to[1] + Math.sin(a) * far);
    }));
  }
  var segments = plan.tracks.flatMap((t) => t.points.slice(1).map((p, i) => [t.points[i], p]));
  var clear = (x, y, half) => !segments.some(([a, b]) => transportPlanCrosses(a, b, [x - half, y - 8, x + half, y + 8]));
  for (let track of plan.tracks) {
    if (done.has(track.line)) continue;
    var middle = (p) => Math.hypot(p[0] - width / 2, p[1] - height / 2);
    var spots = track.points.slice(1).map((p, i) => [(p[0] + track.points[i][0]) / 2, (p[1] + track.points[i][1]) / 2]);
    spots.sort((a, b) => middle(a) - middle(b));
    names[track.line].some((text) => {
      var aside = wide(text) / 2 + 8;
      return spots.some((p) => [[0, -16], [0, 16], [aside, 0], [-aside, 0]].some(([x, y]) => clear(p[0] + x, p[1] + y, aside - 8) && put(track.line, text, p[0] + x, p[1] + y)));
    });
  }
  return out;
}

// The names that fit on the plan: a name is kept when it covers no name, sign or stop placed before it (the most
// important first, then by name), on the side of its stop where it covers the fewest tracks; with its second row where
// there is room for both. Each item: { id, x, y, r (the room its stop takes), rows: [{ text, size }], rank }.
export function transportPlanLabels(items, tracks, taken, width, height) {
  var boxes = taken.slice();
  var segments = tracks.flatMap((t) => t.points.slice(1).map((p, i) => [t.points[i], p]));
  var sides = [[1, 0, 'start'], [-1, 0, 'end'], [0.7, -1, 'start'], [0.7, 1, 'start'], [-0.7, -1, 'end'], [-0.7, 1, 'end'], [0, -1, 'middle'], [0, 1, 'middle']];
  var place = (s, rows) => {
    var w = Math.max(...rows.map((r) => transportPlanWide(r.text, r.size)));
    var h = rows.reduce((sum, r) => sum + r.size * 1.12, 0);
    var g = s.r + 5;
    var best = null;
    for (var [dx, dy, anchor] of sides) {
      var x = s.x + dx * g;
      var left = anchor === 'start' ? x : anchor === 'end' ? x - w : x - w / 2;
      var up = g * (dx ? 0.7 : 1);
      var top = dy < 0 ? s.y - up - h : dy > 0 ? s.y + up : s.y - h / 2;
      var box = [left, top, left + w, top + h];
      if (!transportPlanFree(box, s.id, boxes, width, height)) continue;
      var cost = segments.reduce((sum, [a, b]) => sum + (transportPlanCrosses(a, b, box) ? 1 : 0), 0);
      if (!best || cost < best.cost) best = { cost: cost, box: box, x: x, y: top, anchor: anchor, rows: rows };
      if (!cost) break;
    }
    // A name on several lines at once is not read: none is better.
    return best && best.cost < 2 ? best : null;
  };
  var found = [];
  items
    .slice()
    .sort((a, b) => b.rank - a.rank || (a.rows[0].text < b.rows[0].text ? -1 : a.rows[0].text > b.rows[0].text ? 1 : 0))
    .forEach((s) => {
      var best = place(s, s.rows) || (s.rows.length > 1 && place(s, s.rows.slice(0, 1)));
      if (!best) return;
      boxes.push({ id: null, box: best.box });
      found.push({ id: s.id, x: best.x, y: best.y, anchor: best.anchor, rows: best.rows });
    });
  return found;
}
