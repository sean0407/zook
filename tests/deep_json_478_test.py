# -*- coding: utf-8 -*-
"""#478 a request body nested too deep for json.loads gets 400 「無效或過大的 JSON。」, not a dropped connection."""
import http.client, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class DeepJson(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); root = Path(self.temp.name)
        (root / 'assets').mkdir(); (root / 'assets/index.html').write_text('x')
        env = dict(os.environ, PATH='/usr/bin:/bin', ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0', ZOOK_SECRETS_DIR=str(root / 'secrets'))
        self.proc = subprocess.Popen([sys.executable, str(ROOT / 'backend/server.py'), '--port', '0', '--data-dir', str(root / 'data'), '--assets', str(root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close(); self.proc.stderr.close(); self.temp.cleanup()

    def req(self, method, path, raw=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        conn.request(method, path, raw, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); data = resp.read(); conn.close()
        return resp.status, json.loads(data)

    def test_too_deep_body_is_400_and_the_server_goes_on(self):
        deep = ('{"name":' + '[' * 100000 + ']' * 100000 + '}').encode()  # far past any recursion limit, still under MAX_BODY
        self.assertEqual(self.req('POST', '/api/bots', deep), (400, {'error': '無效或過大的 JSON。'}))
        self.assertEqual(self.req('GET', '/api/state')[0], 200)
        status, bot = self.req('POST', '/api/bots', json.dumps({'name': 'ok'}).encode())
        self.assertEqual((status, bot['name']), (201, 'ok'))


if __name__ == '__main__':
    unittest.main()
