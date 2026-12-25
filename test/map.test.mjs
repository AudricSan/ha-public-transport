// Unit tests for the network map card: the pure functions (city, plan, position, renewal) and the card with stubs
// for the page (timers, observers, the websocket). No browser needed; every network here is invented.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../custom_components/public_transport/frontend/public-transport-card.js', import.meta.url), 'utf8');

// A page that can be driven by the tests: the timers, the frames and the observers only record what they are given.
function page({ reduced = false, hidden = false, fetch } = {}) {
  const defined = {};
  const log = { frames: 0, cancelled: 0, timeouts: [], intervals: [], cleared: [], observers: [], listeners: {}, media: [] };
  let id = 0;
  const context = {
    HTMLElement: class {
      attachShadow() {
        return fakeRoot();
      }
    },
    customElements: { get: (name) => defined[name], define: (name, cls) => (defined[name] = cls) },
    window: {},
    navigator: { language: 'en' },
    document: {
      hidden,
      createElement: () => ({}),
      addEventListener: (type, fn) => (log.listeners[type] = fn),
      removeEventListener: (type) => delete log.listeners[type],
    },
    CSS: { escape: (s) => s },
    setTimeout: (fn, ms) => {
      log.timeouts.push({ id: ++id, fn, ms });
      return id;
    },
    clearTimeout: (n) => log.cleared.push(n),
    setInterval: (fn, ms) => {
      log.intervals.push({ id: ++id, fn, ms });
      return id;
    },
    clearInterval: (n) => log.cleared.push(n),
    requestAnimationFrame: () => ++log.frames,
    cancelAnimationFrame: () => log.cancelled++,
    matchMedia: () => ({ matches: reduced, addEventListener: (type, fn) => log.media.push([type, fn]), removeEventListener() {} }),
    IntersectionObserver: class {
      constructor(fn) {
        this.fn = fn;
        log.observers.push(this);
      }

      observe() {}

      disconnect() {}
    },
    console: { info() {}, log: console.log },
    fetch,
    TextDecoder,
    CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init?.detail; } },
  };
  vm.createContext(context);
  vm.runInContext(
    `${source}\nthis.tp = { TransportMapCard, TransportMapEditor, transportMapPosition, transportMapNextFetch, transportMapTarget, transportMapEditorSchema, transportMercator, transportCityTile, transportCityTiles, transportCityPaths, transportCityLoad, transportPlanColors, transportPlanPlaces, transportPlanFit, transportPlanZoom, transportPlanHold, transportPlanShift, transportPlanLayout, transportPlanCapsule, transportPlanCut, transportPlanSigns, transportPlanLabels, TransportI18n };`,
    context,
  );
  return { tp: context.tp, defined, log, context };
}

// A shadow root with the places the card writes to and the dots it moves.
function fakeRoot(trains = [], stations = []) {
  const body = { _html: undefined, innerHTML: '' };
  const detail = { innerHTML: '' };
  const times = { innerHTML: '' };
  const city = { innerHTML: '', moved: null, querySelector: () => ({ setAttribute: (_, v) => (city.moved = v) }) };
  const plane = { at: null, setAttribute: (_, v) => (plane.at = v), removeAttribute: () => (plane.at = null) };
  const places = {
    '.body': body,
    '[data-detail]': detail,
    '[data-times]': times,
    'tp-city': city,
    '.plane': plane,
    'svg.net': { getBoundingClientRect: () => ({ left: 0, top: 0, width: 360 }) },
    'ha-card': { addEventListener() {} },
  };
  return {
    body,
    detail,
    times,
    city,
    plane,
    trains,
    stations,
    innerHTML: '',
    activeElement: null,
    querySelector: (sel) => places[sel] || null,
    querySelectorAll: (sel) => (sel === '.train' ? trains : sel === '.station' ? stations : []),
  };
}

function dot(id) {
  const attrs = { 'data-id': id };
  const classes = new Set();
  return {
    attrs,
    classes,
    written: 0,
    getAttribute: (k) => attrs[k] ?? null,
    setAttribute(k, v) {
      attrs[k] = v;
      this.written++;
    },
    removeAttribute: (k) => delete attrs[k],
    classList: { toggle: (k, on) => (on ? classes.add(k) : classes.delete(k)) },
  };
}

const NOW = 1_800_000_000;
const answer = (over = {}) => ({
  available: true,
  now: NOW,
  window: 900,
  realtime: false,
  networks: [{ id: 'n', name: 'Net' }],
  lines: [{ id: 'n|L1', name: 'L1', long_name: null, color: '#e2001a', text_color: '#ffffff', mode: 'metro', paths: [['n|A', 'n|B', 'n|C']], shape: null }],
  stations: [
    { id: 'n|A', name: 'Alpha', lat: 35, lon: 139 },
    { id: 'n|B', name: 'Bravo', lat: 35.05, lon: 139 },
    { id: 'n|C', name: 'Charlie', lat: 35.1, lon: 139 },
  ],
  trains: [
    {
      id: 'n|t1|d',
      line: 'n|L1',
      destination: 'Charlie',
      number: null,
      delay: null,
      realtime: false,
      calls: [['n|A', NOW - 60, NOW], ['n|B', NOW + 300, NOW + 360], ['n|C', NOW + 660, NOW + 660]],
    },
  ],
  unplaced: 0,
  limits: { max_trains: 150, trains_hidden: 0, lines_hidden: 0 },
  ...over,
});

// A card on a page, its answers queued in order (a failure is an Error with a code), time fixed at NOW. `options.times`
// answers the requests for times (kept in `asked`), `options.token` is the one of the city's tiles.
function card(options = {}, answers = [answer()], config = { entity: 'sensor.stop_next_departure' }) {
  const env = page(options);
  const el = new env.tp.TransportMapCard();
  const sent = [];
  const asked = [];
  el._clock = () => NOW;
  el.setConfig(config);
  el.hass = {
    language: 'en',
    locale: { language: 'en' },
    callWS: async (msg) => {
      if (msg.type === 'map_tiles/access_token') {
        if (options.token) return { token: options.token };
        throw failure('unknown_command');
      }
      if (msg.type === 'public_transport/network_times') {
        asked.push(plain(msg));
        return options.times(msg);
      }
      sent.push(msg);
      const next = answers.length > 1 ? answers.shift() : answers[0];
      if (next instanceof Error) throw next;
      return next;
    },
  };
  el.connectedCallback();
  return {
    env,
    el,
    sent,
    asked,
    html: () => el._root.body.innerHTML,
    show: () => {
      env.log.observers[0].fn([{ isIntersecting: true }]);
      return flush();
    },
  };
}

