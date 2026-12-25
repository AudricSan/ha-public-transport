// ── public-transport-map-card ─────────────────────────────────────────────────
// The network as a metro plan on its city, with dots that move as the trains do: the lines and stations of a stop or a
// journey (or of the whole network), and the trains of the timetable on their way, drawn in SVG. The integration's
// websocket command `public_transport/network_map` gives the stations, the lines and the trains with their calls
// (station, arrival, departure, absolute times); the card renews it about every minute and moves the dots by itself
// between two answers. Positions are estimated from the timetable (real-time delays where the network gives them). The
// city comes from Home Assistant's own map tiles (public-transport-city.js), the drawing from public-transport-plan.js.
// The card asks for nothing and draws nothing while it is not on screen, and with prefers-reduced-motion the dots jump
// every few seconds instead of gliding.
import { TRANSPORT_ACCENT } from "./header-icon.js";
import { TRANSPORT_BANNER_STYLES, transportBannerHtml, transportBannerPill, transportFitPill } from "./banner-s-header.js";
import { transportIsNight, transportSceneSvg } from "./banner-s-illustration.js";
import { transportEsc, transportFill, transportIcon, transportLang, transportLocale } from "./i18n-helpers.js";
import { transportMorph } from "./public-transport-card-2.js";
import { transportCityLoad, transportCityPaths, transportCityTiles } from "./public-transport-city.js";
import { TRANSPORT_PLAN_LINE, transportPlanCapsule, transportPlanColor, transportPlanColors, transportPlanCut, transportPlanFit, transportPlanHold, transportPlanLabels, transportPlanLayout, transportPlanPlaces, transportPlanShift, transportPlanSigns, transportPlanZoom } from "./public-transport-plan.js";
import { TransportI18n } from "./i18n/transporti18n.js";

// Options of the card: the lines of the stop or journey (or the whole network), the city under them (or nothing).
export var TRANSPORT_MAP_DEFAULTS = { scope: 'lines', background: 'map' };

// A train is drawn from this many seconds before it leaves its first station until this many after it reaches its last.
var TRANSPORT_MAP_LEAD = 60;
var TRANSPORT_MAP_TAIL = 30;
// The answer is renewed about every minute (sooner if its window ends), and tried again this long after a failure.
var TRANSPORT_MAP_EVERY = 60000;
var TRANSPORT_MAP_RETRY = 30000;
// The dots glide frame by frame, or with prefers-reduced-motion jump every few seconds; the texts follow every second.
var TRANSPORT_MAP_JUMP = 5000;
// Size (pixels) of a station's name in the language shown and in the other.
var TRANSPORT_MAP_FONT = [11, 8.5];
// A train is drawn as a train car heading east (then turned): half its length and half its width, a rounded nose ahead,
// and its glass: the windscreen at the nose and three windows.
var TRANSPORT_MAP_CAR = [9, 3.6];
var TRANSPORT_MAP_CAR_PATH = (() => {
  var [l, w] = TRANSPORT_MAP_CAR;
  var r = 1.2;
  return `M${-l + r} ${-w}H${l - 5}C${l - 1.5} ${-w} ${l} -1.6 ${l} 0C${l} 1.6 ${l - 1.5} ${w} ${l - 5} ${w}H${-l + r}Q${-l} ${w} ${-l} ${w - r}V${-w + r}Q${-l} ${-w} ${-l + r} ${-w}Z`;
})();
var TRANSPORT_MAP_CAR_GLASS = (() => {
  var [l, w] = TRANSPORT_MAP_CAR;
  var screen = `M${l - 4.6} ${-w + 1.1}C${l - 2} ${-w + 1.1} ${l - 1.1} -1.2 ${l - 1.1} 0C${l - 1.1} 1.2 ${l - 2} ${w - 1.1} ${l - 4.6} ${w - 1.1}Z`;
  return screen + [-6.6, -3.4, -0.2].map((x) => `M${x} -1.3h2.4v2.6h-2.4Z`).join('');
})();
// Over this many trains, the rings of the ones at a platform are left out. A sign holds a name up to this wide (pixels),
// less where there is no room; how much a button zooms, how far a finger moves before the map follows it.
var TRANSPORT_MAP_MANY = 40;
var TRANSPORT_MAP_SIGN = [160, 84];
var TRANSPORT_MAP_STEP = 1.7;
var TRANSPORT_MAP_SLIP = 6;

// A list as an object by one of its fields (or by one field's value).
function transportMapBy(list, key, value) {
  var out = {};
  for (var item of list) out[item[key]] = value ? item[value] : item;
  return out;
}

// Where a train is at a time (seconds since the epoch), from its calls [station, arrival, departure] and the places of
// the stations: at a station while it stops there, between two while it runs. A station with no place is passed over.
// Null when the train is not on the map: more than `lead` seconds before it leaves, or `tail` after it arrives.
// `next` is the first station it has not reached yet (the next one while it stands in one). `angle` (degrees, clockwise
// from the east) is the way it heads: to the next station, or from the one before at its last.
export function transportMapPosition(calls, pos, t, lead, tail) {
  var list = (calls || []).filter((c) => pos[c[0]]);
  if (!list.length || t < list[0][2] - lead || t > list[list.length - 1][1] + tail) return null;
  var heading = (i, j) => {
    var a = pos[list[i][0]];
    var b = pos[list[j][0]];
    return a[0] === b[0] && a[1] === b[1] ? 0 : Math.round((Math.atan2(b[1] - a[1], b[0] - a[0]) * 180) / Math.PI);
  };
  var way = (i) => (i < list.length - 1 ? heading(i, i + 1) : i > 0 ? heading(i - 1, i) : 0);
  var at = (i, dwell, next) => ({ x: pos[list[i][0]][0], y: pos[list[i][0]][1], dwell: dwell, station: list[i][0], next: list[next][0], angle: way(i) });
  for (var i = 0; i < list.length; i++) {
    var last = i === list.length - 1;
    if (t <= list[i][2] && (i === 0 || t >= list[i][1])) return at(i, true, last ? i : i + 1);
    if (!last && t > list[i][2] && t < list[i + 1][1]) {
      var a = pos[list[i][0]];
      var b = pos[list[i + 1][0]];
      var f = (t - list[i][2]) / (list[i + 1][1] - list[i][2]);
      return { x: a[0] + (b[0] - a[0]) * f, y: a[1] + (b[1] - a[1]) * f, dwell: false, station: null, next: list[i + 1][0], angle: way(i) };
    }
  }
  return at(list.length - 1, true, list.length - 1);
}

