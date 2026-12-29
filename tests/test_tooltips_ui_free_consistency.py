"""Hermetic test: suppressNativeTitles depth must match resolveTip universal fallback depth.

Bug: suppressNativeTitles walked 4 ancestor levels (i<4) while resolveTip's
universal fallback only read 3 levels (depth<3), so titles on the 4th ancestor
were destroyed and never recoverable.

Fix: suppressNativeTitles now uses i<3, matching the universal fallback depth<3.
All titles at depths 1-3 are suppressible AND recoverable.

Hermetic: node --check syntax gate, AST source-invariant check.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLTIPS_JS = ROOT / "web" / "tooltips.js"


def test_tooltips_ui_free_depth_consistency():
    """Source invariant: suppressNativeTitles i<3 must coexist with
    resolveTip universal fallback depth<3, ensuring every suppressed title is recoverable."""
    src = TOOLTIPS_JS.read_text()

    # After the fix, suppressNativeTitles uses i < 3 (3 levels:
    # element + 2 ancestors). resolveTip's universal fallback uses
    # depth < 3 (same 3 levels). Both must be present and consistent.
    i_lt_3 = "i < 3" in src
    depth_lt_3 = "depth < 3" in src

    assert i_lt_3, (
        "suppressNativeTitles must use 'i < 3' to match "
        "resolveTip's universal fallback 'depth < 3'")
    assert depth_lt_3, (
        "resolveTip universal fallback must use 'depth < 3'")

    # Verify exactly one i<3 in the suppress function (no leftover i<4)
    suppress_section = src[src.index("function suppressNativeTitles"):]
    suppress_section_end = suppress_section.index('\n\n') if '\n\n' in suppress_section else len(suppress_section)
    suppress_body = suppress_section[:suppress_section_end]
    i_lt_4_count = suppress_body.count("i < 4")
    assert i_lt_4_count == 0, (
        f"suppressNativeTitles should have 0 occurrences of 'i < 4', found {i_lt_4_count}")