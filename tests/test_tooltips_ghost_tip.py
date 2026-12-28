"""Solo Cycle 017 — tooltips.js must not render ghost tips on detached anchors.

Bug (Cycle 016 audit note): the pointerover showTimer closes over `resolved`.
If app.js re-renders innerHTML during the 170 ms hover delay (job progress,
gallery updates), the timer fires against a DETACHED element:
getBoundingClientRect() returns a zero rect, positionTip clamps the tip into
the viewport corner, and `visible`/`currentTarget` keep the ghost tip alive
(pointermove tracks the zero rect) until mousedown/scroll/Escape.

Fix: bail on `isConnected === false` (strict, so environments without the
property keep old behavior) in three places:
  1. the showTimer callback — clears currentTarget instead of rendering,
  2. the pointermove handler — hides the tip when the anchor detaches,
  3. renderTip itself — refuses stale anchors (covers the focusin path).

Hermetic: node --check syntax gate, source-order invariant, and a functional
DOM-shim harness driven through node (no browser, no network). The shim marks
detached elements (parentElement === null) and returns a zero rect for them,
mirroring real browser behavior.
"""

import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLTIPS_JS = ROOT / "web" / "tooltips.js"

NODE = shutil.which("node")

HARNESS = r"""
'use strict';
// Minimal DOM shim: enough for tooltips.js's IIFE + pointerover/pointermove flow.
function matchSimple(el, sel) {
  sel = sel.trim();
  if (!sel || sel.startsWith(':')) return false; // pseudo-classes: never match
  const m = sel.match(/^([a-zA-Z][\w-]*)?(?:\.([\w-]+))?(?:#([\w-]+))?(?:\[([\w-]+)(?:="([^"]*)")?\])?$/);
  if (!m) return false;
  const [, tag, cls, id, attr, aval] = m;
  if (tag && el.tagName !== tag.toUpperCase()) return false;
  if (cls && !(el.attrs.class || '').split(/\s+/).includes(cls)) return false;
  if (id && (el.id || el.attrs.id) !== id) return false;
  if (attr && !(attr in el.attrs)) return false;
  if (attr && aval !== undefined && el.attrs[attr] !== aval) return false;
  return true;
}
function matchSel(el, sel) {
  const parts = sel.trim().split(/\s+/);
  return matchSimple(el, parts[parts.length - 1]);
}
function mkEl(tag, attrs) {
  const el = {
    tagName: (tag || 'div').toUpperCase(),
    nodeType: 1,
    attrs: Object.assign({}, attrs),
    children: [],
    parentElement: null,
    textContent: '',
    id: '',
    dataset: {},
    style: {},
    value: undefined,
    offsetWidth: 0,
    offsetHeight: 0,
    rect: { width: 10, height: 10, top: 5, left: 5, right: 15, bottom: 15 },
  };
  const classes = new Set();
  el.classList = {
    add(c) { classes.add(c); },
    remove(c) { classes.delete(c); },
    toggle(c, force) {
      if (force === undefined) { classes.has(c) ? classes.delete(c) : classes.add(c); }
      else if (force) classes.add(c); else classes.delete(c);
    },
    contains(c) { return classes.has(c); },
  };
  // Live connectivity, mirroring the browser: connected iff an ancestor is body.
  Object.defineProperty(el, 'isConnected', {
    get() {
      let cur = el;
      while (cur) { if (cur === body) return true; cur = cur.parentElement; }
      return false;
    },
  });
  el.setAttribute = (k, v) => { el.attrs[k] = String(v); };
  el.getAttribute = (k) => (k in el.attrs ? el.attrs[k] : null);
  el.hasAttribute = (k) => k in el.attrs;
  el.removeAttribute = (k) => { delete el.attrs[k]; };
  el.appendChild = (c) => { el.children.push(c); c.parentElement = el; return c; };
  // Detached elements report a zero rect, exactly like a real browser.
  el.getBoundingClientRect = () => (el.isConnected === false
    ? { width: 0, height: 0, top: 0, left: 0, right: 0, bottom: 0 }
    : el.rect);
  el.matches = (sel) => sel.split(',').some((s) => matchSel(el, s));
  el.closest = (sel) => {
    let cur = el;
    while (cur && cur.nodeType === 1) {
      if (sel.split(',').some((s) => matchSel(cur, s))) return cur;
      cur = cur.parentElement;
    }
    return null;
  };
  el.querySelectorAll = (sel) => {
    const out = [];
    (function walk(n) {
      if (sel.split(',').some((s) => matchSel(n, s))) out.push(n);
      n.children.forEach(walk);
    })(el);
    return out;
  };
  el.querySelector = (sel) => el.querySelectorAll(sel)[0] || null;
  Object.defineProperty(el, 'innerHTML', {
    set(html) {
      el.children = [];
      const re = /class="([^"]+)"/g;
      let mm;
      while ((mm = re.exec(html))) el.appendChild(mkEl('div', { class: mm[1] }));
    },
    get() { return ''; },
  });
  return el;
}
const body = mkEl('body');
const handlers = {};
global.window = { innerWidth: 1200, innerHeight: 800 };
global.document = {
  readyState: 'complete',
  body,
  createElement: (t) => mkEl(t),
  getElementById: (id) => {
    const found = [];
    (function walk(n) { if ((n.id || n.attrs.id) === id) found.push(n); n.children.forEach(walk); })(body);
    return found[0] || null;
  },
  querySelector: (sel) => body.querySelector(sel),
  querySelectorAll: (sel) => body.querySelectorAll(sel),
  addEventListener: (ev, fn) => { (handlers[ev] = handlers[ev] || []).push(fn); },
};
// Simulate an app.js innerHTML re-render: drop the element from the tree.
function detach(el) {
  const p = el.parentElement;
  if (p) p.children = p.children.filter((c) => c !== el);
  el.parentElement = null;
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
require(process.argv[1]);
const over = (handlers.pointerover || [])[0];
const move = (handlers.pointermove || [])[0];
if (!over || !move) { console.log('NO_HANDLERS'); process.exit(1); }
const tip = document.getElementById('app-hover-tip');

(async () => {
  // Scenario A (the bug): hover, then the DOM re-renders during the show
  // delay. The pending timer must NOT render a tip for the detached anchor.
  const spanA = mkEl('span', { title: 'ghost A' });
  body.appendChild(spanA);
  over({ target: spanA, pointerType: 'mouse', clientX: 100, clientY: 100 });
  detach(spanA);
  await sleep(300); // SHOW_DELAY_IDLE is 170 ms
  const aVisible = tip.classList.contains('is-visible');

  // Scenario B (regression guard): hover with the anchor still attached —
  // the tip must render normally.
  const spanB = mkEl('span', { title: 'real B' });
  body.appendChild(spanB);
  over({ target: spanB, pointerType: 'mouse', clientX: 100, clientY: 100 });
  await sleep(300);
  const bVisible = tip.classList.contains('is-visible');

  // Scenario C (pointermove ghost cleanup): tip visible, then the anchor
  // detaches. pointermove must hide the tip instead of tracking a zero rect.
  detach(spanB);
  move({ pointerType: 'mouse', clientX: 50, clientY: 50 });
  const cVisible = tip.classList.contains('is-visible');

  console.log(JSON.stringify({ aVisible, bVisible, cVisible }));
  process.exit(0);
})().catch((e) => { console.error('HARNESS_ERROR', e && e.stack || e); process.exit(1); });
"""


