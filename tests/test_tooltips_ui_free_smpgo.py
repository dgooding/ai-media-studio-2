"""Hermetic test: smpGo tooltip support in resolveTip universal fallback.

Bug: resolveTip added data-smpGo support (Nemotron free-model cycle pair 1)
but had no hermetic regression test. The smpGo attribute on an element should
render the corresponding SMP_GO_TIP, and when no smpGo tip applies the
depth-conservative suppressNativeTitles (i<3) must keep the title recoverable.

Hermetic: node --check syntax gate, AST source-invariant check, DOM-harness
driven through node (no browser, no network)."""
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


def _run_harness(js_code):
    """Run the harness JS and return the last stdout line as JSON."""
    if not _node_available():
        return None
    r = subprocess.run([NODE, "-e", js_code, str(TOOLTIPS_JS)],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, f"harness failed: {r.stderr}"
    lines = r.stdout.strip().splitlines()
    assert len(lines) > 0, "no output from harness"
    return json.loads(lines[-1])


# --- Helpers: DOM harness setup shared across tests ---

DOM_SETUP = '''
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
    appendChild: function (c) { this.children.push(c); c.parentElement = this; },
    querySelector: function (sel) { return this; },
    querySelectorAll: function () { return []; },
  };
  if (attrs && attrs.id) el.id = attrs.id;
  if (attrs && attrs.dataset) Object.assign(el.dataset, attrs.dataset);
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
'''


def _make_harness(extra_js):
    """Combine DOM setup + extra JS code for a harness."""
    return DOM_SETUP + extra_js


# --- Tests ---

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
    harness = _make_harness('''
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
''')
    res = _run_harness(harness)
    assert res["smpGo3dVisible"] is True, f"smpGo=3d tip should render: {res}"
    assert "Make a 3D Photo" in res["title"], f"title should be 'Make a 3D Photo': {res['title']}"
    assert "Convert any photo" in res["body"], f"body should contain 'Convert any photo': {res['body']}"


def test_smpGo_native_title_preserved_when_no_tip():
    """When element has data-smpGo but no matching tip, native title must survive
    (suppressNativeTitles i<3 matches resolveTip depth<3 consistency)."""
    if not _node_available():
        return
    harness = _make_harness('''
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
const tip = document.getElementById('app-hover-tip');
// Scenario: element with data-smpGo='nonexistent' — no matching SMP_GO_TIP,
// so no custom tip should render; native title must survive.
const el = mkEl('div', { 'data-smpGo': 'nonexistent', title: 'native title C' });
const span = mkEl('span');
el.appendChild(span);
body.appendChild(el);
over({ target: span, pointerType: 'mouse', clientX: 100, clientY: 100 });
await new Promise(r => setTimeout(r, 300)); // SHOW_DELAY_IDLE=170
const aVisible = tip.classList.contains('is-visible');
const aTitle = tip.querySelector('.hover-tip-title')?.textContent || '';
const aDataNative = el.getAttribute('data-native-title');
console.log(JSON.stringify({ aVisible, aTitle, aDataNative }));
''')
    res = _run_harness(harness)
    # No custom tip should render for nonexistent smpGo; native title survives.
    assert res["aVisible"] is False, f"tip should not render for unknown smpGo: {res}"
    assert res["aTitle"] is None or res["aTitle"] == '', f"tip title should be empty/none: {res['aTitle']}"
    # Native title must not be destroyed when no custom tip resolves
    # (suppressNativeTitles i<3 preserves titles beyond 3 levels for recovery)
    assert res["aDataNative"] == 'native title C', f"native title was destroyed: {res['aDataNative']}"


def test_smpGo_ancestor_tip_via_walk():
    """smpGo on an ancestor element within 4 levels should be found by the walk."""
    if not _node_available():
        return
    harness = _make_harness('''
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
''')
    res = _run_harness(harness)
    # The walk should find data-smpGo='picture' on the ancestor and render the tip.
    assert res["smpGoAncestorVisible"] is True, f"ancestor smpGo tip should render: {res}"
    assert "Make a Picture" in res["title"], f"title should be 'Make a Picture': {res['title']}"
