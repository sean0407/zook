# -*- coding: utf-8 -*-
"""A key typed into a connector's command, address or environment variables is kept in the Keychain: the data, the page, the phone,
an export and a backup have a mark in its place, and the program that is started still gets the key."""
import base64, gzip, hashlib, http.client, importlib.util, json, os, shlex, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
spec = importlib.util.spec_from_file_location('zook_connector_keys_test', SERVER)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
MCP = r'''
import json, os, sys
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'got.json'), 'w').write(json.dumps([sys.argv[1:], os.environ.get('API_KEY'), os.environ.get('DATABASE_URL')]))
for line in sys.stdin:
    q = json.loads(line)
    if 'id' not in q: continue
    r = {'protocolVersion': '2025-06-18', 'capabilities': {}, 'serverInfo': {'name': 'fake', 'version': '1'}} if q['method'] == 'initialize' else {'tools': [{'name': 'hello', 'description': 'x', 'inputSchema': {'type': 'object'}}]} if q['method'] == 'tools/list' else {}
    print(json.dumps({'jsonrpc': '2.0', 'id': q['id'], 'result': r})); sys.stdout.flush()
'''
ENV, ARG, URL, DB = 'FAKEenv 值 "1', 'FAKEarg-12345678', 'FAKEurl-12345678', 'FAKEdb-pass'
ALL = ('FAKEenv', 'FAKEarg', 'FAKEurl', 'FAKEdb')


class ConnectorKeysTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); self.keys = self.root / 'keys'; self.keys.mkdir(); (self.root / 'home').mkdir()
        self.env = patch.dict(os.environ, {'ZOOK_SECRETS_DIR': str(self.keys), 'HOME': str(self.root / 'home'), 'ZOOK_SKIP_UPDATE_CHECK': '1', 'ZOOK_NO_INTRO': '1', 'ZOOK_SHELL_ENV': '0'}); self.env.start()
        (self.root / 'mcp.py').write_text(MCP); m._secret_cache.clear()
        self.store = m.Store(self.root / 'data'); self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'token'); self.app.bridge_token = 'bridge'
        self.device = hashlib.sha256(b'k' * 32).hexdigest()[:32]
        self.store.data['remoteDevices'] = [dict(id=self.device, name='iPhone', publicKey=base64.b64encode(b'k' * 32).decode(), createdAt=m.NOW(), lastSeenAt=m.NOW())]
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        self.command = '%s %s --api-key %s --port 3000' % (shlex.quote(sys.executable), shlex.quote(str(self.root / 'mcp.py')), ARG)

    def tearDown(self): self.app.shutdown(); self.app.server_close(); self.env.stop(); self.temp.cleanup()

    def req(self, method, path, body=None, phone=False):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=60)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, dict({'Authorization': 'Bearer bridge', 'X-Zook-Device': self.device} if phone else {'Authorization': 'Bearer token'}))
        resp = conn.getresponse(); raw = resp.read(); conn.close(); return resp.status, json.loads(raw)

    def seen(self, data_file=True):
        """Every place a connector's settings go to, as text."""
        out = {'state': self.req('GET', '/api/state?full=1'), 'phone state': self.req('GET', '/api/state?full=1', phone=True), 'integrations': self.req('GET', '/api/integrations'),
               'phone integrations': self.req('GET', '/api/integrations', phone=True), 'export': self.req('POST', '/api/export', {}), 'backup': (200, m.backup_pack(self.store.data).decode('utf-8'))}
        for place, (code, _) in out.items(): self.assertEqual(code, 200, place)
        if data_file: out['data'] = ''.join(p.read_text(encoding='utf-8', errors='replace') for p in (self.root / 'data').rglob('*.json'))
        return {place: json.dumps(x, ensure_ascii=False) for place, x in out.items()}

    def nowhere(self, data_file=True):
        for place, text in self.seen(data_file).items():
            for key in ALL: self.assertNotIn(key, text, place)

    def add(self):
        code, one = self.req('POST', '/api/connectors', dict(name='Program', transport='stdio', command=self.command, env={'API_KEY': ENV, 'MODE': 'fast', 'DATABASE_URL': 'postgres://sean:%s@localhost/x' % DB}))
        self.assertEqual((code, one['on']), (201, True), one)
        with patch.object(m, 'connector_first_test', lambda *a, **k: (False, {})): code, two = self.req('POST', '/api/connectors', dict(name='Address', transport='http', url='https://svc.example/mcp?mode=a&api_key=' + URL))
        self.assertEqual(code, 201); return one['id'][5:], two['id'][5:]

    def got(self): return json.loads((self.root / 'got.json').read_text())
    def config(self, ident): return m.inventory_for(self.store)['_private']['mcp']['zook:' + ident]
    def shown(self, ident): return next(x for x in m.inventory_for(self.store)['mcp'] if x['id'] == 'zook:' + ident)

    def test_a_key_is_seen_nowhere_and_still_used(self):
        one, two = self.add(); self.nowhere()
        self.assertEqual(self.got(), [['--api-key', ARG, '--port', '3000'], ENV, 'postgres://sean:%s@localhost/x' % DB])
        self.assertEqual(self.config(two)['url'], 'https://svc.example/mcp?mode=a&api_key=' + URL)
        self.assertEqual((self.shown(one)['config']['env']['MODE'], self.shown(one)['needsKey']), ('fast', False))
        self.assertIn('--port 3000', self.shown(one)['config']['command'])

    def test_editing_keeps_replaces_and_removes_them(self):
        one, two = self.add(); form = self.shown(one)['config']
        self.assertEqual(self.req('PATCH', '/api/connectors/' + one, dict(name='Renamed', transport='stdio', command=form['command'], env=form['env']))[0], 200)  # as the form sends it
        self.assertEqual(self.req('PATCH', '/api/connectors/' + one, dict(name='Again'))[0], 200)
        self.assertEqual((self.config(one)['args'][1:3], self.config(one)['env']['API_KEY']), (['--api-key', ARG], ENV))
        self.assertEqual(self.req('PATCH', '/api/connectors/' + one, dict(env=dict(form['env'], API_KEY='FAKEenv-new-1')))[0], 200)
        self.assertEqual((self.config(one)['args'][2], self.config(one)['env']['API_KEY'], self.config(one)['env']['DATABASE_URL']), (ARG, 'FAKEenv-new-1', 'postgres://sean:%s@localhost/x' % DB)); self.nowhere()
        code, out = self.req('PATCH', '/api/connectors/' + one, dict(env={'API_KEY': '【已存金鑰99】'})); self.assertEqual(code, 400); self.assertIn('99', out['error'])
        self.assertEqual(self.config(one)['env']['API_KEY'], 'FAKEenv-new-1')  # nothing changed
        with patch.object(self.store, 'save', side_effect=OSError('full')): self.assertEqual(self.req('PATCH', '/api/connectors/' + one, dict(env={'API_KEY': 'FAKEenv-other'}))[0], 500)
        self.assertEqual(self.config(one)['env']['API_KEY'], 'FAKEenv-new-1')
        for ident in (one, two): self.assertEqual(self.req('DELETE', '/api/connectors/' + ident)[0], 200)
        self.assertEqual(list(self.keys.iterdir()), [])  # and none is left behind, from any of the saves

    def test_one_saved_by_an_older_version(self):
        old = dict(id='old', name='Old', transport='stdio', command=self.command, url='', env={'API_KEY': ENV}, secretName='', secretId='', headers={}, moreSecrets={}, origin='')
        web = dict(old, id='web', name='Web', transport='http', command='', env={}, url='https://svc.example/mcp?api_key=' + URL)
        web['oauth'] = dict(secretId='a' * 32, url=web['url'], resource=web['url'], clientId='c', name='帳號 1')
        self.store.data['connectors'] = [old, web]; self.store.save()
        self.nowhere(data_file=False); self.assertEqual(list(self.keys.iterdir()), [])  # looking at it moves nothing
        self.assertEqual((self.store.data['connectors'][0]['command'], self.config('old')['args'][2], self.config('old')['env']['API_KEY']), (self.command, ARG, ENV))
        for ident in ('old', 'web'): self.assertEqual(self.req('PATCH', '/api/connectors/' + ident, dict(name=ident + ' 2'))[0], 200)  # saved by the user: now in the Keychain
        self.nowhere(); self.assertEqual((self.config('old')['args'][2], self.config('old')['env']['API_KEY'], self.config('web')['url']), (ARG, ENV, 'https://svc.example/mcp?api_key=' + URL))
        kept = next(c for c in self.store.data['connectors'] if c['id'] == 'web'); self.assertEqual(kept['oauth']['url'], kept['url'])  # and still signed in
        with patch.object(m, 'oauth_token', lambda info, resource, lost: resource): self.assertEqual(m.oauth_access(self.store, kept), 'https://svc.example/mcp?api_key=' + URL)

    def test_one_copied_from_another_tool(self):
        (self.root / 'home/.claude.json').write_text(json.dumps({'mcpServers': {'Svc': {'command': sys.executable, 'args': [str(self.root / 'mcp.py'), '--token', ARG], 'env': {'API_KEY': 'FAKEenv-12345'}}}}))
        m.forget_discovered(); ident = next(x['id'] for x in m.inventory_for(self.store)['mcp'] if x['name'] == 'Svc')
        code, made = self.req('POST', '/api/connector-copy', {'id': ident}); self.assertEqual(code, 201)
        self.assertEqual((self.config(made['id'][5:])['args'][1:], self.config(made['id'][5:])['env']['API_KEY']), (['--token', ARG], 'FAKEenv-12345'))
        self.assertNotIn('FAKE', json.dumps(self.store.data['connectors']))

    def test_one_from_a_backup_waits_for_its_key(self):
        one, _ = self.add(); new = json.loads(m.backup_pack(self.store.data)); m.restore_keep_access(dict(self.store.data, connectors=[]), new)
        back = next(c for c in new['connectors'] if c['id'] == one); self.assertNotIn('private', back)
        self.store.data['connectors'] = [back]; self.assertTrue(self.shown(one)['needsKey'])

    def test_a_custom_cli(self):
        body = dict(name='Mine', command='mycli', args='-p {prompt}', login='mycli login')
        for change in (dict(args='-p {prompt} --api-key ' + ARG), dict(login='mycli login --token=' + ARG), dict(install='API_TOKEN=%s sh x' % ARG)):
            code, out = self.req('POST', '/api/accounts/custom', dict(body, **change)); self.assertEqual(code, 400); self.assertIn('金鑰', out['error'])
        self.assertEqual(self.req('POST', '/api/accounts/custom', dict(body, args='-p {prompt} --auth oauth --max-tokens 40960000 --token-file /a/b12345678'))[0], 201)
        self.store.data['customProviders'] = [dict(id='custom-old', name='Old', command='mycli', args='--api-key %s {prompt}' % ARG, model_args='', models=[], install='', login='', status='')]; self.store.save()
        self.nowhere(data_file=False); self.assertEqual(self.req('GET', '/api/state')[1]['customProviders'], [dict(id='custom-old', name='Old')])
        self.assertEqual(self.req('POST', '/api/accounts/custom', dict(id='custom-old', name='New name', command='mycli', args='--api-key %s {prompt}' % ARG))[0], 201)  # what was there is not lost
        self.assertIn(ARG, self.store.data['customProviders'][0]['args'])


