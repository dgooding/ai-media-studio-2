"""Regression tests: every ``URL.createObjectURL`` in web/app.js must have a
matching ``URL.revokeObjectURL`` path, so blob memory does not leak for the
lifetime of the page.

Covers the two leaks fixed after cycle 2 of the solo-bank run:
  * copyImageToClipboard() inlined createObjectURL into img.src with no revoke
    (both the success and the error path leaked).
  * the lightbox "grab frame" handler did the same for the canvas blob.

These are hermetic source-invariant tests (same pattern as
test_upload_error_messages.py): app.js is a monolithic browser IIFE, so the
tests pin the exact code shape instead of needing a DOM.
"""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

APP_JS = Path(__file__).resolve().parents[1] / "web" / "app.js"


class ObjectUrlHygieneTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = APP_JS.read_text(encoding="utf-8")

    def test_app_js_exists(self):
        self.assertTrue(APP_JS.is_file(), f"missing {APP_JS}")

    def test_app_js_parses(self):
        """node --check must pass, so a broken edit can never ship again."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node not available for syntax check")
        proc = subprocess.run(
            [node, "--check", str(APP_JS)],
            capture_output=True, text=True, timeout=60,
        )
        self.assertEqual(proc.returncode, 0, f"node --check failed:\n{proc.stderr}")

    def test_revoke_count_matches_create_count(self):
        """Every createObjectURL needs at least one revoke call site.

        The file has 3 create sites (clipboard, ZIP export, frame grab); each
        must be paired with a revoke. A global count check catches any future
        create site that forgets its revoke.
        """
        creates = self.src.count("URL.createObjectURL(")
        revokes = self.src.count("URL.revokeObjectURL(")
        self.assertGreaterEqual(creates, 3, "expected at least 3 createObjectURL sites")
        self.assertGreaterEqual(revokes, creates,
                                f"revoke sites ({revokes}) < create sites ({creates})")

    def test_no_inline_createobjecturl_in_src_assignment(self):
        """No ``img.src = URL.createObjectURL(...)`` — the value must be held
        in a variable so it can be revoked later."""
        bad = re.findall(r"\.src\s*=\s*URL\.createObjectURL\(", self.src)
        self.assertEqual(bad, [], f"unrevocable inline object URL: {bad}")

    # --- clipboard copy ---------------------------------------------------
    def _clipboard_body(self):
        start = self.src.index("async function copyImageToClipboard(url) {")
        end = self.src.index("await navigator.clipboard.write(", start)
        return self.src[start:end]

    def test_clipboard_copy_revokes_object_url(self):
        body = self._clipboard_body()
        self.assertIn("const objUrl = URL.createObjectURL(blob);", body)
        self.assertIn("img.src = objUrl;", body)
        # success path: revoke after drawImage
        revokes = [m.start() for m in re.finditer(r"URL\.revokeObjectURL\(objUrl\)", body)]
        m_draw = re.search(r"drawImage\(img,\s*0,\s*0\)", body)
        self.assertGreaterEqual(len(revokes), 2,
                                "both onload and onerror paths must revoke")
        self.assertIsNotNone(m_draw, "clipboard drawImage anchor moved")
        self.assertGreater(revokes[0], m_draw.start(),
                           "onload revoke must happen after drawImage")
        # error path: revoke before reject
        m_reject = re.search(r"reject\(new Error\('Image load failed'\)\)", body)
        self.assertIsNotNone(m_reject, "clipboard error anchor moved")
        self.assertLess(revokes[1], m_reject.start(),
                        "onerror path must revoke before rejecting")

    # --- lightbox frame grab ----------------------------------------------
    def _frame_grab_body(self):
        start = self.src.index("$('lb-grab-frame-btn')?.addEventListener('click', () => {")
        end = self.src.index("$('lb-reveal-btn')", start)
        return self.src[start:end]

    def test_frame_grab_revokes_object_url(self):
        body = self._frame_grab_body()
        self.assertIn("const url = URL.createObjectURL(blob);", body)
        m_revoke = re.search(r"setTimeout\(\(\)\s*=>\s*URL\.revokeObjectURL\(url\),\s*5000\)", body)
        self.assertIsNotNone(m_revoke, "frame grab never revokes its object URL")
        m_click = re.search(r"a\.click\(\);", body)
        self.assertIsNotNone(m_click, "frame grab download anchor moved")
        self.assertGreater(m_revoke.start(), m_click.start(),
                           "revoke must be scheduled after the download starts")

    # --- ZIP export (pre-existing correct pattern, guard against regression)
    def test_zip_export_still_defers_revoke(self):
        self.assertIn("setTimeout(() => URL.revokeObjectURL(url), 5000);", self.src)


if __name__ == "__main__":
    unittest.main()