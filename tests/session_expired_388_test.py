# -*- coding: utf-8 -*-
"""#388: in the Mac App, 重新整理 on 連線已過期 sets Zook's sign-in cookie again before reloading (a plain reload would send none).
The page side is covered end to end in tests/e2e (journeys.spec.js)."""
import http.client, json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class AppSignsInAgainTest(unittest.TestCase):
    def test_relogin_sets_the_cookie_then_loads(self):
        swift = (ROOT / 'native/Zook.swift').read_text(encoding='utf-8')
        self.assertIn('if body["relogin"] as? Bool == true { if message.frameInfo.isMainFrame { signIn() }; return }', swift)
        sign_in = re.search(r'private func signIn\(\) \{(.*?)\n    \}', swift, re.S).group(1)
        self.assertLess(sign_in.index('setCookie'), sign_in.index('webView.load'))
        self.assertIn('postMessage({relogin: true})', (ROOT / 'frontend/js/40-actions.js').read_text(encoding='utf-8'))


class OnlyTheSessionSaysSignedOutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        env = dict(os.environ, ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_SHELL_ENV='0', ZOOK_GMAIL_SKIP_CHECK='1', ZOOK_SECRETS_DIR=os.path.join(self.tmp.name, 's'))
        self.proc = subprocess.Popen([sys.executable, str(ROOT / 'backend/server.py'), '--port', '0', '--data-dir', os.path.join(self.tmp.name, 'd'), '--assets', str(ROOT / 'frontend')],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        self.port = json.loads(self.proc.stdout.readline())['port']

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(10); self.proc.stdout.close(); self.tmp.cleanup()

    def ask(self, method, path, headers):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        c.request(method, path, headers=dict({'Host': '127.0.0.1:%d' % self.port}, **headers)); r = c.getresponse()
        out = r.status, json.loads(r.read() or b'{}'); c.close(); return out

    def test_a_missing_or_old_cookie_is_signed_out(self):
        self.assertEqual(self.ask('GET', '/api/state', {'Cookie': 'swarmr_session=old'}), (403, {'error': '禁止存取。', 'signedOut': True}))

    def test_a_refused_worker_call_is_not(self):
        status, body = self.ask('GET', '/api/worker/x', {})
        self.assertEqual(status, 403); self.assertNotIn('signedOut', body)


if __name__ == '__main__':
    unittest.main()