const flush = () => new Promise((resolve) => setImmediate(resolve));
const plain = (v) => JSON.parse(JSON.stringify(v));
const failure = (code) => Object.assign(new Error(code), { code });

// ── The city ─────────────────────────────────────────────────────────────────────────────────────────────────────────
// A vector tile made by hand: the bytes of a protocol buffer.
const varint = (n) => (n < 128 ? [n] : [(n & 127) | 128, ...varint(Math.floor(n / 128))]);
const field = (id, bytes) => [...varint(id * 8 + 2), ...varint(bytes.length), ...bytes];
const text = (s) => [...new TextEncoder().encode(s)];
const zigzag = (n) => (n < 0 ? -2 * n - 1 : 2 * n);
const feature = (tags, geometry) => field(2, [...field(2, tags.flatMap(varint)), 3 * 8, 2, ...field(4, geometry.flatMap(varint))]);
const layer = (name, values, features) =>
  field(3, [...field(1, text(name)), ...features.flat(), ...field(3, text('kind')), ...values.flatMap((v) => field(4, field(1, text(v)))), 5 * 8, ...varint(4096)]);
const lineOf = (points) => {
  let [x, y] = [0, 0];
  return points.flatMap(([a, b], i) => {
    const out = [(i === 0 ? 1 : 2) | (1 << 3), zigzag(a - x), zigzag(b - y)];
    [x, y] = [a, b];
    return out;
  });
};
const TILE = new Uint8Array([
  ...layer('streets', ['motorway', 'footway'], [feature([0, 0], lineOf([[0, 0], [2048, 4096]])), feature([0, 1], lineOf([[0, 0], [10, 10]]))]),
  ...layer('water_polygons', ['lake'], [feature([0, 0], [...lineOf([[0, 0], [2048, 0], [2048, 2048]]), 7 | (1 << 3)])]),
  ...layer('buildings', ['house'], [feature([0, 0], lineOf([[0, 0], [5, 5]]))]),
]);

test('a vector tile is cut down to the water, the parks, the streets and the railways', () => {
  const { tp } = page();
  assert.deepEqual(plain(tp.transportCityTile(TILE)), { major: [[0, 0, 0.5, 1]], water: [[0, 0, 0.5, 0, 0.5, 0.5]] });
  assert.deepEqual(plain(tp.transportCityTile(new Uint8Array())), {});
  assert.throws(() => tp.transportCityTile(TILE.subarray(0, 1)), /truncated/);
});

test('the tiles asked for cover the view, few of them, and are drawn as one path per class', () => {
  const { tp } = page();
  assert.deepEqual(plain(tp.transportMercator(0, 0)), [0.5, 0.5]);
  const view = { left: 0.5, top: 0.5, scale: 1600, height: 400 };
  const tiles = plain(tp.transportCityTiles(view, 400, 400));
  assert.deepEqual(tiles[0], { z: 2, x: 2, y: 2 });
  assert.ok(tiles.length <= 16);
  assert.ok(tp.transportCityTiles({ ...view, scale: 1e9 }, 1200, 900).every((t) => t.z === 14), 'no tile beyond the last zoom');
  const parts = tp.transportCityTile(TILE);
  // The tile is 400 pixels wide at the corner of the view: water under the streets.
  assert.equal(
    tp.transportCityPaths([{ z: 2, x: 2, y: 2, parts }], view, 400, 100),
    '<path class="water" d="M0.0 0.0L200.0 0.0L200.0 200.0Z"/><path class="major" d="M0.0 0.0L200.0 400.0"/>',
  );
  // Out of the view: nothing.
  assert.equal(tp.transportCityPaths([{ z: 2, x: 0, y: 0, parts }], view, 400, 100), '');
  // The finer streets from close only.
  const small = [{ z: 2, x: 2, y: 2, parts: { small: [[0, 0, 0.5, 1]] } }];
  assert.equal(tp.transportCityPaths(small, view, 400, 10), '');
  assert.match(tp.transportCityPaths(small, view, 400, 50), /class="small"/);
});

test('the tiles come from Home Assistant with its token, once each; one that fails is left out', async () => {
  const { tp } = page();
  const urls = [];
  let tokens = 0;
  const ask = async () => ({ token: `t${++tokens}` });
  const get = async (url, init) => {
    urls.push([url, init.headers['X-Map-Tiles-Token']]);
    if (url.includes('/3/')) return { ok: false };
    if (url.includes('/4/')) throw new Error('network');
    return { ok: true, arrayBuffer: async () => TILE.buffer };
  };
  const found = await tp.transportCityLoad([{ z: 5, x: 1, y: 2 }, { z: 5, x: 3, y: 0 }, { z: 5, x: 4, y: 0 }], ask, get);
  assert.deepEqual(plain(found.map((t) => t.x)), [1]);
  assert.deepEqual(urls[0], ['/api/map_tiles/vector/5/1/2.mvt', 't1']);
  // Kept in memory: neither asked again nor a token for it.
  await tp.transportCityLoad([{ z: 5, x: 1, y: 2 }], ask, get);
  assert.equal(urls.length, 3);
  assert.equal(tokens, 1);
  assert.equal(await tp.transportCityLoad([{ z: 5, x: 3, y: 0 }], ask, get), null);
});

// ── The plan ─────────────────────────────────────────────────────────────────────────────────────────────────────────
test('the places: platforms of one name are one, whichever language, and a station with no place is put between its neighbours', () => {
  const { tp } = page();
  const stations = [
    { id: 'a', name: 'Alpha', lat: 35, lon: 139 },
    { id: 'b', name: 'Bravo' },
    { id: 'c', name: 'Charlie', lat: 35.1, lon: 139.1 },
    { id: 'z', name: 'Zulu' },
    { id: 'a2', name: '始', second: 'alpha', lat: 35.002, lon: 139 },
    { id: 'far', name: 'Alpha', lat: 35.05, lon: 139 },
  ];
  const { list, of } = tp.transportPlanPlaces(stations, [['a', 'b', 'c'], ['b', 'z']]);
  assert.equal(of.a, of.a2);
  assert.ok(Math.abs(of.a.lat - 35.001) < 1e-9);
  assert.notEqual(of.far, of.a, 'the same name further away is another place');
  assert.ok(Math.abs(of.b.lat - (of.a.lat + 35.1) / 2) < 1e-9);
  // `z` has a neighbour on one side only: it is left out.
  assert.equal(of.z, undefined);
  assert.deepEqual(plain(list.map((p) => p.id)).sort(), ['a', 'b', 'c', 'far']);
});