// Where a train is drawn: its place, turned the way it heads.
function transportMapAt(p) {
  return `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)})${p.angle ? ` rotate(${p.angle})` : ''}`;
}

// When to ask again: about every minute, sooner when the window the answer covers is shorter.
export function transportMapNextFetch(windowSeconds) {
  return Math.max(5000, Math.min(TRANSPORT_MAP_EVERY, (windowSeconds - 30) * 1000));
}

// What a configuration asks the map of: an entry of the integration, or the stops and journeys chosen. Null: nothing yet.
export function transportMapTarget(config) {
  if (config?.entry_id) return { entry_id: config.entry_id };
  var entities = (config?.entities?.length ? config.entities : [config?.entity]).filter(Boolean);
  return entities.length ? { entity_id: entities.length > 1 ? entities : entities[0] } : null;
}

// The name of a line without what it adds between brackets.
function transportMapShort(name) {
  return (name || '').replace(/\s*[(（].*$/, '') || name;
}

// Black or white, whichever is read on a colour (#rrggbb).
function transportMapInk(color) {
  var [r, g, b] = [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16));
  return r * 0.299 + g * 0.587 + b * 0.114 > 160 ? '#000000' : '#ffffff';
}

var TRANSPORT_MAP_STYLES = `
  :host { --tp-ok: var(--success-color, #43a047); --tp-warn: var(--warning-color, #ffa600); --tp-crit: var(--error-color, #db4437);
          --tp-idle: var(--secondary-text-color, #9e9e9e); --tp-accent: ${TRANSPORT_ACCENT};
          --tp-ground: var(--card-background-color, #fff); --tp-ink: #1c1c1c; --tp-paper: #ffffff; display: block; min-width: 0; }
  ha-card { overflow: hidden; container: tp-card / inline-size; position: relative; }
  .icon { width: 18px; height: 18px; fill: currentColor; flex: none; }
  ${TRANSPORT_BANNER_STYLES}
  .body > .stats { padding: 0 16px; font-size: 12px; color: var(--secondary-text-color); }
  .body > .stats.error { color: var(--tp-crit); }
  .map { position: relative; margin-top: 8px; }
  /* The city is a layer of its own: the dots that move over it do not have it painted again. */
  tp-city { position: absolute; inset: 0; background: var(--tp-ground); }
  tp-city svg { display: block; width: 100%; height: 100%; overflow: hidden; }
  svg.net { display: block; position: relative; width: 100%; height: auto; overflow: hidden; will-change: transform; touch-action: pan-x pan-y; user-select: none; -webkit-user-select: none; }
  svg.net.near { touch-action: none; cursor: grab; }
  tp-city path { fill: none; stroke-linejoin: round; }
  tp-city .green { fill: color-mix(in srgb, #5fb760 20%, var(--tp-ground)); }
  tp-city .water { fill: color-mix(in srgb, #3d9ad6 28%, var(--tp-ground)); }
  tp-city .river { stroke: color-mix(in srgb, #3d9ad6 28%, var(--tp-ground)); stroke-width: 1.2; }
  tp-city .small, tp-city .minor, tp-city .street, tp-city .major { stroke: color-mix(in srgb, var(--primary-text-color, #212121) 9%, var(--tp-ground)); stroke-width: .7; }
  tp-city .street { stroke-width: 1.1; } tp-city .major { stroke-width: 1.8; }
  tp-city .rail { stroke: color-mix(in srgb, var(--primary-text-color, #212121) 20%, var(--tp-ground)); stroke-width: .8; }
  .net .case, .net .track { fill: none; stroke-linecap: round; stroke-linejoin: round; }
  .net .case { stroke: var(--tp-ground); stroke-width: ${TRANSPORT_PLAN_LINE + 3}; }
  .net .track { stroke: var(--c); stroke-width: ${TRANSPORT_PLAN_LINE}; }
  .net .stn { fill: var(--tp-ink); }
  .net .hub { stroke: var(--tp-ink); stroke-width: 12.5; stroke-linecap: round; } .net .hub.in { stroke: var(--tp-paper); stroke-width: 9.5; }
  .net .way { fill: var(--c); }
  .net .station { cursor: pointer; outline: none; } .net .lab { cursor: pointer; }
  .net .hit { fill: transparent; }
  .net .pick { fill: none; stroke: var(--tp-accent); stroke-width: 2; display: none; }
  .net .station.sel .pick, .net .station:focus-visible .pick { display: inline; }
  .net .sign rect { fill: var(--c); stroke: var(--tp-ground); stroke-width: 1.5; }
  .net .sign text { font: 700 10px Roboto, "Noto Sans JP", sans-serif; text-anchor: middle; }
  .net .lab { font: 700 ${TRANSPORT_MAP_FONT[0]}px Roboto, "Noto Sans JP", sans-serif; fill: var(--primary-text-color); paint-order: stroke; stroke: var(--tp-ground); stroke-width: 3px; stroke-linejoin: round; }
  .net .lab.other { font-weight: 400; font-size: ${TRANSPORT_MAP_FONT[1]}px; fill: var(--secondary-text-color); }
  .net .train { cursor: pointer; outline: none; }
  .net .train .dot { fill: var(--c); stroke: var(--tp-paper); stroke-width: 1.2; stroke-linejoin: round; }
  .net .train .edge { fill: var(--tp-ink); stroke: var(--tp-ink); stroke-width: 3.2; stroke-linejoin: round; }
  .net .train .glass { fill: var(--tp-paper); fill-opacity: .85; }
  .net .train .ring { fill: none; stroke: var(--c); stroke-width: 1.4; stroke-opacity: .55; display: none; }
  .net:not(.many) .train.dwell .ring { display: inline; }
  .net .train.sel .edge, .net .train:focus-visible .edge { fill: var(--tp-accent); stroke: var(--tp-accent); }
  .net .train.sel .dot { stroke-width: 1; }
  .net .train:focus-visible .ring { display: inline; stroke: var(--tp-accent); stroke-opacity: 1; }
  .zoom { position: absolute; top: 8px; right: 8px; display: grid; border: 1px solid var(--divider-color, rgba(127,127,127,.4)); border-radius: 8px; overflow: hidden; box-shadow: 0 1px 4px rgba(0,0,0,.3); }
  .zoom button { width: 32px; height: 32px; padding: 0; border: 0; background: var(--tp-ground); color: var(--primary-text-color); font: 500 18px/1 Roboto, sans-serif; cursor: pointer; }
  .zoom button:disabled { color: var(--disabled-text-color, #9e9e9e); cursor: default; }
  .zoom button:focus-visible { outline: 2px solid var(--tp-accent); outline-offset: -2px; }
  .credit { position: absolute; right: 0; bottom: 0; padding: 1px 6px; font-size: 10px; background: color-mix(in srgb, var(--tp-ground) 75%, transparent); color: var(--secondary-text-color); }
  .credit a { color: inherit; }
  .detail { margin: 6px 16px 0; padding: 8px 12px; border-left: 4px solid var(--c, var(--tp-accent)); border-radius: 6px; font-size: 13px; line-height: 1.5;
            background: color-mix(in srgb, var(--c, var(--tp-accent)) 10%, transparent); color: var(--primary-text-color); }
  .detail b { font-weight: 600; } .detail .hint { color: var(--secondary-text-color); }
  .times { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 2px 14px; max-height: 210px; margin: 6px 0 0; padding: 0; overflow-y: auto; list-style: none; }
  .times.from { grid-template-columns: repeat(auto-fill, minmax(min(100%, 250px), 1fr)); }
  .times:focus-visible { outline: 2px solid var(--tp-accent); outline-offset: 2px; }
  .times li { display: flex; align-items: center; gap: 7px; min-width: 0; }
  .times time { flex: none; font-weight: 600; font-variant-numeric: tabular-nums; }
  .times .to { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .times .line { flex: none; max-width: 45%; padding: 0 6px; border-radius: 4px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 11px; font-weight: 700; line-height: 17px; background: var(--c); }
  .times .late { flex: none; color: color-mix(in srgb, var(--tp-crit) 70%, var(--primary-text-color)); font-size: 12px; }
  .note { margin: 0; padding: 6px 16px 12px; font-size: 12px; color: var(--secondary-text-color); }
  .msg { padding: 24px 16px 20px; text-align: center; color: var(--secondary-text-color); font-size: 14px; }
  .msg + .stats { text-align: center; }
  .retry { margin-top: 12px; padding: 6px 14px; border: 1px solid var(--divider-color, rgba(127,127,127,.4)); border-radius: 16px; background: none;
           color: var(--primary-text-color); font: inherit; font-size: 13px; cursor: pointer; }
  .retry:focus-visible { outline: 2px solid var(--tp-accent); outline-offset: 2px; }
  .sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
  @media (prefers-reduced-motion: reduce) { * { animation: none !important; transition: none !important; } }
`;

