# -*- coding: utf-8 -*-
"""Requests that arrive together: one install, one sign-in, one account and one connector of a name; and what is left when a key
or the data cannot be written."""
import http.client, importlib.util, json, os, socket, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
spec = importlib.util.spec_from_file_location('zook_server_once_test', SERVER)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
KEY = 'fake-key-1234567890'


class OnceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); self.keys = self.root / 'keys'; self.keys.mkdir(); (self.root / 'home').mkdir()
        self.env = patch.dict(os.environ, {'ZOOK_SECRETS_DIR': str(self.keys), 'HOME': str(self.root / 'home'), 'ZOOK_SKIP_UPDATE_CHECK': '1', 'ZOOK_NO_INTRO': '1', 'ZOOK_GMAIL_SKIP_CHECK': '1'}); self.env.start()
        self.store = m.Store(self.root / 'data'); self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'token')
        threading.Thread(target=self.app.serve_forever, daemon=True).start()

    def tearDown(self):
        for flow in list(self.app.logins.values()) + list(self.app.installs.values()): flow.cancel()
        self.app.shutdown(); self.app.server_close(); self.env.stop(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=60)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer token'})
        resp = conn.getresponse(); raw = resp.read(); conn.close(); return resp.status, json.loads(raw)

    def together(self, n, path, body):
        out, gate = [], threading.Barrier(n)
        def one(): gate.wait(); out.append(self.req('POST', path, body))
        threads = [threading.Thread(target=one) for _ in range(n)]
        for t in threads: t.start()
        for t in threads: t.join(60)
        return sorted(code for code, _ in out)

    def slowly(self, name):
        """The step between looking and saving takes a moment, so requests sent together are all in it at once."""
        real = getattr(m, name)
        def slow(*args, **kwargs): time.sleep(0.3); return real(*args, **kwargs)
        return patch.object(m, name, slow)

    def test_one_install_and_one_sign_in_at_a_time(self):
        self.store.data['customProviders'] = [dict(id='custom-x', name='X', command='true', args='', model_args='', models=[], install='sleep 30', login='/bin/sleep 30', status='')]
        started, real = [], m.LoginFlow
        def flow(*args, **kwargs): started.append(real(*args, **kwargs)); return started[-1]
        for step, action in (('install_args', 'install'), ('login_args', 'login')):
            del started[:]
            with patch.object(m, step, lambda *a: (time.sleep(0.3), ['/bin/sleep', '30'])[1]), patch.object(m, 'LoginFlow', flow):
                codes = self.together(5, '/api/accounts/custom-x/' + action, {})
            try:
                self.assertEqual((codes, len(started)), ([202, 409, 409, 409, 409], 1), action)
                self.req('POST', '/api/accounts/custom-x/%s/cancel' % action, {})
                started[0].proc.wait(10)  # 取消 stops the one there is
            finally:
                for f in started: f.cancel()

    def test_accounts_of_one_name_added_together(self):
        with self.slowly('secret_set'): codes = self.together(4, '/api/accounts/claude/profiles', {'name': 'Work', 'type': 'key', 'key': KEY})
        self.assertEqual(codes, [201, 400, 400, 400])
        self.assertEqual((len(self.store.data['accounts']), len(list(self.keys.iterdir()))), (1, 1))

    def test_connectors_of_one_name_added_together(self):
        with self.slowly('secret_set'): codes = self.together(4, '/api/connectors', {'name': 'Svc', 'transport': 'stdio', 'command': '/usr/bin/true', 'secretName': 'SVC_KEY', 'secret': KEY})
        self.assertEqual(codes, [201, 400, 400, 400])
        self.assertEqual((len(self.store.data['connectors']), len(list(self.keys.iterdir()))), (1, 1))

    def test_a_connector_copied_several_times_at_once(self):
        (self.root / 'home/.claude.json').write_text(json.dumps({'mcpServers': {'Svc': {'command': '/usr/bin/true', 'args': [], 'env': {'SVC_TOKEN': KEY, 'OTHER_SECRET': KEY}}}}))
        m.forget_discovered(); ident = next(x['id'] for x in m.inventory_for(self.store)['mcp'] if x['name'] == 'Svc')
        with self.slowly('secret_set'): codes = self.together(4, '/api/connector-copy', {'id': ident})
        self.assertEqual(codes[0], 201); self.assertNotIn(201, codes[1:])
        self.assertEqual((len(self.store.data['connectors']), len(list(self.keys.iterdir()))), (1, 2))

    def test_a_key_that_cannot_be_written_says_so(self):
        os.chmod(str(self.keys), 0o500)
        try:
            for path, body in (('accounts/claude/profiles', {'name': 'Work', 'type': 'key', 'key': KEY}), ('gmail', {'address': 'a@example.invalid', 'password': 'a' * 16}),
                               ('connectors', {'name': 'Svc', 'transport': 'stdio', 'command': '/usr/bin/true', 'secretName': 'SVC_KEY', 'secret': KEY})):
                code, out = self.req('POST', '/api/' + path, body)
                self.assertEqual((code, '鑰匙圈' in out['error']), (409, True), (path, out))
        finally: os.chmod(str(self.keys), 0o700)
        self.assertEqual((self.store.data['accounts'], self.store.data['connectors'], self.store.data['settings'].get('gmail')), ([], [], None))

    def test_data_that_cannot_be_written_leaves_no_key(self):
        for path, body in (('accounts/claude/profiles', {'name': 'Work', 'type': 'key', 'key': KEY}), ('gmail', {'address': 'a@example.invalid', 'password': 'a' * 16}),
                           ('connectors', {'name': 'Svc', 'transport': 'stdio', 'command': '/usr/bin/true', 'secretName': 'SVC_KEY', 'secret': KEY})):
            with patch.object(self.store, 'save', side_effect=OSError('full')): code, out = self.req('POST', '/api/' + path, body)
            self.assertGreaterEqual(code, 400); self.assertIn('無法儲存', out['error'], path); self.assertEqual(list(self.keys.iterdir()), [], path)
        self.assertEqual((self.store.data['accounts'], self.store.data['connectors'], self.store.data['settings'].get('gmail')), ([], [], None))

    def test_a_new_gmail_password_that_cannot_be_kept_leaves_the_old_one(self):
        self.assertEqual(self.req('POST', '/api/gmail', {'address': 'a@example.invalid', 'password': 'a' * 16})[0], 200)
        real = m._secret_write
        def fails(ident, value): real(ident, value); m.secret_delete(ident); raise RuntimeError('無法把 API 金鑰存進鑰匙圈。')
        with patch.object(m, '_secret_write', fails): self.assertEqual(self.req('POST', '/api/gmail', {'address': 'a@example.invalid', 'password': 'b' * 16})[0], 409)
        self.assertEqual(m.secret_get(self.store.data['settings']['gmail']['secretId']), 'a' * 16)
        self.assertEqual(self.req('POST', '/api/gmail', {'address': 'a@example.invalid', 'password': 'b' * 16})[0], 200)
        self.assertEqual([p.read_text() for p in self.keys.iterdir()], ['b' * 16])  # the one it replaced is gone

    def test_a_burst_of_requests_waits_in_line(self):
        self.assertGreaterEqual(self.app.request_queue_size, 64)


class SignInKeptTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.keys = Path(self.temp.name)
        self.env = patch.dict(os.environ, {'ZOOK_SECRETS_DIR': self.temp.name}); self.env.start(); m._secret_cache.clear()

    def tearDown(self): self.env.stop(); self.temp.cleanup()

    def test_a_renewal_that_cannot_be_written_keeps_the_old_sign_in(self):
        ident = m.ID(); long, real = {'access': 'x' * 1500}, m.secret_set
        for n in range(4):  # each group is written over in turn
            m.blob_set(ident, dict(long, n=n)); self.assertEqual(m.blob_get(ident)['n'], n)
            for stop in range(1, 6):
                left = [stop]
                def fails(key, value):
                    left[0] -= 1
                    if not left[0]: m.secret_delete(key); raise RuntimeError('no')
                    real(key, value)
                with patch.object(m, 'secret_set', fails):
                    try: m.blob_set(ident, dict(long, n=99))
                    except RuntimeError: self.assertEqual(m.blob_get(ident)['n'], n, stop)
                    else: self.assertEqual(m.blob_get(ident)['n'], 99); m.blob_set(ident, dict(long, n=n))
        m.blob_delete(ident); self.assertEqual((m.blob_get(ident), list(self.keys.iterdir())), (None, []))

    def test_a_sign_in_saved_by_an_older_version_is_read_renewed_and_removed(self):
        import base64
        ident = m.ID(); text = base64.urlsafe_b64encode(json.dumps({'access': 'y' * 900}).encode()).decode()
        for i in range(0, len(text), 480): m.secret_set(m.hashlib.sha256(('%s/%d' % (ident, i // 480)).encode()).hexdigest()[:32], 'part:' + text[i:i + 480])
        self.assertEqual(m.blob_get(ident), {'access': 'y' * 900})
        m.blob_set(ident, {'access': 'new'}); self.assertEqual(m.blob_get(ident), {'access': 'new'})
        m.blob_delete(ident); self.assertEqual(list(self.keys.iterdir()), [])


if __name__ == '__main__': unittest.main()
