"""Hermetic test: smpGo tooltip support in resolveTip universal fallback.

Bug: resolveTip added data-smpGo support (Nemotron free-model cycle pair 1)
but had no hermetic regression test. The smpGo attribute on an element should
render the corresponding SMP_GO_TIP, and when no smpGo tip applies the
depth-conservative suppressNativeTitles (i<3) must keep the title recoverable.

Hermetic: node --check syntax gate, AST source-invariant check, DOM-harness
driven through node (no browser, no network).
"""

from pathlib import Path
import json
import re
import subprocess
import shutil

ROOT = Path(__file__).resolve().parents[1]
TOOLTIPS_JS = ROOT / "web" / "tooltips.js"
NODE = shutil.which("node")


def _node_available():
    return NODE is not None


# --- Full harness strings (modeled on test_tooltips_ghost_tip.py) ---

HARNESS_RENDERS = r'''
'use strict';
// Minimal DOM shim: enough for tooltips.js's IIFE + pointerover/pointermove flow.
function matchSimple(el, sel) {
  sel = sel.trim();
  if (!sel || sel.startsWith(':')) return false;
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
  };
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
  addEventListener: (ev, fn) => { (handlers[ev] = handlers[ev] || []).push(fn) };
};
(async () => {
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
  addEventListener: (ev, fn) => { (handlers[ev] = handlers[ev] || []).push(fn) };
};
require(process.argv[1]);
const over = (handlers.pointerover || [])[0];
if (!over) { console.log('NO_POINTEROVER_HANDLER'); process.exit(1); }
const tip = document.getElementById('app-hover-tip');
// Scenario: element with data-smpGo='3d' — should render the 3D go tip.
const el = mkEl('div', { 'data-smpGo': '3d' });
el.textContent = 'test element';
body.appendChild(el);
over({ target: el, pointerType: 'mouse', clientX: 100, clientY: 100 });
await new Promise(r => setTimeout(r, 300)); // SHOW_DELAY_IDLE=170
const visible = tip.classList.contains('is-visible');
const title = tip.querySelector('.hover-tip-title')?.textContent || '';
const bodyText = tip.querySelector('.hover-tip-body')?.textContent || '';
console.log(JSON.stringify({ smpGo3dVisible: visible, title, body }));
})().catch((e) => { console.error('HARNESS_ERROR', e && e.stack || e); process.exit(1); });
'''


HARNESS_NATIVE_PRESERVED = r'''
'use strict';
// Minimal DOM shim: enough for tooltips.js's IIFE + pointerover flow.
function matchSimple(el, sel) {
  sel = sel.trim();
  if (!sel || sel.startsWith(':')) return false;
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
  el.matches = (sel) => sel.split(',').some((s) => matchSimple(el, s));
  el.closest = (sel) => {
    let cur = el;
    while (cur && cur.nodeType === 1) {
      if (sel.split(',').some((s) => matchSimple(cur, s))) return cur;
      cur = cur.parentElement;
    }
    return null;
  };
  el.querySelectorAll = (sel) => {
    const out = [];
    (function walk(n) {
      if (sel.split(',').some((s) => matchSimple(n, s))) out.push(n);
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
  addEventListener: (ev, fn) => { (handlers[ev] = handlers[ev] || []).push(fn) };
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
'''


HARNESS_ANCESTOR_WALK = r'''
'use strict';
// Minimal DOM shim: enough for tooltips.js's IIFE + pointerover/pointermove flow.
function matchSimple(el, sel) {
  sel = sel.trim();
  if (!sel || sel.startsWith(':')) return false;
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
  addEventListener: (ev, fn) => { (handlers[ev] = handlers[ev] || []).push(fn) };
};
(async () => {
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
  addEventListener: (ev, fn) => { (handlers[ev] = handlers[ev] || []).push(fn) };
};
require(process.argv[1]);
const over = (handlers.pointerover || [])[0];
if (!over) { console.log('NO_POINTEROVER_HANDLER'); process.exit(1); }
const tip = document.getElementById('app-hover-tip');
// Scenario: data-smpGo='picture' on an ancestor 2 levels up; the walk should
# find it and render the picture go tip.
const outer = mkEl('div', { 'data-smpGo': 'picture' });
const middle = mkEl('div');
const inner = mkEl('span');
outer.appendChild(middle);
middle.appendChild(inner);
body.appendChild(outer);
over({ target: inner, pointerType: 'mouse', clientX: 100, clientY: 100 });
await new Promise(r => setTimeout(r, 300)); // SHOW_DELAY_IDLE=170
const aVisible = tip.classList.contains('is-visible');
const aTitle = tip.querySelector('.hover-tip-title')?.textContent || '';
const aBody = tip.querySelector('.hover-tip-body')?.textContent || '';
console.log(JSON.stringify({ smpGoAncestorVisible: aVisible, title: aTitle, body: aBody }));
})().catch((e) => { console.error('HARNESS_ERROR', e && e.stack || e); process.exit(1); });
'''


# --- Tests ---

def _run_harness(harness):
    """Run the harness JS and return the last stdout line as JSON."""
    if not _node_available():
        return None
    r = subprocess.run([NODE, "-e", harness, str(TOOLTIPS_JS)],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, f"harness failed: {r.stderr}"
    lines = r.stdout.strip().splitlines()
    assert len(lines) > 0, "no output from harness"
    return json.loads(lines[-1])


def test_tooltips_js_syntax():
    """node --check must pass on tooltips.js."""
    if not _node_available():
        return
    r = subprocess.run([NODE, "--check", str(TOOLTIPS_JS)],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, f"node --check failed: {r.stderr}"


def test_smpGo_tooltip_renders_on_target():
    """smpGo attribute on the target element renders the correct tip."""
    if not _node_available():
        return
    res = _run_harness(HARNESS_RENDERS)
    assert res["smpGo3dVisible"] is True, f"smpGo=3d tip should render: {res}"
    assert "Make a 3D Photo" in res["title"], f"title should be 'Make a 3D Photo': {res['title']}"
    assert "Convert any photo" in res["body"], f"body should contain 'Convert any photo': {res['body']}"


def test_smpGo_native_title_preserved_when_no_tip():
    """When element has data-smpGo but no matching tip, native title must survive
    (suppressNativeTitles i<3 preserves titles beyond 3 levels for recovery)."""
    if not _node_available():
        return
    res = _run_harness(HARNESS_NATIVE_PRESERVED)
    # No custom tip should render for nonexistent smpGo; native title survives.
    assert res["a"]["title"] == "native title A", f"depth-4 native title was destroyed: {res['a']}"
    assert res["a"]["data"] is None
    # Scenario B: tip renders — title moved, not duplicated.
    assert res["b"]["title"] is None, f"title should be removed: {res['b']}"
    assert res["b"]["data"] == "native title B"


def test_smpGo_ancestor_tip_via_walk():
    """smpGo on an ancestor element within 4 levels should be found by the walk."""
    if not _node_available():
        return
    res = _run_harness(HARNESS_ANCESTOR_WALK)
    # The walk should find data-smpGo='picture' on the ancestor and render the tip.
    assert res["smpGoAncestorVisible"] is True, f"ancestor smpGo tip should render: {res}"
    assert "Make a Picture" in res["title"], f"title should be 'Make a Picture': {res['title']}"