const NET = [{ lat: 35, lon: 139 }, { lat: 35.1, lon: 139.1 }];

test('the view holds the whole network; it zooms round a point and stays over the network', () => {
  const { tp } = page();
  const fit = tp.transportPlanFit(NET, 400, 600);
  const at = (view, p) => {
    const w = tp.transportMercator(p.lat, p.lon);
    return [(w[0] - view.left) * view.scale, (w[1] - view.top) * view.scale];
  };
  const [a, b] = NET.map((p) => at(fit, p));
  assert.ok(a[0] < b[0] && a[1] > b[1], 'east is right, north is up');
  for (const [x, y] of [a, b]) assert.ok(x > 0 && x < 400 && y > 0 && y < fit.height);
  assert.ok(tp.transportPlanFit(NET.slice(0, 1), 400, 600).height > 0, 'a single station');
  const near = tp.transportPlanZoom(fit, fit, 2, 200, 100, 400);
  assert.ok(Math.abs(near.scale / fit.scale - 2) < 1e-9);
  // What was under the point is still there.
  assert.ok(Math.abs(fit.left + 200 / fit.scale - (near.left + 200 / near.scale)) < 1e-9);
  assert.equal(tp.transportPlanZoom(near, fit, 0.1, 0, 0, 400).scale, fit.scale, 'never further than the whole');
  const closest = tp.transportPlanZoom(fit, fit, 1e9, 0, 0, 400);
  assert.equal(tp.transportPlanZoom(closest, fit, 2, 0, 0, 400).scale, closest.scale, 'nor closer than a limit');
  const held = tp.transportPlanHold({ ...near, left: 0, top: 1 }, fit, 400);
  assert.ok(held.left >= fit.left - 1e-9);
  assert.ok(held.top + near.height / near.scale <= fit.top + fit.height / fit.scale + 1e-9);
  assert.equal(tp.transportPlanShift(fit, fit), 'matrix(1 0 0 1 0.0 0.0)');
});

// A plan of 400 pixels over invented stations: { id: [lat, lon] } and lines as lists of ids.
function planOf(tp, stations, lines) {
  const places = tp.transportPlanPlaces(Object.entries(stations).map(([id, [lat, lon]]) => ({ id, name: id, lat, lon })), lines);
  return tp.transportPlanLayout(lines.map((path) => ({ paths: [path] })), places, tp.transportPlanFit(places.list, 400, 600));
}

test('the lines run side by side where they share their way, with rounded bends and one capsule per station', () => {
  const { tp } = page();
  const plan = planOf(tp, { a: [35, 139], b: [35.05, 139.004], c: [35.1, 139], d: [35.1, 139.061] }, [['a', 'b', 'c'], ['a', 'b', 'd']]);
  const spot = Object.fromEntries(plan.stops.map((s) => [s.place.id, s]));
  const [one, two] = [plan.at[0], plan.at[1]];
  // Lines 0 and 1 share a–b: apart, on either side of the station.
  assert.ok(Math.hypot(one.a[0] - two.a[0], one.a[1] - two.a[1]) > 4);
  assert.ok(Math.abs((one.a[0] + two.a[0]) / 2 - spot.a.x) < 0.01);
  // The way a little askew on the ground is upright on the plan.
  assert.ok(Math.abs(spot.a.x - spot.b.x) < 4);
  assert.equal(plan.tracks.length, 2);
  assert.ok(plan.tracks.some((t) => /Q/.test(t.d)), 'a rounded bend');
  // A dot per line in the capsule, apart from one another.
  const dots = tp.transportPlanCapsule(spot.b);
  assert.equal(dots.length, 2);
  assert.ok(Math.hypot(dots[0].x - dots[1].x, dots[0].y - dots[1].y) > 4);
});

test('a line with no colour keeps the same one whatever the order of the lines, apart from the colours in use', () => {
  const { tp } = page();
  const lines = [{ id: 'b', color: null }, { id: 'x', color: '#0b7fac' }, { id: 'a', color: null }];
  const colors = plain(tp.transportPlanColors(lines));
  assert.deepEqual(plain(tp.transportPlanColors(lines.slice().reverse())), colors);
  assert.equal(colors.x, '#0b7fac');
  assert.equal(new Set(Object.values(colors)).size, 3);
  assert.ok(!Object.values(colors).includes('#0b7fab'), 'not the one that looks like the colour of another line');
  // More lines than colours: each used as often as the others, give or take one.
  const many = Object.values(plain(tp.transportPlanColors(Array.from({ length: 30 }, (_, i) => ({ id: `l${i}` })))));
  const uses = [...new Set(many)].map((c) => many.filter((x) => x === c).length);
  assert.ok(Math.max(...uses) - Math.min(...uses) <= 1);
});

test('the signs of the lines stand past their ends, with the whole name where there is room', () => {
  const { tp } = page();
  assert.equal(tp.transportPlanCut('Short', 10, 60), 'Short');
  assert.match(tp.transportPlanCut('A rather long name', 10, 60), /^A rat.*…$/);
  const plan = { ends: [{ line: 0, from: [100, 100], to: [200, 100] }], tracks: [{ line: 0, points: [[100, 100], [200, 100]] }] };
  const names = [['A long line name', 'A long…']];
  const [sign] = tp.transportPlanSigns(plan, names, [], 400, 200);
  assert.equal(sign.text, 'A long line name');
  assert.ok(sign.x - sign.w / 2 > 200);
  // No room anywhere: no sign.
  assert.equal(tp.transportPlanSigns(plan, names, [{ id: null, box: [0, 0, 400, 200] }], 400, 200).length, 0);
  // Little room: the short name.
  const small = tp.transportPlanSigns({ ends: [{ line: 0, from: [10, 100], to: [20, 100] }], tracks: [] }, names, [], 85, 200);
  assert.deepEqual(plain(small.map((g) => g.text)), ['A long…']);
  // The ends out of the view: beside the way, never on it.
  const [aside] = tp.transportPlanSigns({ ends: [], tracks: plan.tracks }, names, [], 400, 200);
  assert.ok(Math.abs(aside.y - 100) > 8);
});

