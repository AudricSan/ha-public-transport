// ── The banner shared by the cards ────────────────────────────────────────────
// The illustrated header of the departures, mini, bikes and network map cards: its styles, its markup and the fitting
// of its status pill. A card builds the pieces (round icon, title row with its pill, the lines of text, the scene) and
// gives them to transportBannerHtml; the host of the styles needs `container: tp-card / inline-size` on its <ha-card>.
import { transportEsc, transportTextWidth } from "./i18n-helpers.js";

export var TRANSPORT_BANNER_STYLES = `
  .dot { width: 6px; height: 6px; border-radius: 50%; background: var(--c, var(--tp-ok)); flex: none; display: inline-block; }

  /* ── Banner (90px): the sky, a 10px strip for the street or the track under the whole width, the scene at the right. ── */
  .banner { --g: 10px; --sw: min(calc((90px - var(--g)) * 2.5), 62%);
            --sky1: #eef5fd; --sky2: #cfe3f7; --ink-h: #10283f; --ink-s: #3d5670;
            --far: #b9cfe4; --lit: #e6f1fb; --lit-o: .9; --walk: #dfe3e8; --body: #f6f8fa; --win: #4a5a6e; --bwin: #dff1fb; --lamp: #fff;
            --si-ontime: #2e8b3a; --si-late: #c77700; --si-disrupted: #d93025; --si-none: #7d8794;
            position: relative; height: 90px; overflow: hidden; color: var(--ink-h);
            background: linear-gradient(115deg, var(--sky1), var(--sky2)); }
  .banner.night { --sky1: #17233a; --sky2: #26385c; --ink-h: #eef3fa; --ink-s: rgba(255,255,255,.8);
                  --far: #2b3b59; --lit: #ffcf6e; --lit-o: .7; --walk: #4b525c; --body: #d8dce2; --win: #ffe9a8; --bwin: #ffe9a8; --lamp: #ffe9a8;
                  --si-ontime: #7fdc8a; --si-late: #f5c062; --si-disrupted: #ff8a80; --si-none: #9aa3ad; }
  .ground { position: absolute; left: 0; right: 0; bottom: 0; height: var(--g); }
  .g-road { background: #858c94; box-shadow: inset 0 1px 0 #6f767d; }
  .g-road::after { content: ""; position: absolute; left: 0; right: 0; top: calc(50% - .8px); height: 1.6px;
                   background: repeating-linear-gradient(90deg, rgba(255,255,255,.85) 0 9px, transparent 9px 18px); }
  .banner.night .g-road { background: #2c323b; }
  .g-rail { background: #9aa1a9 repeating-linear-gradient(90deg, #7d6a58 0 3px, transparent 3px 10px); box-shadow: inset 0 2px 0 #6f767d, inset 0 -2px 0 #6f767d; }
  .banner.night .g-rail { background-color: #2c323b; }
  .scene { position: absolute; right: 0; bottom: var(--g); width: var(--sw); height: calc(100% - var(--g)); overflow: visible; }
  .scene .stars { display: none; fill: #fff; opacity: .8; } .banner.night .scene .stars { display: inline; }
  .scene .tw { animation: tp-glow 2.4s ease-in-out infinite alternate; }
  .scene .far rect { fill: var(--far); opacity: .9; } .scene .lit rect { fill: var(--lit); opacity: var(--lit-o); }
  .scene .walk { fill: var(--walk); } .scene .pole { fill: #5f6b7a; } .scene .board { fill: #101418; }
  .scene .bline, .scene .bmin { font: 700 5.4px ui-monospace, monospace; } .scene .bmin { fill: #ffb02e; }
  .banner.st-disrupted .scene .bmin { fill: #ff6b6b; }
  .scene .late rect { fill: #ffb02e; } .scene .late text { font: 700 4.6px ui-monospace, monospace; fill: #1a1d22; }
  .scene .alert path { fill: #e5484d; stroke: #fff; stroke-width: .6; stroke-linejoin: round; } .scene .alert text { font: 700 6px Roboto, sans-serif; fill: #fff; }
  .scene .alert { animation: tp-glow .8s ease-in-out infinite alternate; }
  .scene .catenary path { stroke: #6c757d; stroke-width: .6; fill: none; }
  .scene .body { fill: var(--body); stroke: #9aa3ae; stroke-width: .6; } .scene .win { fill: var(--win); } .scene .bwin { fill: var(--bwin); }
  .scene .wheel circle { fill: #22262b; } .scene .lamp { fill: var(--lamp); }
  .scene .gtext { font: 700 4.4px ui-monospace, monospace; fill: #ffd65a; } .scene .disc { font: 700 4.4px Roboto, sans-serif; }
  .scene .pa { stroke: #4b5560; stroke-width: .8; fill: none; }
  .scene .beam { display: none; fill: #ffe9a8; opacity: .3; } .banner.night .scene .beam { display: inline; }
  .scene .puff circle { fill: rgba(140,150,160,.5); opacity: 0; }
  .scene .blink { animation: tp-blink 1.2s steps(2) infinite; }
  .scene .wave { fill: none; stroke: var(--tp-ok); stroke-width: .8; transform-box: fill-box; transform-origin: center; animation: tp-wave 1.8s ease-out infinite; }
  .scene .wave.d1 { animation-delay: -.6s; } .scene .wave.d2 { animation-delay: -1.2s; }
  .scene .veh.empty { display: none; }
  /* Arriving: the vehicle drives in and stops at the stop (at rest, in stills and with reduced motion: at the stop). */
  .scene .veh.arriving { animation: tp-arrive 4s cubic-bezier(.25,.7,.3,1) infinite; }
  /* Waiting: the vehicle idles at the stop, engine running. */
  .scene .veh.waiting { animation: tp-idle 1.6s ease-in-out infinite; }
  .scene .veh.waiting .puff circle { animation: tp-puff 1.6s ease-out infinite; }
  /* The text, on the sky at the left of the scene: the round icon (its color tells the status) with the network's logo. */
  .htext { position: absolute; left: 14px; top: 0; bottom: var(--g); right: calc(var(--sw) + 4px);
           display: flex; align-items: center; gap: 10px; min-width: 0; }
  .banner.plain .htext { bottom: 0; right: 48px; }
  .logo { position: relative; flex: none; width: 40px; height: 40px; border-radius: 50%; display: grid; place-items: center;
          color: var(--si-ontime); background: rgba(255,255,255,.62); box-shadow: inset 0 0 0 1px rgba(16,40,63,.1); }
  .banner.night .logo { background: rgba(255,255,255,.12); box-shadow: inset 0 0 0 1px rgba(255,255,255,.16); }
  .banner.st-late .logo { color: var(--si-late); } .banner.st-disrupted .logo { color: var(--si-disrupted); } .banner.st-none .logo { color: var(--si-none); }
  .logo .icon { width: 24px; height: 24px; }
  /* The network's logo on a white tile at the icon's bottom right, readable by day and by night (scoped to the icon:
     the map card's own drawing is an svg.net). */
  .logo .net { position: absolute; right: -6px; bottom: -4px; height: 16px; min-width: 16px; max-width: 30px; padding: 2px 3px; box-sizing: border-box;
         border-radius: 5px; background: #fff; display: grid; place-items: center; box-shadow: 0 0 0 1px rgba(13,42,69,.16), 0 1px 3px rgba(13,42,69,.18); }
  .logo .net img { max-width: 100%; max-height: 100%; object-fit: contain; display: block; }
  .titles { flex: 1 1 auto; min-width: 0; display: flex; flex-direction: column; gap: 0; }
  .name { font-size: 16px; font-weight: 500; line-height: 1.25; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  :host([hide-title]) .banner:not(.mini) .name { display: none; }
  .stats { display: flex; align-items: center; gap: 6px; font-size: 13px; line-height: 17px; color: var(--ink-s); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; min-width: 0; }
  .stats.error { color: color-mix(in srgb, var(--tp-crit) 70%, var(--ink-h)); white-space: normal; }
  /* The header buttons (refresh, expand / collapse) on one line in the top right corner: 24 px frosted rounds. */
  .tools { position: absolute; z-index: 2; top: 5px; right: 5px; display: flex; align-items: center; gap: 4px; }
  .iconbtn { all: unset; flex: none; cursor: pointer; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; box-sizing: border-box;
             color: #33506b; background: rgba(255,255,255,.55); box-shadow: inset 0 0 0 1px rgba(255,255,255,.7); backdrop-filter: blur(4px); }
  .banner.night .iconbtn { color: #fff; background: rgba(255,255,255,.12); box-shadow: inset 0 0 0 1px rgba(255,255,255,.2); }
  .iconbtn .icon { width: 16px; height: 16px; }
  .iconbtn:hover { background: rgba(255,255,255,.75); } .banner.night .iconbtn:hover { background: rgba(255,255,255,.22); }
  /* The text may run 16 px over the pale left edge of the skyline, so that a short title keeps its pill beside it. */
  .htext { right: max(calc(var(--sw) - 16px), var(--tw, 0px)); container: tp-head / inline-size; }
  .banner.plain .htext { right: var(--tw, 48px); }
  /* The status pill right after the title, centred on it, when the whole title and the whole label fit there. */
  .trow { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .trow > .name, .trow > .mline { flex: 0 1 auto; min-width: 0; }
  .trow .mline .dest { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
  .hpill { flex: none; display: inline-flex; align-items: center; gap: 4px; padding: 1px 8px; border-radius: 12px; font-size: 11px; font-weight: 500;
           line-height: 16px; white-space: nowrap; box-sizing: border-box; max-width: none; overflow: hidden; --c: var(--si-ontime);
           background: color-mix(in srgb, var(--c) 18%, rgba(255,255,255,.78)); color: color-mix(in srgb, var(--c) 45%, #0d2a45); }
  .hpill .t { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
  .hpill .dot { background: var(--c); }
  .banner.night .hpill { background: color-mix(in srgb, var(--c) 30%, rgba(8,18,38,.55)); color: color-mix(in srgb, var(--c) 35%, #ffffff); }
  .banner.st-late .hpill { --c: var(--si-late); } .banner.st-disrupted .hpill { --c: var(--si-disrupted); } .banner.st-none .hpill { --c: var(--si-none); }
  /* Not enough room beside the whole title for the whole pill (measured by the card, see _fitPill): the pill on its own
     line under the other lines (kept to one line); still no room, or very narrow: its dot only. */
  .titles.below { display: grid; grid-template-columns: minmax(0, 1fr); justify-items: start; }
  .titles.below .trow { display: contents; } .titles.below .trow > .name, .titles.below .trow > .mline { max-width: 100%; }
  .titles.below > :not(.trow) { justify-self: stretch; }
  .titles.below .hpill { order: 9; max-width: 100%; margin-top: 2px; }
  .titles.below > .stats { white-space: nowrap; }
  .titles.dot-only .hpill { padding: 4px; }
  .titles.dot-only .hpill .t { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); }
  @container tp-card (max-width: 200px) { .hpill { padding: 4px; } .hpill .t { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); } }
  .iconbtn.spinning .icon { animation: tp-spin 1s linear infinite; }
  .tools .chip { background: rgba(255,255,255,.75); } .banner.night .tools .chip { background: rgba(10,20,40,.5); color: color-mix(in srgb, var(--c) 45%, #fff); }
  .banner .stats { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 12px; color: var(--secondary-text-color); }
  .banner .stats { color: var(--ink-s); flex-wrap: nowrap; }
  /* Narrow cards: the icon gives way, then the scene. */
  @container tp-card (max-width: 360px) { .logo { display: none; } }
  @container tp-card (max-width: 250px) { .scene { display: none; } .htext { right: var(--tw, 44px); } }
  @keyframes tp-arrive { 0% { transform: translateX(-90px); opacity: 0; } 15% { opacity: 1; } 60%, 100% { transform: translateX(0); } }
  @keyframes tp-idle { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-.5px); } }
  @keyframes tp-blink { 50% { opacity: .2; } }
  @keyframes tp-puff { 0% { opacity: .9; transform: translate(0, 0) scale(.6); } 100% { opacity: 0; transform: translate(-6px, -4px) scale(1.6); } }
  @keyframes tp-wave { from { transform: scale(.55); opacity: .9; } to { transform: scale(1.35); opacity: 0; } }
  @keyframes tp-glow { from { opacity: .45; } to { opacity: 1; } }
  @keyframes tp-spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
`;