class FindingKeysTest(unittest.TestCase):
    def check(self, command, *keys):
        found = {}
        def put(value): return '【已存金鑰%s】' % found.setdefault(value, str(len(found) + 1))
        out = m.command_keys_out(command, put); values = {n: v for v, n in found.items()}
        self.assertEqual(sorted(found), sorted(keys), command)
        self.assertEqual([m.keys_in(w, values) for w in m.shlex.split(out)], m.shlex.split(command))  # the same words once the keys are put back
        if not keys: self.assertEqual(out, command)

    def test_commands(self):
        for command, keys in (('npx -y pkg --api-key abc', ['abc']), ("npx pkg --token='a b\"c'", ['a b"c']), ('npx pkg --password "it\'s"', ["it's"]), ('env API_TOKEN=abc123 node x', ['abc123']),
                              ('abc-server --secret abc', ['abc']), ('npx mcp-remote https://x.example/a?token=q1&b=2 --header "Authorization: ApiKey one two"', ['q1', 'ApiKey one two']),
                              ('npx mcp-remote https://x.example --header Authorization:Bearer\\ zz9', ['zz9']), ('npx pg postgres://u:pw@h/db', ['pw']), ('npx pkg sk-abcdefghijkl1234', ['sk-abcdefghijkl1234']),
                              ("bash -c 'API_KEY=abcd node x'", ['abcd']), ('npx pkg --api-key same1 --token same1', ['same1'])): self.check(command, *keys)

    def test_what_is_not_a_key(self):
        for command in ('npx -y @scope/server /Users/a/keyboard', 'npx pkg --max-tokens 4096 --port 3000', 'npx pkg --no-auth https://x.example:8080/a?mode=b', 'npx pkg --token-file /a/b',
                        'npx pkg --api-key $API_KEY', 'uvx --from git+https://github.com/a/b tool', 'node "/a b/c.js" --author me'): self.check(command)


if __name__ == '__main__': unittest.main()