test('names are kept in order of importance and cover nothing', () => {
  const { tp } = page();
  const item = (id, x, y, rank, name = id) => ({ id, x, y, r: 3, rank, rows: [{ text: name, size: 11 }] });
  const items = [item('small', 100, 100, 1, 'Small stop'), item('hub', 105, 102, 4, 'Big interchange'), item('edge', 395, 150, 1, 'Edge')];
  const kept = Object.fromEntries(tp.transportPlanLabels(items, [], [], 400, 300).map((l) => [l.id, l.anchor]));
  // The interchange first, at the right of its station; at the edge of the map, on the left.
  assert.equal(kept.hub, 'start');
  assert.equal(kept.edge, 'end');
  assert.notEqual(kept.small, 'start');
  // A name that would fit nowhere is left out, not drawn over another.
  assert.equal(tp.transportPlanLabels([item('w', 200, 10, 1, 'x'.repeat(200))], [], [], 400, 300).length, 0);
  assert.equal(tp.transportPlanLabels([item('w', 200, 100, 1)], [], [{ id: null, box: [0, 0, 400, 300] }], 400, 300).length, 0);
});

// ── Where a train is ─────────────────────────────────────────────────────────────────────────────────────────────────
const POS = { A: [0, 0], B: [100, 0], C: [100, 100] };
const CALLS = [['A', 1000, 1000], ['B', 1100, 1160], ['C', 1260, 1260]];

test('a train is at its first station before it leaves, on its way between two, at a station while it stops, then gone', () => {
  const { tp } = page();
  const at = (t) => {
    const p = tp.transportMapPosition(CALLS, POS, t, 60, 30);
    return p && JSON.parse(JSON.stringify(p));
  };
  // Before: not drawn until a minute before its departure.
  assert.equal(at(900), null);
  assert.deepEqual(at(950), { x: 0, y: 0, dwell: true, station: 'A', next: 'B' });
  // During: half way between A and B (a hundred seconds of ride, from 1000 to 1100).
  assert.deepEqual(at(1050), { x: 50, y: 0, dwell: false, station: null, next: 'B' });
  // At the platform of B from its arrival to its departure.
  assert.deepEqual(at(1100), { x: 100, y: 0, dwell: true, station: 'B', next: 'C' });
  assert.deepEqual(at(1130), { x: 100, y: 0, dwell: true, station: 'B', next: 'C' });
  assert.deepEqual(at(1160), { x: 100, y: 0, dwell: true, station: 'B', next: 'C' });
  assert.deepEqual(at(1210), { x: 100, y: 50, dwell: false, station: null, next: 'C' });
  // After: at its last station for half a minute, then gone.
  assert.deepEqual(at(1280), { x: 100, y: 100, dwell: true, station: 'C', next: 'C' });
  assert.equal(at(1291), null);
});

test('a station with no place is passed over, the ride going on in a straight line from one placed station to the next', () => {
  const { tp } = page();
  const p = tp.transportMapPosition([['A', 0, 0], ['X', 50, 50], ['B', 100, 100]], { A: [0, 0], B: [100, 0] }, 50, 60, 30);
  assert.deepEqual(JSON.parse(JSON.stringify(p)), { x: 50, y: 0, dwell: false, station: null, next: 'B' });
  assert.equal(tp.transportMapPosition([['X', 0, 0]], POS, 0, 60, 30), null);
});

test('the answer is renewed about every minute, sooner when its window is short', () => {
  const { tp } = page();
  assert.equal(tp.transportMapNextFetch(900), 60000);
  assert.equal(tp.transportMapNextFetch(60), 30000);
  assert.equal(tp.transportMapNextFetch(10), 5000);
});

