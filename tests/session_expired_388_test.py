# -*- coding: utf-8 -*-
"""#388: in the Mac App, 重新整理 on 連線已過期 sets Zook's sign-in cookie again before reloading (a plain reload would send none).
The page side is covered end to end in tests/e2e (journeys.spec.js)."""
import re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AppSignsInAgainTest(unittest.TestCase):
    def test_relogin_sets_the_cookie_then_loads(self):
        swift = (ROOT / 'native/Zook.swift').read_text(encoding='utf-8')
        self.assertIn('if body["relogin"] as? Bool == true { signIn(); return }', swift)
        sign_in = re.search(r'private func signIn\(\) \{(.*?)\n    \}', swift, re.S).group(1)
        self.assertLess(sign_in.index('setCookie'), sign_in.index('webView.load'))
        self.assertIn('postMessage({relogin: true})', (ROOT / 'frontend/js/40-actions.js').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
