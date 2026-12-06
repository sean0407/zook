# -*- coding: utf-8 -*-
"""#405: 「全部恢復整台 Mac」 gives every Bot Zook held in the whole Mac back in one go, as choosing 「整台 Mac」 in each 編輯 Bot does:
only in this Mac's window (never from the phone or the bridge), never 管理員 or local scripts, and a Claude Bot behind the gate."""
import http.client, importlib.util, json, os, re, sys, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
spec = importlib.util.spec_from_file_location('zook_server_for_release_held', ROOT / 'backend/server.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
JS = {p.name: p.read_text(encoding='utf-8') for p in (ROOT / 'frontend/js').glob('*.js')}


def held(id, provider):
    return dict(id=id, name=id, provider=provider, localLimit=True, access='workspace', permissionMode='manual', isAdmin=False, scripts=False, messages=[], chats=[])


class ReleaseHeld(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = m.Store(Path(self.temp.name) / 'data')
        self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'local-token'); self.app.bridge_token = 'bridge-token'
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        self.addCleanup(self.app.server_close); self.addCleanup(self.app.shutdown)
        self.logged = []
        for p in (mock.patch.object(m, 'find_cli', return_value='/bin/true'), mock.patch.object(m, 'log_activity', lambda *a, **k: self.logged.append(a)),
                  mock.patch.object(m, 'refresh_auto_status', lambda store, wait=False: None)):
            p.start(); self.addCleanup(p.stop)
        with self.store.lock:
            self.store.data['bots'] += [held('c', 'claude'), held('x', 'codex'), held('a', 'auto'), held('u', 'cursor'), dict(held('n', 'codex'), localLimit=None, access='folder', accessFolder='/tmp')]
            self.store.data.setdefault('remoteDevices', []).append(dict(id='dev1', name='iPhone'))

    def post(self, token='local-token', device=None, ids=('c', 'x', 'a', 'u')):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=10)
        headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}
        if device is not None: headers['X-Zook-Device'] = device
        conn.request('POST', '/api/bots/release-held', json.dumps({'ids': list(ids)}).encode(), headers)
        resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def held_ids(self):
        return {b['id'] for b in self.store.data['bots'] if b.get('localLimit')}

    def test_never_from_the_phone_or_the_bridge(self):
        for token, device in (('bridge-token', 'dev1'), ('bridge-token', None)):  # the Mac's own token is this Mac's window, a header or not (as 編輯 Bot)
            status, _ = self.post(token, device)
            self.assertIn(status, (401, 403), (token, device))
            self.assertEqual(self.held_ids(), {'c', 'x', 'a', 'u'})
        self.assertEqual(self.logged, [])

    def test_every_held_bot_gets_the_whole_mac_back_here(self):
        status, body = self.post()
        self.assertEqual(status, 200); self.assertEqual(sorted(body['names']), ['a', 'c', 'u', 'x'])
        self.assertEqual(self.held_ids(), set())
        c, x, u = self.store.find('bots', 'c'), self.store.find('bots', 'x'), self.store.find('bots', 'u')
        for bot, kind in ((c, 'claude'), (u, 'cursor')):
            self.assertTrue(bot['gateFull']); self.assertEqual(m.permission_mode(self.store, bot, kind), 'auto')  # behind the gate
        n = self.store.find('bots', 'n')
        self.assertEqual((n.get('access'), n.get('accessFolder'), n.get('gateFull')), ('folder', '/tmp', None))  # a Bot not held is left alone
        self.assertEqual(m.bot_scope(x, 'codex'), ('full', ''))
        self.assertTrue(all(not b.get('isAdmin') and not b.get('scripts') for b in (c, x)))  # never 管理員 or local scripts
        self.assertEqual(len(self.logged), 1)
        with self.store.lock: self.store.data['bots'].append(held('late', 'claude'))  # held in after the dialog listed the others
        status, body = self.post()
        self.assertEqual((status, body['names']), (200, [])); self.assertTrue(self.store.find('bots', 'late')['localLimit'])
        self.assertEqual(self.post(ids=[1])[0], 400)  # not a list of ids
        status, body = self.post()  # nothing left: nothing changed, nothing recorded
        self.assertEqual((status, body['names'], len(self.logged)), (200, [], 1))

    def test_the_chat_shows_one_button_for_all(self):
        banner = re.search(r'const heldBanner = .*', JS['32c-botstate.js']).group(0)
        self.assertIn('b.localLimit', banner); self.assertIn('release-held', banner)
        self.assertIn('${heldBanner(b)}', JS['10-chat.js'])
        act = re.search(r"case 'release-held': \{.*?break;\n        \}", JS['40-actions.js'], re.S).group(0)
        self.assertIn('ask(', act); self.assertIn("post('bots/release-held', {ids: held.map(b => b.id)})", act)
        self.assertIn('仍會先問你', act); self.assertIn('Claude 和 Cursor Bot', act)  # says which still ask first


if __name__ == '__main__':
    unittest.main()