// The status pill of the banner's title row: a dot and a label (its colour comes from the banner's st-* class).
export function transportBannerPill(text) {
  return `<span class="hpill" title="${transportEsc(text)}"><span class="dot"></span><span class="t">${transportEsc(text)}</span></span>`;
}

// The banner: the ground strip and the scene (none: the plain header), the round icon and the text at the left, the
// buttons at the top right. `kind` is the class of the vehicle or card (bus, metro, mini bus, mob, train ...), `status`
// ontime | late | disrupted | none, `tools` the buttons' HTML, `tw` the width kept clear of them for the text.
export function transportBannerHtml(o) {
  return `<div class="banner ${o.kind}${o.night ? ' night' : ''}${o.scene ? '' : ' plain'} st-${o.status}" style="--tw:${o.tw}px">` +
    `${o.scene ? `<div class="ground g-${o.ground}"></div>` : ''}${o.scene || ''}<div class="htext">${o.icon}<div class="titles">${o.text}</div></div>` +
    `${o.tools ? `<div class="tools">${o.tools}</div>` : ''}</div>`;
}

// The banner's status pill goes right after the title only when the whole title (for the next departure's line: its
// badge and its whole destination) and the whole label fit there; otherwise it takes a line of its own under the
// other lines (.titles.below, those kept to one line). When the label does not fit that line either, or the banner
// has no room for the lines above its ground strip, the pill keeps its dot only (.titles.dot-only, back beside the
// title when the dot fits there). Measured after render, so that it holds in every language. `host` is the card (its
// shadow root, `_root`, and the wait for <ha-card> kept in `_pillWait`).
export function transportFitPill(host) {
  // Home Assistant's <ha-card> (a Lit element) shows its content only from its first update, a microtask after it
  // is connected: measured before, everything is 0 px wide and the pill lands on the wrong line. Fitted then.
  const haCard = host._root?.querySelector?.('ha-card');
  if (haCard && haCard.hasUpdated === false) {
    host._pillWait ??= (haCard.updateComplete?.then ? haCard.updateComplete : new Promise((r) => requestAnimationFrame(r))).then(() => {
      host._pillWait = null;
      transportFitPill(host);
    });
    return;
  }
  if (typeof getComputedStyle !== 'function') return;
  (host._root?.querySelectorAll?.('.banner .titles') || []).forEach((t) => {
    var pill = t.querySelector('.trow > .hpill');
    t.classList.remove('below', 'dot-only');
    if (!pill?.getClientRects().length) return;
    var row = pill.parentElement;
    var head = row.firstElementChild;
    var text = head?.classList.contains('mline') ? head.querySelector('.dest') : head;
    var fits = () => {
      var title = 0;
      if (head && head !== pill && text && getComputedStyle(head).display !== 'none') {
        var lead = head === text ? 0 : text.getBoundingClientRect().left - head.getBoundingClientRect().left;
        title = lead + transportTextWidth(text) + (parseFloat(getComputedStyle(row).columnGap) || 0);
      }
      return title + pill.getBoundingClientRect().width <= row.getBoundingClientRect().width + 0.05;
    };
    if (fits()) return;
    t.classList.add('below');
    for (var line of t.querySelectorAll(':scope > .stats')) line.title = line.scrollWidth > line.clientWidth ? line.textContent.trim() : '';
    var label = pill.querySelector('.t');
    var banner = t.closest('.banner');
    var tb = t.getBoundingClientRect();
    var bb = banner.getBoundingClientRect();
    var ground = banner.querySelector('.ground') ? parseFloat(getComputedStyle(banner).getPropertyValue('--g')) || 0 : 0;
    var tall = tb.top < bb.top - 0.5 || tb.bottom > bb.bottom - ground + 0.5;
    if (!tall && !(label && transportTextWidth(label) > label.getBoundingClientRect().width + 0.05)) return;
    t.classList.add('dot-only');
    t.classList.remove('below');
    if (!fits()) t.classList.add('below');
  });
}