def _node_available():
    return NODE is not None


def test_tooltips_js_syntax():
    """node --check must pass on tooltips.js."""
    if not _node_available():
        return
    r = subprocess.run([NODE, "--check", str(TOOLTIPS_JS)],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, f"node --check failed: {r.stderr}"


def test_stale_anchor_guards_present():
    """Source invariant: all three bail-out guards exist in the right places."""
    src = TOOLTIPS_JS.read_text()
    # 1. showTimer callback must bail on a detached anchor before rendering.
    i_timer = src.index("showTimer = setTimeout(")
    i_guard = src.index("resolved.el.isConnected === false", i_timer)
    i_render = src.index("renderTip(resolved)", i_guard)
    assert i_guard < i_render, (
        "showTimer callback must check isConnected before renderTip(resolved), "
        "otherwise a DOM re-render during the hover delay ghosts a tip")
    # 2. pointermove must hide when the tracked anchor detaches.
    i_move = src.index("addEventListener('pointermove'")
    i_move_guard = src.index("currentTarget.isConnected === false", i_move)
    assert i_move_guard < src.index("getBoundingClientRect()", i_move_guard), (
        "pointermove must guard currentTarget.isConnected before measuring")
    # 3. renderTip itself must refuse stale anchors (covers the focusin path).
    i_fn = src.index("function renderTip(resolved) {")
    assert "isConnected === false" in src[i_fn:i_fn + 400], (
        "renderTip must refuse detached anchors")


def test_no_ghost_tip_on_detached_anchor():
    """Functional: detached-during-delay renders nothing; attached still works;
    pointermove hides a tip whose anchor detached."""
    if not _node_available():
        return
    r = subprocess.run([NODE, "-e", HARNESS, str(TOOLTIPS_JS)],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, f"harness failed: {r.stderr}"
    res = json.loads(r.stdout.strip().splitlines()[-1])
    assert res["aVisible"] is False, (
        f"ghost tip rendered for detached anchor: {res}")
    assert res["bVisible"] is True, (
        f"normal hover stopped rendering tips: {res}")
    assert res["cVisible"] is False, (
        f"pointermove kept tracking a detached anchor: {res}")