// ── The card ─────────────────────────────────────────────────────────────────────────────────────────────────────────
test('the card draws the lines, the stations, the trains, the permanent mention and the status', () => {
  const c = card();
  c.el._data = answer();
  c.el._state = 'ready';
  c.el._render();
  const html = c.html();
  assert.match(html, /<svg class="net" viewBox="0 0 360 \d+"/);
  assert.match(html, /<path class="track" style="--c:#e2001a"/);
  assert.match(html, />Alpha</);
  assert.match(html, /class="train dwell" style="--c:#e2001a" transform="translate\(/);
  assert.match(html, /aria-label="L1 to Charlie · At Alpha · Timetable"/);
  assert.match(html, /<p class="note">Position estimated from the timetable<\/p>/);
  assert.match(html, /class="banner train st-none"[\s\S]*<span class="hpill" title="Timetable"><span class="dot"><\/span><span class="t">Timetable<\/span><\/span>/);
  assert.match(html, /Trains: 1/);
  // The feed answered but no train shown has an update: the timetable alone.
  c.el._data = answer({ realtime: true });
  c.el._render();
  assert.match(c.html(), /class="banner train st-none"[\s\S]*<span class="hpill" title="Timetable"><span class="dot"><\/span><span class="t">Timetable<\/span><\/span>/);
  c.el._data = answer({ realtime: true, trains: [{ ...answer().trains[0], delay: 1, realtime: true }] });
  c.el._render();
  assert.match(c.html(), /class="banner train st-ontime"[\s\S]*<span class="hpill" title="Real time"><span class="dot"><\/span><span class="t">Real time<\/span><\/span>/);
  assert.match(c.html(), /Position estimated from the timetable/);
});

test('the title is the option, or the map\'s', () => {
  const c = card({}, [answer()], { entity: 'sensor.x', title: 'My <network>' });
  c.el._data = answer();
  c.el._state = 'ready';
  c.el._render();
  assert.match(c.html(), /class="name">My &lt;network&gt;</);
  const plain = card();
  plain.el._data = answer();
  plain.el._state = 'ready';
  plain.el._render();
  assert.match(plain.html(), /class="name">Network map</);
});

test('the header is the banner of the other cards: round icon, title, status pill, summary line, rail scene, 10 px rail ground', () => {
  const c = card();
  c.el._data = answer();
  c.el._state = 'ready';
  c.el._render();
  const html = c.html();
  assert.match(html, /^<div class="banner train st-none" style="--tw:9px"><div class="ground g-rail"><\/div><svg class="scene"/);
  assert.match(html, /<div class="htext"><div class="logo"><svg class="icon /);
  assert.match(html, /<div class="titles"><div class="trow"><div class="name">Network map<\/div><span class="hpill"[^>]*>[\s\S]*?<\/span><\/div><div class="stats">Trains: 1<\/div><\/div>/);
  // The train of the scene wears the colour of the first line; the map and its buttons stay below the banner.
  assert.match(html, /<rect x="0" y="-11" width="46" height="4" fill="#e2001a"\/>/);
  assert.match(html, /<\/div><div class="map"><tp-city[\s\S]*<div class="zoom">/);
  assert.doesNotMatch(html.slice(0, html.indexOf('<div class="map">')), /data-action/);
  // The banner's styles are the departures card's own (same height, ground strip, night colours), not a copy.
  const css = source.match(/var TRANSPORT_BANNER_STYLES = `([\s\S]*?)`;/)[1];
  assert.match(css, /\.banner \{ --g: 10px;/);
  assert.match(css, /height: 90px;/);
  assert.match(css, /\.banner\.night \{ --sky1: #17233a;/);
  assert.match(css, /\.g-rail \{/);
  assert.match(source.match(/var TRANSPORT_MAP_STYLES = `([\s\S]*?)`;/)[1], /\$\{TRANSPORT_BANNER_STYLES\}/);
  assert.match(source.match(/static _styles\(\) \{\s*return `([\s\S]*?)`;/)[1], /\$\{TRANSPORT_BANNER_STYLES\}/);
});

test('the banner is night with a dark theme or illustration_theme night, and follows a theme change at once', () => {
  const day = card();
  day.el._data = answer();
  day.el._state = 'ready';
  day.el._render();
  assert.doesNotMatch(day.html(), /class="banner train night/);
  day.el.hass = { language: 'en', locale: { language: 'en' }, themes: { darkMode: true }, callWS: day.el._hass.callWS };
  assert.match(day.html(), /class="banner train night st-none"/);
  const forced = card({}, [answer()], { entity: 'sensor.x', illustration_theme: 'night' });
  forced.el._data = answer();
  forced.el._state = 'ready';
  forced.el._render();
  assert.match(forced.html(), /class="banner train night st-none"/);
});

test('show_scene false keeps the plain banner without scene or ground; the title stays in the markup (show_title false hides it by the host attribute)', () => {
  const c = card({}, [answer()], { entity: 'sensor.x', show_scene: false, show_title: false });
  c.el._data = answer();
  c.el._state = 'ready';
  c.el._render();
  assert.match(c.html(), /^<div class="banner train plain st-none" style="--tw:9px"><div class="htext">/);
  assert.doesNotMatch(c.html(), /class="scene"|class="ground/);
  assert.match(c.html(), /class="name">Network map</);
});

test('the banner stays when there is no map to show: the title and no pill, the message below', () => {
  const c = card();
  c.el._state = 'loading';
  c.el._render();
  assert.match(c.html(), /^<div class="banner train st-none"/);
  assert.match(c.html(), /<div class="titles"><div class="trow"><div class="name">Network map<\/div><\/div><\/div>/);
  assert.match(c.html(), /<div class="msg" role="status"/);
});

test('text that comes from the network is escaped, a line colour that is not #rrggbb is not used', () => {
  const evil = '<img src=x onerror="boom()">';
  const c = card();
  c.el._data = answer({
    stations: [{ id: 'n|A', name: evil, lat: 35, lon: 139 }, { id: 'n|B', name: 'B', lat: 35.05, lon: 139 }, { id: 'n|C', name: 'C', lat: 35.1, lon: 139 }],
    lines: [{ id: 'n|L1', name: evil, color: 'red;background:url(x)', paths: [['n|A', 'n|B', 'n|C']], shape: null }],
    trains: [{ id: 'n|"t', line: 'n|L1', destination: evil, number: null, delay: 3, realtime: true, calls: [['n|A', NOW - 60, NOW], ['n|B', NOW + 300, NOW + 300]] }],
  });
  c.el._state = 'ready';
  c.el._selected = 'n|"t';
  c.el._render();
  const html = c.html();
  assert.doesNotMatch(html, /<img/);
  assert.doesNotMatch(html, /onerror="boom/);
  assert.match(html, /&lt;img src=x onerror=&quot;boom\(\)&quot;&gt;/);
  assert.doesNotMatch(html, /url\(x\)/);
  assert.match(html, /class="track" style="--c:#0b7fab"/);
  assert.match(html, /data-id="n\|&quot;t"/);
  assert.match(html, /\+3 min late/);
});

test('a selected train is told: its line and destination, where it is or its next station, its delay', () => {
  const c = card();
  c.el._data = answer({ trains: [{ ...answer().trains[0], delay: 2, realtime: true }] });
  c.el._state = 'ready';
  c.el._render();
  assert.match(c.html(), /data-detail[^>]*><span class="hint">Select a train or a station for its times</);
  c.el._selected = 'n|t1|d';
  c.el._render();
  assert.match(c.html(), /<b>L1 to Charlie<\/b><br>At Alpha · \+2 min late/);
  // On its way: the next station.
  c.el._clock = () => NOW + 100;
  c.el._render();
  assert.match(c.html(), /<br>Next station: Bravo · \+2 min late/);
  c.el._data.trains[0].delay = 0;
  assert.match(c.el._label(c.el._data.trains[0], c.el._place(c.el._data.trains[0], NOW + 100), c.el._t()), /On time/);
  c.el._data.trains[0].delay = -1;
  assert.match(c.el._label(c.el._data.trains[0], null, c.el._t()), /1 min early/);
});

test('the states: loading, no train, network not available, integration absent or too old, entity not found, error', async () => {
  const c = card({}, [answer({ trains: [] })]);
  assert.match(c.html(), /role="status" aria-busy="true">Loading the map/);
  c.el._data = answer({ trains: [] });
  c.el._state = 'none';
  c.el._render();
  assert.match(c.html(), /No train on its way in the next 15 minutes/);
  assert.match(c.html(), /<svg class="net"/);
  for (const [reason, text] of [['no_timetable', /no timetable stored locally/], ['not_ready', /not loaded yet/], ['too_large', /too large/], ['no_stop', /follows no stop or journey/], ['other', /no timetable stored locally/]]) {
    c.el._data = null;
    c.el._state = 'unavailable';
    c.el._reason = reason;
    c.el._render();
    assert.match(c.html(), text, reason);
    assert.doesNotMatch(c.html(), /<svg class="net"/);
  }
  for (const [state, text] of [['absent', /needs a newer version/], ['missing', /was not found/], ['error', /could not be loaded/]]) {
    c.el._state = state;
    c.el._render();
    assert.match(c.html(), text, state);
  }
  assert.match(c.html(), /data-action="retry">Try again</);
  c.el._state = 'absent';
  c.el._render();
  assert.doesNotMatch(c.html(), /data-action="retry"/);
  const none = card({}, [answer()], {});
  assert.match(none.html(), /Choose a stop or a journey/);
});

test('answers: not available, unknown command, entity not found, any other failure and its retry button', async () => {
  const run = async (reply) => {
    const c = card({}, [reply]);
    await c.show();
    return c;
  };
  let c = await run({ available: false, reason: 'not_ready' });
  assert.match(c.html(), /not loaded yet/);
  c = await run(failure('unknown_command'));
  assert.match(c.html(), /needs a newer version/);
  assert.equal(c.env.log.timeouts.length, 0, 'an integration that is absent is not asked again');
  c = await run(failure('not_found'));
  assert.match(c.html(), /was not found/);
  c = await run(failure('unknown_error'));
  assert.match(c.html(), /could not be loaded/);
  assert.equal(c.env.log.timeouts.at(-1).ms, 30000, 'asked again after a failure');
  // The retry button asks again now.
  c.el._onClick({ target: { closest: () => ({ getAttribute: () => 'retry', classList: { contains: () => false } }) } });
  await flush();
  assert.equal(c.sent.length, 2);
});

test('the request: the entity, the entities or the entry, the scope, the lines chosen', async () => {
  let c = card({}, [answer()], { entity: 'sensor.s', scope: 'network' });
  await c.show();
  assert.deepEqual(JSON.parse(JSON.stringify(c.sent)), [{ type: 'public_transport/network_map', scope: 'network', entity_id: 'sensor.s' }]);
  c = card({}, [answer()], { entry_id: 'abc', entity: 'sensor.s' });
  await c.show();
  assert.deepEqual(JSON.parse(JSON.stringify(c.sent)), [{ type: 'public_transport/network_map', scope: 'lines', entry_id: 'abc' }]);
  c = card({}, [answer()], { entities: ['sensor.a', 'sensor.b'], lines: ['n|L1'] });
  await c.show();
  assert.deepEqual(plain(c.sent), [{ type: 'public_transport/network_map', scope: 'lines', lines: ['n|L1'], entity_id: ['sensor.a', 'sensor.b'] }]);
  assert.deepEqual(plain(c.env.tp.transportMapTarget({ entities: ['sensor.a'] })), { entity_id: 'sensor.a' });
  assert.equal(c.env.tp.transportMapTarget({ entities: [] }), null);
});

test('renewal: about every minute, and the dots follow the server\'s clock, not the browser\'s', async () => {
  const c = card();
  await c.show();
  assert.equal(c.env.log.timeouts.at(-1).ms, 60000);
  const gap = c.el._offset;
  assert.equal(Math.round((Date.now() + gap) / 1000), NOW);
  // Without the test's fixed clock, the card's clock is the browser's plus the gap to the server's.
  const real = card();
  delete real.el._clock;
  assert.ok(Math.abs(real.el._clock() - Date.now() / 1000) < 1);
});

test('nothing is asked and nothing moves while the card is off screen, the page hidden or the card not on the page', async () => {
  const c = card();
  // Connected but not yet seen on screen: nothing is asked.
  assert.equal(c.sent.length, 0);
  c.env.log.observers[0].fn([{ isIntersecting: true }]);
  await flush();
  assert.equal(c.sent.length, 1);
  assert.ok(c.env.log.frames > 0, 'the dots glide');
  assert.deepEqual(c.env.log.intervals.map((i) => i.ms), [1000]);
  assert.ok(c.env.log.timeouts.some((t) => t.ms === 60000));
  // Off screen: the next request, the frames and the clock stop.
  const timer = c.env.log.timeouts.at(-1).id;
  const interval = c.env.log.intervals.at(-1).id;
  const cancelled = c.env.log.cancelled;
  c.env.log.observers[0].fn([{ isIntersecting: false }]);
  assert.ok(c.env.log.cleared.includes(timer) && c.env.log.cleared.includes(interval));
  assert.equal(c.env.log.cancelled, cancelled + 1);
  const frames = c.env.log.frames;
  // Back: the answer is not old, so nothing is asked, and the dots move again.
  c.env.log.observers[0].fn([{ isIntersecting: true }]);
  assert.equal(c.sent.length, 1);
  assert.ok(c.env.log.frames > frames);
  // Page hidden (another tab): same.
  c.env.context.document.hidden = true;
  const before = c.env.log.cancelled;
  c.env.log.listeners.visibilitychange();
  assert.equal(c.env.log.cancelled, before + 1);
  // Shown again with an answer older than a minute: asked again.
  c.el._receivedAt = Date.now() - 61000;
  c.env.context.document.hidden = false;
  c.env.log.listeners.visibilitychange();
  await flush();
  assert.equal(c.sent.length, 2);
  // Removed from the page: everything stops, the listeners go.
  c.el.disconnectedCallback();
  assert.equal(c.env.log.listeners.visibilitychange, undefined);
  assert.equal(c.el._moving, false);
});

test('an answer that comes back after the card was hidden is not drawn', async () => {
  let release;
  const env = page();
  const el = new env.tp.TransportMapCard();
  el._clock = () => NOW;
  el.setConfig({ entity: 'sensor.s' });
  el.hass = { language: 'en', locale: { language: 'en' }, callWS: () => new Promise((resolve) => (release = resolve)) };
  el.connectedCallback();
  env.log.observers[0].fn([{ isIntersecting: true }]);
  env.log.observers[0].fn([{ isIntersecting: false }]);
  release(answer());
  await flush();
  assert.equal(el._data, null);
  assert.equal(env.log.frames, 0);
});

test('with prefers-reduced-motion the dots jump every few seconds and there is no frame loop', async () => {
  const c = card({ reduced: true });
  c.el.connectedCallback();
  c.env.log.observers[0].fn([{ isIntersecting: true }]);
  await flush();
  assert.equal(c.env.log.frames, 0);
  assert.deepEqual(c.env.log.intervals.map((i) => i.ms), [5000]);
  // A jump moves the dots and says the words as well.
  const mark = dot('n|t1|d');
  c.el._root.trains.push(mark);
  c.el._clock = () => NOW + 100;
  c.env.log.intervals[0].fn();
  assert.match(mark.attrs.transform, /^translate\(-?\d+\.\d -?\d+\.\d\)$/);
  assert.match(mark.attrs['aria-label'], /Next station: Bravo/);
  // A change of the setting while the card is shown restarts it the other way.
  const change = c.env.log.media.find(([type]) => type === 'change')[1];
  c.el._motion = { matches: false };
  change();
  assert.ok(c.env.log.frames > 0);
});

test('a dot that is not on the map is hidden and comes back at its place', () => {
  const c = card();
  c.el._data = answer();
  c.el._state = 'ready';
  c.el._render();
  const mark = dot('n|t1|d');
  c.el._root.trains.push(mark);
  c.el._clock = () => NOW + 5000;
  c.el._move(false);
  assert.equal(mark.attrs.visibility, 'hidden');
  c.el._clock = () => NOW + 100;
  c.el._move(false);
  assert.equal(mark.attrs.visibility, undefined);
  assert.match(mark.attrs.transform, /^translate\(/);
  assert.equal(mark.classes.has('dwell'), false);
  // Written when it moved only.
  const written = mark.written;
  c.el._move(false);
  assert.equal(mark.written, written);
});

// ── The times ────────────────────────────────────────────────────────────────────────────────────────────────────────
// A click on something with these attributes.
const click = (attrs) => ({ target: { closest: (sel) => (sel.includes('data-action') ? { getAttribute: (k) => attrs[k] ?? null } : null) } });

test('a train chosen tells its next stations, asked again with each answer of the map; chosen again, none', async () => {
  const calls = [{ station: 'n|A', name: 'Alpha', time: NOW - 60 }, { station: 'n|B', name: 'Bravo', time: NOW + 300 }, { station: 'n|Z', name: 'Beyond', time: NOW + 4000 }];
  const c = card({ times: async () => ({ now: NOW, time_zone: 'Asia/Tokyo', calls }) });
  await c.show();
  c.el._onClick(click({ 'data-id': 'n|t1|d' }));
  assert.match(c.el._root.detail.innerHTML, /Loading the times/);
  await flush();
  assert.deepEqual(c.asked, [{ type: 'public_transport/network_times', train: 'n|t1|d', entity_id: 'sensor.stop_next_departure' }]);
  const list = c.el._root.times.innerHTML;
  assert.match(list, /aria-label="Next stations"/);
  assert.doesNotMatch(list, /Alpha/, 'a station passed is not one to come');
  assert.match(list, /Bravo/);
  assert.match(list, /Beyond/, 'a station out of the map has the name of the answer');
  assert.doesNotMatch(c.el._root.detail.innerHTML, /Loading/);
  await c.el._fetch();
  await flush();
  assert.equal(c.asked.length, 2);
  c.el._onClick(click({ 'data-id': 'n|t1|d' }));
  assert.equal(c.el._selected, null);
  assert.equal(c.el._root.times.innerHTML, '');
});

test('a station chosen tells its next trains with the colour of their line, for all its platforms', async () => {
  const departures = [
    { time: NOW + 60, line: 'L1', line_id: 'n|L1', color: null, destination: 'Charlie', number: null, delay: 2, realtime: true },
    { time: NOW + 90, line: 'Other (branch)', line_id: 'n|L9', color: '#123456', destination: '<b>', number: null, delay: null, realtime: false },
  ];
  const twin = { id: 'n|A2', name: 'Alpha', lat: 35.001, lon: 139 };
  const c = card({ times: async () => ({ now: NOW, time_zone: 'Asia/Tokyo', departures }) }, [answer({ stations: [...answer().stations, twin] })]);
  await c.show();
  c.el._onClick(click({ 'data-station': 'n|A' }));
  await flush();
  assert.deepEqual(c.asked[0].stations, ['n|A', 'n|A2']);
  const list = c.el._root.times.innerHTML;
  assert.match(list, /aria-label="Next trains"/);
  assert.match(list, /--c:#e2001a[^>]*>L1<\/span><span class="to">Charlie</);
  assert.match(list, /--c:#123456[^>]*>Other<\/span><span class="to">&lt;b&gt;</);
  // A train takes the place of the station.
  c.el._onClick(click({ 'data-id': 'n|t1|d' }));
  assert.equal(c.el._station, null);
});

test('the times that do not come, that are none, or that come too late', async () => {
  let reply = async () => {
    throw failure('unknown_error');
  };
  const c = card({ times: (msg) => reply(msg) });
  await c.show();
  c.el._select(null, 'n|A');
  await flush();
  assert.match(c.el._root.detail.innerHTML, /times could not be loaded/);
  reply = async () => ({ now: NOW, time_zone: 'Asia/Tokyo', departures: [] });
  c.el._select(null, 'n|B');
  await flush();
  assert.match(c.el._root.detail.innerHTML, /No upcoming train known/);
  // The answer for a station left meanwhile is not shown.
  let release;
  reply = () => new Promise((resolve) => (release = resolve));
  c.el._select(null, 'n|C');
  c.el._select(null);
  release({ now: NOW, time_zone: 'Asia/Tokyo', departures: [{ time: NOW + 60, line: 'L1', line_id: 'n|L1', destination: 'X' }] });
  await flush();
  assert.equal(c.el._root.times.innerHTML, '');
});

// ── Closer, further, along ───────────────────────────────────────────────────────────────────────────────────────────
test('the buttons, Ctrl and the wheel, and a finger move the map', async () => {
  const c = card();
  await c.show();
  const { el } = c;
  const fit = el._fit;
  el._onClick(click({ 'data-action': 'in' }));
  assert.ok(el._view.scale > fit.scale);
  // The wheel alone scrolls the page.
  const wheel = { deltaY: -100, clientX: 10, clientY: 10, target: { closest: () => ({}) }, prevented: 0, preventDefault() { this.prevented++; } };
  const before = el._view.scale;
  el._onWheel(wheel);
  assert.equal(wheel.prevented, 0);
  assert.equal(el._view.scale, before);
  el._onWheel(Object.assign(wheel, { ctrlKey: true }));
  assert.equal(wheel.prevented, 1);
  assert.ok(el._view.scale > before);
  // A drag, not a finger that trembles.
  const pointer = (type, clientX, clientY, pointerId = 1) => el._onPointer({ type, clientX, clientY, pointerId, button: 0, target: { closest: () => ({}) } });
  const left = el._view.left;
  pointer('pointerdown', 100, 100);
  pointer('pointermove', 98, 100);
  assert.equal(el._view.left, left);
  pointer('pointermove', 60, 100);
  assert.ok(el._view.left > left);
  pointer('pointerup', 60, 100);
  // Two fingers.
  const scale = el._view.scale;
  pointer('pointerdown', 100, 100);
  pointer('pointerdown', 200, 100, 2);
  pointer('pointermove', 300, 100, 2);
  assert.ok(el._view.scale > scale);
  pointer('pointerup', 300, 100, 2);
  pointer('pointerup', 100, 100);
  // The whole network again.
  el._onClick(click({ 'data-action': 'whole' }));
  assert.equal(el._view, null);
});

test('a crowded map says so to its styles', () => {
  const c = card();
  c.el._data = answer({ trains: Array.from({ length: 41 }, (_, i) => ({ ...answer().trains[0], id: `n|t${i}|d` })) });
  c.el._state = 'ready';
  c.el._render();
  assert.match(c.html(), /<svg class="net many"/);
});

// ── The city under the card ──────────────────────────────────────────────────────────────────────────────────────────
test('the city comes through Home Assistant with its credit; none with `background: none` or an older Home Assistant', async () => {
  const urls = [];
  const fetch = async (url) => {
    urls.push(url);
    return { ok: true, arrayBuffer: async () => TILE.buffer };
  };
  const wait = async () => {
    for (let i = 0; i < 5; i++) await flush();
  };
  const c = card({ fetch, token: 'k' });
  await c.show();
  await wait();
  assert.ok(urls.length && urls.every((u) => u.startsWith('/api/map_tiles/vector/')));
  assert.match(c.html(), /openstreetmap\.org\/copyright/);
  const asked = urls.length;
  c.el._render();
  await wait();
  assert.equal(urls.length, asked, 'the same view is not asked again');
  const none = card({ fetch, token: 'k' }, [answer()], { entity: 'sensor.s', background: 'none' });
  await none.show();
  await wait();
  assert.equal(urls.length, asked);
  assert.doesNotMatch(none.html(), /openstreetmap/);
  const old = card({ fetch });
  await old.show();
  await wait();
  assert.equal(urls.length, asked);
  assert.match(old.html(), /<path class="track"/);
  assert.doesNotMatch(old.html(), /openstreetmap/);
});

test('the editor offers the lines of the networks followed, with the network where there are several', async () => {
  const { tp, context } = page();
  const form = { addEventListener() {} };
  context.document.createElement = () => form;
  const editor = new tp.TransportMapEditor();
  editor.appendChild = () => {};
  const asked = [];
  let lines = [{ id: 'n|L1', name: 'L1', network: 'Net' }, { id: 'm|L1', name: 'L1', network: 'Metro' }];
  editor.hass = {
    language: 'en',
    callWS: async (msg) => {
      asked.push(plain(msg));
      if (!lines) throw failure('unknown_command');
      return { lines };
    },
  };
  const offered = () => plain(form.schema).find((f) => f.name === 'lines')?.selector.select.options;
  editor.setConfig({ entities: ['sensor.a', 'sensor.b'] });
  await flush();
  assert.deepEqual(asked, [{ type: 'public_transport/network_lines', entity_id: ['sensor.a', 'sensor.b'] }]);
  assert.deepEqual(offered(), [{ value: 'n|L1', label: 'L1 (Net)' }, { value: 'm|L1', label: 'L1 (Metro)' }]);
  // Another option changed: not asked again. Other stops: asked, and no choice when there is no answer.
  editor.setConfig({ entities: ['sensor.a', 'sensor.b'], scope: 'network' });
  assert.equal(asked.length, 1);
  lines = null;
  editor.setConfig({ entities: ['sensor.a'] });
  await flush();
  assert.equal(asked.length, 2);
  assert.equal(offered(), undefined);
});

test('the card is registered for the picker with its editor, which keeps the entities and the entry', () => {
  const c = page();
  assert.ok(c.defined['public-transport-map-card']);
  assert.ok(c.defined['public-transport-map-card-editor']);
  assert.ok(c.context.window.customCards.some((x) => x.type === 'public-transport-map-card' && x.preview));
  const schema = JSON.parse(JSON.stringify(c.tp.transportMapEditorSchema(c.tp.TransportI18n.en.editor)));
  assert.deepEqual(schema.map((f) => f.name), ['entities', 'entry_id', 'scope', 'background', 'title', 'language']);
  assert.equal(schema[0].selector.entity.filter.integration, 'public_transport');
  assert.equal(schema[0].selector.entity.multiple, true);
  assert.equal(schema[1].selector.config_entry.integration, 'public_transport');
  assert.deepEqual(schema[2].selector.select.options.map((o) => o.value), ['lines', 'network']);
  const editor = new c.tp.TransportMapEditor();
  editor._config = { entity: 'sensor.s', entry_id: '', title: '', language: '' };
  const events = [];
  editor.dispatchEvent = (ev) => events.push(ev.detail.config);
  editor._valueChanged({ detail: { value: { entities: ['sensor.s'], entity: 'sensor.s', entry_id: '', scope: 'network', background: 'none', lines: [], title: 'T', language: '' } } });
  assert.deepEqual(JSON.parse(JSON.stringify(events)), [{ entities: ['sensor.s'], scope: 'network', background: 'none', title: 'T' }]);
  // The defaults are left out of the YAML.
  editor._valueChanged({ detail: { value: { entities: ['sensor.s'], scope: 'lines', background: 'map' } } });
  assert.deepEqual(plain(events.at(-1)), { entities: ['sensor.s'] });
  // A map set up with a single `entity` shows it in the form.
  editor._config = { entity: 'sensor.s' };
  assert.deepEqual(plain(editor._formData().entities), ['sensor.s']);
});

test('the stub configuration picks a stop sensor of the integration', () => {
  const { tp } = page();
  const hass = {
    states: { 'sensor.b_next_departure': {}, 'sensor.a_next_departure': {} },
    entities: {
      'sensor.b_next_departure': { platform: 'public_transport', translation_key: 'next_departure' },
      'sensor.a_next_departure': { platform: 'public_transport', translation_key: 'next_departure' },
      'sensor.other': { platform: 'other', translation_key: 'next_departure' },
    },
  };
  assert.deepEqual(JSON.parse(JSON.stringify(tp.TransportMapCard.getStubConfig(hass))), { entities: ['sensor.a_next_departure'] });
  assert.deepEqual(JSON.parse(JSON.stringify(tp.TransportMapCard.getStubConfig({}))), {});
});

test('the texts of the map exist in every language of the card', () => {
  const { tp } = page();
  const keys = Object.keys(tp.TransportI18n.en).filter((k) => k.startsWith('map_'));
  assert.ok(keys.length >= 20);
  for (const lang of Object.keys(tp.TransportI18n)) {
    for (const key of keys) assert.ok(tp.TransportI18n[lang][key], `${lang} ${key}`);
    for (const key of ['map_entities', 'entry_id', 'scope', 'scope_lines', 'scope_network', 'lines', 'background', 'background_map', 'background_none']) assert.ok(tp.TransportI18n[lang].editor[key], `${lang} editor ${key}`);
  }
});

test('the styles stop animations with prefers-reduced-motion, show focus, and follow the theme with its variables only', () => {
  const css = source.match(/var TRANSPORT_MAP_STYLES = `([\s\S]*?)`;/)[1];
  assert.match(css, /prefers-reduced-motion: reduce\) \{ \* \{ animation: none !important; transition: none !important/);
  assert.match(css, /\.train:focus-visible/);
  assert.match(css, /var\(--card-background-color/);
  // Colours of the theme only (the fallbacks of var() aside), so that the light and dark themes both read.
  assert.doesNotMatch(css.replace(/var\([^)]*\)/g, ''), /(?:fill|color|background)\s*:\s*#/);
});