export class TransportMapCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement('public-transport-map-card-editor');
  }

  // The first stop sensor of the integration (or its entity of the registry when the sensor is unavailable).
  static getStubConfig(hass) {
    var entities = hass?.entities || {};
    var found = Object.keys(entities)
      .filter((id) => entities[id].platform === 'public_transport' && entities[id].translation_key === 'next_departure' && hass.states?.[id])
      .sort();
    return found.length ? { entities: [found[0]] } : {};
  }

  constructor() {
    super();
    this._state = 'loading';
    this._data = null;
    // The train or the place chosen (one at most), and its times.
    this._selected = null;
    this._station = null;
    this._times = null;
    this._timesGen = 0;
    this._inView = true;
    this._gen = 0;
    this._pointers = new Map();
  }

  getCardSize() {
    return 7;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: 'auto' };
  }

  setConfig(config) {
    var next = Object.assign({}, TRANSPORT_MAP_DEFAULTS, config || {});
    var changed = JSON.stringify(next) !== JSON.stringify(this._config);
    this._config = next;
    this.toggleAttribute?.('hide-title', config?.show_title === false);
    if (changed) {
      // Other stops, entry, lines or scope: what was asked for is not what this card shows any more.
      this._gen++;
      this._data = null;
      this._state = 'loading';
      this._selected = this._station = this._times = null;
      this._timesGen++;
      this._view = null;
      this._city = null;
      this._stop();
    }
    this._render();
    if (changed) this._sync();
  }

  set hass(hass) {
    var first = !this._hass;
    this._hass = hass;
    if (first) {
      this._render();
      this._sync();
    } else if (this._lang !== transportLang(hass, this._config) || this._night !== transportIsNight(hass, this._config)) {
      this._render();
    }
  }

  get hass() {
    return this._hass;
  }

  connectedCallback() {
    this._connected = true;
    this._watch();
    this._sync();
  }

  disconnectedCallback() {
    this._connected = false;
    this._unwatch();
    this._sync();
  }

  _t() {
    this._lang = transportLang(this._hass, this._config);
    return TransportI18n[this._lang];
  }

  // The time of the server's clock, in seconds (the card follows the clock of the answer, not the browser's).
  _clock() {
    return (Date.now() + (this._offset || 0)) / 1000;
  }

  // ── Visible or not: nothing is asked and nothing moves while the card is off screen or the page hidden. ─────────────
  _watch() {
    if (!this._visibility) {
      this._visibility = () => this._sync();
      this._motion = typeof matchMedia === 'function' ? matchMedia('(prefers-reduced-motion: reduce)') : null;
      this._onMotion = () => this._sync(true);
    }
    document.addEventListener('visibilitychange', this._visibility);
    this._motion?.addEventListener?.('change', this._onMotion);
    if (typeof IntersectionObserver === 'function' && !this._io) {
      // Not on screen until the observer says so: a card below the fold asks for nothing.
      this._inView = false;
      this._io = new IntersectionObserver((entries) => {
        this._inView = entries[entries.length - 1].isIntersecting;
        this._sync();
      });
      this._io.observe(this);
    }
    if (typeof ResizeObserver === 'function' && !this._ro) {
      this._ro = new ResizeObserver((entries) => {
        // The pill of the banner is fitted again at every new width, in the next frame.
        cancelAnimationFrame(this._fitFrame);
        this._fitFrame = requestAnimationFrame(() => transportFitPill(this));
        var w = Math.round(entries[entries.length - 1].contentRect.width / 8);
        if (w === this._width) return;
        this._width = w;
        this._view = null;
        if (this._data) this._render();
      });
      this._ro.observe(this);
    }
    document.fonts?.ready?.then(() => transportFitPill(this));
  }

  _unwatch() {
    document.removeEventListener('visibilitychange', this._visibility);
    this._motion?.removeEventListener?.('change', this._onMotion);
    this._io?.disconnect();
    this._io = null;
    this._ro?.disconnect();
    this._ro = null;
    if (this._fitFrame) cancelAnimationFrame(this._fitFrame);
  }

  _active() {
    return !!(this._connected && this._inView && !document.hidden && this._hass && this._config && this._target());
  }

  _reduced() {
    return !!this._motion?.matches;
  }

  // Starts or stops what follows the clock (the requests, the dots, the texts) as the card shows or hides.
  _sync(restart) {
    if (!this._active()) return this._stop();
    if (restart) this._stopMotion();
    var age = this._receivedAt ? Date.now() - this._receivedAt : Infinity;
    if (!this._data || age >= TRANSPORT_MAP_EVERY) {
      if (!this._asking) this._fetch();
    } else if (!this._fetchTimer && !this._asking) {
      this._fetchTimer = setTimeout(() => this._fetch(), Math.max(1000, transportMapNextFetch(this._data.window) - age));
    }
    if (this._data && !this._moving) this._startMotion();
  }

  _stop() {
    clearTimeout(this._fetchTimer);
    this._fetchTimer = null;
    // An answer that comes back after the card was hidden is not drawn.
    if (this._asking) this._gen++;
    this._asking = false;
    this._stopMotion();
  }

  _startMotion() {
    this._moving = true;
    if (this._reduced()) {
      this._jump = setInterval(() => this._move(true), TRANSPORT_MAP_JUMP);
    } else {
      var frame = () => {
        this._move(false);
        this._frame = requestAnimationFrame(frame);
      };
      this._frame = requestAnimationFrame(frame);
      this._words = setInterval(() => this._describe(), 1000);
    }
  }

  _stopMotion() {
    this._moving = false;
    if (this._frame) cancelAnimationFrame(this._frame);
    this._frame = null;
    clearInterval(this._jump);
    clearInterval(this._words);
    this._jump = this._words = null;
  }

  // ── The answer ────────────────────────────────────────────────────────────────────────────────────────────────────
  _target() {
    return transportMapTarget(this._config);
  }

  async _fetch() {
    clearTimeout(this._fetchTimer);
    this._fetchTimer = null;
    var gen = ++this._gen;
    this._asking = true;
    var next = 0;
    try {
      var lines = this._config.lines?.length ? { lines: this._config.lines } : {};
      var answer = await this._hass.callWS(Object.assign({ type: 'public_transport/network_map', scope: this._config.scope }, lines, this._target()));
      if (gen !== this._gen) return;
      this._offset = answer.now ? answer.now * 1000 - Date.now() : 0;
      this._receivedAt = Date.now();
      this._error = false;
      this._data = answer.available ? answer : null;
      this._state = !answer.available ? 'unavailable' : answer.trains.length ? 'ready' : 'none';
      this._reason = answer.reason;
      next = answer.available ? transportMapNextFetch(answer.window) : TRANSPORT_MAP_EVERY;
    } catch (err) {
      if (gen !== this._gen) return;
      // An unknown command is an integration that is absent or too old; nothing is asked again for it.
      var code = err?.code;
      this._error = true;
      if (!this._data) this._state = code === 'unknown_command' ? 'absent' : code === 'not_found' ? 'missing' : 'error';
      next = code === 'unknown_command' || code === 'not_found' ? 0 : TRANSPORT_MAP_RETRY;
    }
    this._asking = false;
    this._render();
    this._askTimes();
    if (next && this._active()) this._fetchTimer = setTimeout(() => this._fetch(), next);
    if (this._data && this._active() && !this._moving) this._startMotion();
  }

  // The times of the train or of the place chosen, asked when it is chosen and with each answer of the map.
  async _askTimes() {
    var id = this._selected || this._station;
    if (!id || !this._data || !this._active()) return;
    var place = this._station && this._places.of[id];
    if (!place && !this._data.trains.some((x) => x.id === id)) return;
    var gen = ++this._timesGen;
    // The times told so far stay until the new ones are there.
    if (this._times?.id !== id) this._times = { id: id };
    var ask = place ? { stations: Object.keys(this._places.of).filter((s) => this._places.of[s] === place) } : { train: id };
    try {
      var answer = await this._hass.callWS(Object.assign({ type: 'public_transport/network_times' }, ask, this._target()));
      if (gen !== this._timesGen) return;
      this._times = { id: id, list: answer.calls || answer.departures || [], zone: answer.time_zone };
    } catch {
      if (gen !== this._timesGen) return;
      if (!this._times.list) this._times = { id: id, failed: true };
    }
    this._describe();
  }

  // ── Drawing ───────────────────────────────────────────────────────────────────────────────────────────────────────
  _render() {
    if (!this._config) return;
    if (!this._root) {
      this._root = this.attachShadow({ mode: 'open' });
      this._root.innerHTML = `<style>${TRANSPORT_MAP_STYLES}</style><ha-card><div class="body"></div></ha-card>`;
      var card = this._root.querySelector('ha-card');
      card.addEventListener('click', (ev) => this._onClick(ev));
      card.addEventListener('keydown', (ev) => this._onKey(ev));
      card.addEventListener('wheel', (ev) => this._onWheel(ev), { passive: false });
      for (var type of ['pointerdown', 'pointermove', 'pointerup', 'pointercancel']) card.addEventListener(type, (ev) => this._onPointer(ev));
    }
    var html = this._html(this._t());
    var body = this._root.querySelector('.body');
    this._root.querySelector('.plane')?.removeAttribute('transform');
    this._loadCity();
    if (html === body._html) return this._paintCity(this._drawn);
    body._html = html;
    var id = (el) => el?.getAttribute?.('data-id') || el?.getAttribute?.('data-station');
    var focused = id(this._root.activeElement);
    transportMorph(body, html);
    transportFitPill(this);
    this._paintCity(this._drawn);
    if (focused) Array.from(this._root.querySelectorAll('.train, .station')).find((el) => id(el) === focused)?.focus?.({ preventScroll: true });
  }

  _message(t) {
    if (!this._target()) return t.map_no_entity;
    switch (this._state) {
      case 'loading':
        return t.map_loading;
      case 'absent':
        return t.map_absent;
      case 'missing':
        return t.map_not_found;
      case 'unavailable':
        return t[`map_off_${this._reason}`] || t.map_off_no_timetable;
      case 'error':
        return t.map_error;
      default:
        return '';
    }
  }

  _html(t) {
    var title = this._config.title || t.map_title;
    var message = this._message(t);
    if (message) {
      var retry = this._state === 'error' ? `<br><button class="retry" type="button" data-action="retry">${transportEsc(t.map_retry)}</button>` : '';
      return `${this._banner(title, '', '')}<div class="msg" role="status"${this._state === 'loading' ? ' aria-busy="true"' : ''}>${transportEsc(message)}${retry}</div>`;
    }
    var d = this._data;
    // Real time when the network's feed answered and a train shown has its update; else the timetable alone.
    var live = d.realtime && (!d.trains.length || d.trains.some((tr) => tr.realtime));
    this._lines = transportMapBy(d.lines, 'id');
    this._rows = Object.fromEntries(d.lines.map((l, i) => [l.id, i]));
    this._hues = transportPlanColors(d.lines);
    this._colors = d.lines.map((l) => this._hues[l.id]);
    this._names = transportMapBy(d.stations, 'id', 'name');
    var plan = this._plan();
    var now = this._clock();
    var trains = d.trains.map((tr) => this._train(tr, now, t)).join('');
    var stats = [transportFill(t.map_trains, { n: d.trains.length }), d.limits.trains_hidden ? transportFill(t.map_cut, { n: d.limits.max_trains }) : '', d.limits.lines_hidden ? t.map_lines_cut : '', d.unplaced ? transportFill(t.map_unplaced, { n: d.unplaced }) : ''].filter(Boolean);
    var summary = transportFill(t.map_summary, { n: d.trains.length, m: d.lines.length });
    var view = this._drawn;
    var svg = `<svg class="net${this._view ? ' near' : ''}${d.trains.length > TRANSPORT_MAP_MANY ? ' many' : ''}" viewBox="0 0 ${this._across} ${view.height}" role="group" aria-label="${transportEsc(summary)}">` +
      `<g class="plane">${plan}${trains}</g></svg>`;
    var button = (action, sign, label, off) => `<button type="button" data-action="${action}" aria-label="${transportEsc(label)}" title="${transportEsc(label)}"${off ? ' disabled' : ''}>${sign}</button>`;
    var tools = `<div class="zoom">${button('in', '+', t.map_zoom_in)}${button('out', '−', t.map_zoom_out, !this._view)}${button('whole', '⤢', t.map_whole, !this._view)}</div>` +
      (this._city ? '<div class="credit">© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">OpenStreetMap</a></div>' : '');
    var empty = this._state === 'none' ? `<div class="stats">${transportEsc(t.map_no_train)}</div>` : '';
    var banner = this._banner(title, live ? 'ontime' : 'none', this._error ? t.map_error : stats.join(' · '), this._error, live ? t.realtime : t.timetable);
    return banner + empty +
      `<div class="map"><tp-city aria-hidden="true"></tp-city>${svg}${tools}</div><div class="detail"><div role="status" aria-live="polite" data-detail>${this._detail(t, now)}</div><div data-times>${this._timesList(t, now)}</div></div>` +
      `<p class="note">${transportEsc(t.map_estimated)}</p>`;
  }

  // The banner of the other cards: the train icon, the title with its status pill (real time or timetable), the summary
  // line and a rail scene whose train takes the colour of the first line. The buttons stay on the map. No pill while
  // there is nothing to tell (loading, absent ...).
  _banner(title, status, line, error, label) {
    var c = this._config;
    var night = (this._night = transportIsNight(this._hass, c));
    var color = (this._data?.lines?.length && this._colors?.[0]) || TRANSPORT_ACCENT;
    var live = status === 'ontime';
    var scene = c.show_scene !== false && c.illustration !== false
      ? transportSceneSvg('train', this._data?.trains?.length ? 'waiting' : 'empty', color, transportMapInk(color), transportMapShort(this._data?.lines?.[0]?.name || ''), live, '', status || 'none', 0)
      : '';
    var text = `<div class="trow"><div class="name">${transportEsc(title)}</div>${label ? transportBannerPill(label) : ''}</div>` +
      (line ? `<div class="stats${error ? ' error' : ''}">${transportEsc(line)}</div>` : '');
    return transportBannerHtml({ kind: 'train', night: night, scene: scene, ground: 'rail', status: status || 'none', tw: 9, icon: `<div class="logo">${transportIcon('train')}</div>`, text: text, tools: '' });
  }

  // The drawing of the network in the view shown: the tracks, the stops, the signs of the lines and the names. Keeps the
  // places of the stations by line, where the trains run.
  _plan() {
    var d = this._data;
    var places = (this._places = transportPlanPlaces(d.stations, d.lines.flatMap((l) => l.paths)));
    var width = (this._across = Math.max(240, Math.round(this.getBoundingClientRect?.().width || this.clientWidth || 360)));
    this._fit = transportPlanFit(places.list, width, (window.innerHeight || 900) * 0.7);
    var view = (this._drawn = this._view || this._fit);
    var plan = transportPlanLayout(d.lines, places, view);
    this._at = plan.at;
    var seen = (p) => p.x > -20 && p.y > -20 && p.x < width + 20 && p.y < view.height + 20;
    var tracks = plan.tracks.map((tr) => `<path class="case" d="${tr.d}"/>`).concat(plan.tracks.map((tr) => `<path class="track" style="--c:${this._colors[tr.line]}" d="${tr.d}"/>`));
    // The buttons and the credit stand over two corners of the map.
    var taken = [{ id: null, box: [width - 44, 0, width, 110] }, { id: null, box: [width - 105, view.height - 18, width, view.height] }];
    var items = [];
    var chosen = this._station && places.of[this._station];
    var stops = plan.stops.filter((s) => s.lines.length && seen(s)).map((s) => {
      var ways = transportPlanCapsule(s);
      var [a, b] = [ways[0], ways[ways.length - 1]];
      var hub = ways.length > 1;
      var room = hub ? 6 : 3;
      var x = (a.x + b.x) / 2;
      var y = (a.y + b.y) / 2;
      taken.push({ id: s.place.id, box: [Math.min(a.x, b.x) - room, Math.min(a.y, b.y) - room, Math.max(a.x, b.x) + room, Math.max(a.y, b.y) + room] });
      var rows = [{ text: s.place.name, size: TRANSPORT_MAP_FONT[0] }].concat(s.place.second ? { text: s.place.second, size: TRANSPORT_MAP_FONT[1] } : []);
      items.push({ id: s.place.id, x: x, y: y, r: room + Math.hypot(b.x - a.x, b.y - a.y) / 2, rows: rows, rank: ways.length * 2 + (plan.ends.some((e) => plan.stops[e.stop] === s) ? 1 : 0) });
      var round = (name, r) => `<circle class="${name}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${r.toFixed(1)}"/>`;
      var reach = room + Math.hypot(b.x - a.x, b.y - a.y) / 2;
      var open = `<g class="station${s.place === chosen ? ' sel' : ''}" role="button" tabindex="0" data-station="${transportEsc(s.place.id)}" aria-label="${transportEsc(s.place.name)}">${round('hit', reach + 6)}${round('pick', reach + 3)}`;
      if (!hub) return `${open}<circle class="stn" cx="${a.x.toFixed(1)}" cy="${a.y.toFixed(1)}" r="1.8"/></g>`;
      var bar = `d="M${a.x.toFixed(1)} ${a.y.toFixed(1)}L${b.x.toFixed(1)} ${b.y.toFixed(1)}"`;
      return `${open}<path class="hub" ${bar}/><path class="hub in" ${bar}/>${ways.map((w) => `<circle class="way" style="--c:${this._colors[w.line]}" cx="${w.x.toFixed(1)}" cy="${w.y.toFixed(1)}" r="3"/>`).join('')}</g>`;
    });
    var names = d.lines.map((l) => transportMapShort(l.name)).map((n) => [...new Set(TRANSPORT_MAP_SIGN.map((w) => transportPlanCut(n, 10, w)))]);
    var signs = transportPlanSigns(plan, names, taken, width, view.height).map((g) => {
      var c = this._colors[g.line];
      return `<g class="sign" style="--c:${c}"><rect x="${(g.x - g.w / 2).toFixed(1)}" y="${(g.y - 8).toFixed(1)}" width="${g.w.toFixed(1)}" height="16" rx="4"/><text x="${g.x.toFixed(1)}" y="${(g.y + 3.6).toFixed(1)}" style="fill:${transportMapInk(c)}">${transportEsc(g.text)}</text></g>`;
    });
    var labels = transportPlanLabels(items, plan.tracks, taken, width, view.height).map((l) => {
      var y = l.y;
      return l.rows.map((r, i) => {
        y += r.size * 1.12;
        return `<text class="lab${i ? ' other' : ''}" data-station="${transportEsc(l.id)}" aria-hidden="true" x="${l.x.toFixed(1)}" y="${(y - r.size * 0.24).toFixed(1)}" text-anchor="${l.anchor}">${transportEsc(r.text)}</text>`;
      }).join('');
    });
    return tracks.join('') + stops.join('') + labels.join('') + signs.join('');
  }

  // The city drawn for one view, standing under another. Its element is left alone by the rest of the drawing
  // (transportMorph keeps an element with a name of its own).
  _paintCity(view) {
    var el = this._root.querySelector('tp-city');
    if (!el || !this._city) return;
    if (el._city !== this._city) {
      el._city = this._city;
      el.innerHTML = `<svg viewBox="0 0 ${this._across} ${view.height}"><g>${this._city.paths}</g></svg>`;
    }
    el.querySelector('g')?.setAttribute('transform', transportPlanShift(this._city.view, view));
  }

  // The city under the view shown, once its tiles are there; the one of the view before stands in until then.
  async _loadCity() {
    if (!this._data || !this._drawn || this._config.background === 'none' || this._cityless || typeof fetch !== 'function' || !this._active()) return;
    var view = this._drawn;
    var width = this._across;
    var same = (v) => v && v.left === view.left && v.top === view.top && v.scale === view.scale && v.height === view.height;
    if (same(this._city?.view) || same(this._cityAsked)) return;
    this._cityAsked = view;
    try {
      var tiles = await transportCityLoad(transportCityTiles(view, width, view.height), () => this._hass.callWS({ type: 'map_tiles/access_token' }), (url, init) => fetch(url, init));
      if (this._cityAsked !== view) return;
      if (tiles) {
        // Pixels per kilometre at the middle of the view.
        var turn = Math.PI * (1 - 2 * (view.top + view.height / view.scale / 2));
        var paths = transportCityPaths(tiles, view, width, (view.scale * Math.cosh(turn)) / 40075);
        this._city = { view: view, paths: paths };
      }
    } catch (err) {
      // An older Home Assistant has no tiles to give: not asked again.
      if (err?.code === 'unknown_command') this._cityless = true;
    }
    if (this._cityAsked === view) this._cityAsked = null;
    // Not while a finger holds the map: the drawing is made again when it lets go.
    if (same(this._city?.view) && !this._pointers.size) this._render();
  }

  // A train: a train car at its place now, heading the way it runs (hidden when it is not on the map), as a button to
  // select it.
  _train(tr, now, t) {
    var c = this._colors[this._rows[tr.line]] || 'var(--tp-accent)';
    var p = this._place(tr, now);
    var at = p ? `transform="${transportMapAt(p)}"` : 'visibility="hidden"';
    return `<g class="train${p?.dwell ? ' dwell' : ''}${this._selected === tr.id ? ' sel' : ''}" style="--c:${c}" ${at} role="button" tabindex="0" data-id="${transportEsc(tr.id)}" aria-label="${transportEsc(this._label(tr, p, t))}">` +
      `<circle class="ring" r="${TRANSPORT_MAP_CAR[0] + 3}"/><path class="edge" d="${TRANSPORT_MAP_CAR_PATH}"/><path class="dot" d="${TRANSPORT_MAP_CAR_PATH}"/>` +
      `<path class="glass" d="${TRANSPORT_MAP_CAR_GLASS}"/></g>`;
  }

  // What a train is, in words: its line and destination, where it is or its next station, its delay.
  _label(tr, p, t) {
    var line = this._lines[tr.line];
    var parts = [transportFill(t.map_to, { line: line?.name || '', destination: tr.destination || '' })];
    if (p?.dwell && p.station) parts.push(transportFill(t.map_at, { station: this._names[p.station] || '' }));
    else if (p?.next) parts.push(transportFill(t.map_next, { station: this._names[p.next] || '' }));
    if (tr.delay != null) parts.push(tr.delay > 0 ? transportFill(t.late, { n: tr.delay }) : tr.delay < 0 ? transportFill(t.early, { n: -tr.delay }) : t.map_on_time);
    else parts.push(t.timetable);
    return parts.join(' · ');
  }

  _detail(t, now) {
    var tr = this._selected && this._data?.trains.find((x) => x.id === this._selected);
    var place = this._station && this._places.of[this._station];
    // What there is to say of its times when there is no list to show.
    var times = this._times;
    var word = !times || times.list?.length ? '' : times.failed ? t.map_times_error : !times.list ? t.map_times_loading : place ? t.map_no_departure : '';
    var note = word ? `<br><span class="hint">${transportEsc(word)}</span>` : '';
    if (place) return `<b>${transportEsc(place.name)}</b>${place.second ? ` <span class="hint">${transportEsc(place.second)}</span>` : ''}${note}`;
    if (!tr) return `<span class="hint">${transportEsc(t.map_hint)}</span>`;
    var p = this._place(tr, now);
    var line = this._lines[tr.line];
    var head = `<b>${transportEsc(transportFill(t.map_to, { line: line?.name || '', destination: tr.destination || '' }))}</b>`;
    return `${head}<br>${transportEsc(this._label(tr, p, t).split(' · ').slice(1).join(' · '))}${note}`;
  }

  // The times of what is chosen: the stations ahead of the train, or the next trains of the place.
  _timesList(t, now) {
    var ahead = (this._times?.list || []).filter((x) => x.time >= now);
    var place = this._station && this._places.of[this._station];
    if (!ahead.length || (!place && !this._data?.trains.some((x) => x.id === this._selected))) return '';
    var zone = this._times.zone || undefined;
    var time = (x) => `<time>${transportEsc(new Date(x.time * 1000).toLocaleTimeString(transportLocale(this._hass, this._config), { hour: '2-digit', minute: '2-digit', timeZone: zone }))}</time>`;
    var rows = ahead.map((x) => {
      if (!place) return `<li>${time(x)}<span class="to">${transportEsc(this._names[x.station] || x.name)}</span></li>`;
      var c = this._hues[x.line_id] || transportPlanColor(x);
      var late = x.delay > 0 ? `<span class="late">${transportEsc(transportFill(t.late_short, { n: x.delay }))}</span>` : '';
      return `<li>${time(x)}<span class="line" style="--c:${c};color:${transportMapInk(c)}">${transportEsc(transportMapShort(x.line))}</span><span class="to">${transportEsc(x.destination || '')}</span>${late}</li>`;
    });
    return `<ol class="times${place ? ' from' : ''}" tabindex="0" aria-label="${transportEsc(place ? t.map_departures : t.map_calls)}">${rows.join('')}</ol>`;
  }

  // Each train of the page with its dot, its place now and the time.
  _each(fn) {
    if (!this._data || !this._at) return;
    var now = this._clock();
    var byId = transportMapBy(this._data.trains, 'id');
    this._root.querySelectorAll('.train').forEach((el) => {
      var tr = byId[el.getAttribute('data-id')];
      if (tr) fn(el, tr, this._place(tr, now));
    });
  }

  _place(tr, now) {
    return transportMapPosition(tr.calls, this._at[this._rows[tr.line]] || {}, now, TRANSPORT_MAP_LEAD, TRANSPORT_MAP_TAIL);
  }

  // The dots at their places now: every frame, or every few seconds with reduced motion (then the texts too).
  _move(words) {
    this._each((el, _tr, p) => {
      if (!p) return el.setAttribute('visibility', 'hidden');
      el.removeAttribute('visibility');
      // Written when it changed only: most dots stand still from one frame to the next.
      var at = transportMapAt(p);
      if (el.getAttribute('transform') !== at) el.setAttribute('transform', at);
      el.classList.toggle('dwell', p.dwell);
    });
    if (words) this._describe();
  }

  // The words that follow the clock (what each train says of itself, the selected one's details), once a second; a text
  // is written only when it changed, so that a screen reader does not read it again.
  _describe() {
    var t = this._t();
    this._each((el, tr, p) => {
      var label = this._label(tr, p, t);
      if (el.getAttribute('aria-label') !== label) el.setAttribute('aria-label', label);
    });
    if (!this._data || !this._at) return;
    // What is said aloud is the first of the two: a list of times is not read out again each time a train passes.
    for (var [name, text] of [['detail', this._detail(t, this._clock())], ['times', this._timesList(t, this._clock())]]) {
      var el = this._root?.querySelector(`[data-${name}]`);
      if (el) transportMorph(el, text);
    }
  }

  // A train or a place chosen, in the stead of the other; the same again, or nothing: none.
  _select(train, station) {
    this._selected = train && train !== this._selected ? train : null;
    this._station = station && station !== this._station ? station : null;
    this._times = null;
    this._timesGen++;
    this._root.querySelectorAll('.train').forEach((el) => {
      el.classList.toggle('sel', el.getAttribute('data-id') === this._selected);
    });
    this._root.querySelectorAll('.station').forEach((el) => {
      el.classList.toggle('sel', el.getAttribute('data-station') === this._station);
    });
    this._askTimes();
    this._describe();
  }

  // ── Closer, further, along ────────────────────────────────────────────────────────────────────────────────────────
  _zoom(factor, x = this._across / 2, y = this._drawn.height / 2) {
    this._look(transportPlanZoom(this._drawn, this._fit, factor, x, y, this._across));
    this._render();
  }

  _look(view) {
    this._view = view.scale > this._fit.scale ? view : null;
  }

  // A point of the page in the units of the drawing.
  _point(ev) {
    var box = this._root.querySelector('svg.net').getBoundingClientRect();
    var ratio = this._across / (box.width || this._across);
    return [(ev.clientX - box.left) * ratio, (ev.clientY - box.top) * ratio];
  }

  // The wheel alone scrolls the page; with Ctrl (what a pinch on a touchpad sends) it zooms.
  _onWheel(ev) {
    if (!(ev.ctrlKey || ev.metaKey) || !ev.target.closest?.('svg.net')) return;
    ev.preventDefault();
    this._zoom(Math.exp(-ev.deltaY / 200), ...this._point(ev));
  }

  // One finger (or the mouse) moves the map once it is zoomed, two zoom it. The drawing is moved as it is meanwhile, and
  // made again when they let go.
  _onPointer(ev) {
    if (ev.type === 'pointerdown') {
      if (!ev.target.closest?.('svg.net') || ev.button > 0) return;
      if (!this._pointers.size) this._dragged = false;
      this._pointers.set(ev.pointerId, this._point(ev));
    } else if (!this._pointers.has(ev.pointerId)) return;
    else if (ev.type === 'pointermove') this._pointers.set(ev.pointerId, this._point(ev));
    else this._pointers.delete(ev.pointerId);
    var points = [...this._pointers.values()];
    var [a, b] = [points[0], points[1] || points[0]];
    if (ev.type !== 'pointermove') {
      // A finger more or less: the gesture starts again from where the map is now.
      this._grab = points.length ? { x: (a[0] + b[0]) / 2, y: (a[1] + b[1]) / 2, apart: Math.hypot(a[0] - b[0], a[1] - b[1]), view: this._view || this._fit } : null;
      if (!points.length && this._dragged) this._render();
      return;
    }
    var g = this._grab;
    var [x, y] = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    if (points.length < 2 && g.view.scale === this._fit.scale) return;
    if (!this._dragged && points.length < 2 && Math.hypot(x - g.x, y - g.y) < TRANSPORT_MAP_SLIP) return;
    if (!this._dragged) ev.target.setPointerCapture?.(ev.pointerId);
    this._dragged = true;
    var view = points.length > 1 && g.apart ? transportPlanZoom(g.view, this._fit, Math.hypot(a[0] - b[0], a[1] - b[1]) / g.apart, g.x, g.y, this._across) : g.view;
    view = transportPlanHold(Object.assign({}, view, { left: view.left - (x - g.x) / view.scale, top: view.top - (y - g.y) / view.scale }), this._fit, this._across);
    this._look(view);
    this._root.querySelector('.plane')?.setAttribute('transform', transportPlanShift(this._drawn, view));
    this._paintCity(view);
  }

  _onClick(ev) {
    // The click that ends a drag is not a choice.
    if (this._dragged) {
      this._dragged = false;
      if (ev.target.closest?.('svg.net')) return;
    }
    var el = ev.target.closest?.('[data-action], .train, [data-station]');
    // The times may be scrolled and copied.
    if (!el && ev.target.closest?.('.detail')) return;
    var action = el?.getAttribute('data-action');
    if (action === 'in') return this._zoom(TRANSPORT_MAP_STEP);
    if (action === 'out') return this._zoom(1 / TRANSPORT_MAP_STEP);
    if (action === 'whole') return this._zoom(0);
    if (action === 'retry') {
      this._state = this._data ? this._state : 'loading';
      this._render();
      return this._fetch();
    }
    this._select(el?.getAttribute('data-id'), el?.getAttribute('data-station'));
  }

  _onKey(ev) {
    if (ev.key === 'Escape') return this._select(null);
    var way = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[ev.key];
    if (way && this._view && ev.target.closest?.('.map')) {
      ev.preventDefault();
      var v = this._view;
      this._look(transportPlanHold(Object.assign({}, v, { left: v.left + (way[0] * 80) / v.scale, top: v.top + (way[1] * 80) / v.scale }), this._fit, this._across));
      return this._render();
    }
    if ((ev.key === 'Enter' || ev.key === ' ') && ev.target.closest?.('.train, .station')) {
      ev.preventDefault();
      this._onClick(ev);
    }
  }
}
