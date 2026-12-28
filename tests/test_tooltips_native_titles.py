"""Solo Cycle 016 — tooltips.js must not destroy native title attributes.

Bug: suppressNativeTitles() ran before resolveTip(). It walks up to 4 ancestor
levels, but resolveTip()'s universal fallback reads only 3 (plus a data-*
sweep), so an element whose nearest title-bearing ancestor sat at depth 4 —
or whose lookup resolved to null — had its title permanently moved into
data-native-title even though no custom tip would ever render for it. The
native tooltip was destroyed and nothing replaced it.

Fix: resolve first; suppress only when a custom tip actually replaces the
native text (resolveTip's fallback reads data-native-title || title, so the
move is lossless whenever the tip renders).

Hermetic: node --check syntax gate, source-order invariant, and a functional
DOM-shim harness driven through node (no browser, no network).
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLTIPS_JS = ROOT / "web" / "tooltips.js"

NODE = shutil.which("node")

HARNESS = r"""
'use strict';
// Minimal DOM shim: enough for tooltips.js's IIFE + pointerover flow.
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
  // descendant selectors: only the last token matters for matches/closest here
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
  el.classList = {
    add() {}, remove() {}, toggle() {},
    contains(c) { return (el.attrs.class || '').split(/\s+/).includes(c); },
  };
  el.setAttribute = (k, v) => { el.attrs[k] = String(v); };
  el.getAttribute = (k) => (k in el.attrs ? el.attrs[k] : null);
  el.hasAttribute = (k) => k in el.attrs;
  el.removeAttribute = (k) => { delete el.attrs[k]; };
  el.appendChild = (c) => { el.children.push(c); c.parentElement = el; return c; };
  el.getBoundingClientRect = () => el.rect;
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
require(process.argv[1]);
const over = (handlers.pointerover || [])[0];
if (!over) { console.log('NO_POINTEROVER_HANDLER'); process.exit(1); }

// Scenario A (the bug): title sits on an ancestor 3 levels up (depth 4 from
// the span counting itself); resolveTip's fallback reads only 3 levels, so no
// custom tip can render. The native title MUST survive untouched.
const divA = mkEl('div', { title: 'native title A' });
const spanA = mkEl('span');
divA.appendChild(mkEl('div')).appendChild(mkEl('div')).appendChild(spanA);
body.appendChild(divA);
over({ target: spanA });
const a = { title: divA.getAttribute('title'), data: divA.getAttribute('data-native-title') };

// Scenario B (regression guard): title on the direct parent (depth 1). The
// tip renders, so the title is moved to data-native-title and title removed.
const divB = mkEl('div', { title: 'native title B' });
const spanB = mkEl('span');
divB.appendChild(spanB);
body.appendChild(divB);
over({ target: spanB });
const b = { title: divB.getAttribute('title'), data: divB.getAttribute('data-native-title') };

console.log(JSON.stringify({ a, b }));
process.exit(0);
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


def test_suppress_runs_only_after_resolution():
    """Source invariant: suppressNativeTitles must be called only after the
    `if (!resolved) return;` guard inside the pointerover handler."""
    src = TOOLTIPS_JS.read_text()
    guard = src.index("if (!resolved) return;")
    suppress_call = src.index("suppressNativeTitles(e.target);")
    assert suppress_call > guard, (
        "suppressNativeTitles must run after the resolution guard, otherwise "
        "titles with no resolvable custom tip are destroyed")
    # Exactly one call site inside the handler.
    assert src.count("suppressNativeTitles(e.target);") == 1


def test_native_titles_survive_when_no_tip_resolves():
    """Functional: depth-4 title survives; depth-1 title is moved to
    data-native-title only when the tip actually renders."""
    if not _node_available():
        return
    r = subprocess.run([NODE, "-e", HARNESS, str(TOOLTIPS_JS)],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, f"harness failed: {r.stderr}"
    out = r.stdout.strip().splitlines()[-1]
    res = json.loads(out)
    # Scenario A: bug fixed — title untouched, no data-native-title.
    assert res["a"]["title"] == "native title A", (
        f"depth-4 native title was destroyed: {res['a']}")
    assert res["a"]["data"] is None
    # Scenario B: tip renders — title moved, not duplicated.
    assert res["b"]["title"] is None, f"title should be removed: {res['b']}"
    assert res["b"]["data"] == "native title B"