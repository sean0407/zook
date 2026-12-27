# -*- coding: utf-8 -*-
"""A key typed into a connector's command, address or environment variables is kept in the Keychain: the data, the page, the phone,
an export and a backup have a mark in its place, and the program that is started still gets the key."""
import base64, gzip, hashlib, http.client, importlib.util, json, os, shlex, subprocess, sys, tempfile, threading, time, unittest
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


ORDINARY = [  # how connectors are commonly started: nothing here is a key
    'npx -y @modelcontextprotocol/server-filesystem /Users/a/Documents /Users/a/secrets',
    'npx -y @modelcontextprotocol/server-memory',
    'npx -y @playwright/mcp@latest --headless --browser chrome',
    'npx -y mcp-remote https://mcp.example.com/sse --header "Authorization: Bearer ${AUTH_TOKEN}"',
    'npx -y mcp-remote https://mcp.example.com/mcp 3334 --transport http-only --header Authorization:${AUTH_HEADER}',
    'npx -y @example/server --api-key $API_KEY --region us-east-1',
    'npx -y @example/server --token="${TOKEN}" --log-level debug',
    'npx -y @example/server --auth oauth2 --port 3000',
    'npx -y @example/server --auth-type api-key --max-tokens 4096 --tokenizer gpt2',
    'uvx mcp-server-git --repository /Users/a/code/token-service',
    'uvx mcp-server-fetch --user-agent "Mozilla/5.0 (Macintosh)" --ignore-robots-txt',
    'uvx --from git+https://github.com/a/b@v1.2 tool --auth azure-ad',
    "sh -c 'server --auth client_credentials'",
    'docker run -i --rm -e AUTH=authorization_code mcp/server:latest',
    'npx -y @example/server --auth urn:ietf:params:oauth:grant-type:device_code',
    'npx -y @example/server --auth client-certificate --oauth-auth managed_identity',
    'uvx --python 3.12 mcp-server-sqlite --db-path ~/data/test.db',
    'uvx awslabs.core-mcp-server@latest --credential-provider env',
    'docker run -i --rm -e GITHUB_PERSONAL_ACCESS_TOKEN ghcr.io/github/github-mcp-server',
    'docker run -i --rm -e API_KEY=$API_KEY -e LOG_LEVEL=info mcp/server:latest',
    'docker run -i --rm -e "API_KEY=${API_KEY}" -e AUTH=oauth ghcr.io/a/secret-server:latest',
    'docker run -i --rm --env-file /Users/a/.env -v /Users/a/secrets:/secrets:ro mcp/server',
    'docker run -i --rm -e GOOGLE_APPLICATION_CREDENTIALS=/app/creds.json -p 8080:8080 mcp/gcp',
    'docker run --rm -i --network host mcp/postgres postgresql://user:$PGPASSWORD@localhost:5432/db',
    'node /Users/a/mcp/build/index.js --stdio',
    'node --max-old-space-size=4096 server.js --auth none --key ./certs/server.key',
    'node "/Users/a/my server/index.js" --config ~/.config/mcp.json',
    'env NODE_ENV=production TOKEN=$TOKEN node dist/index.js',
    'python3 -m mcp_server --auth basic --password-stdin',
    'python3 /Users/a/server.py --token-file ~/.token --verbose',
    "python3 -c 'from server import main; main()'",
    'sh -c \'cd /Users/a/mcp && API_KEY="$API_KEY" node index.js 2>&1 | tee log.txt\'',
    'bash -lc \'(server --auth sso --password ${PW}) || server --token "$(cat ~/.token)" & wait\'',
    'bash -c \'export TOKEN=$(cat /run/secrets/token); exec server --header "X-Api-Key: $TOKEN"\'',
    'bash -c "docker run -i -e \\"TOKEN=$TOKEN\\" mcp/server; echo done"',
    'bash -c "server --api-key $KEY\nserver --secret \'${SECRET}\'"']


class ConnectorKeysTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); self.keys = self.root / 'keys'; self.keys.mkdir(); (self.root / 'home').mkdir()
        self.env = patch.dict(os.environ, {'ZOOK_SECRETS_DIR': str(self.keys), 'HOME': str(self.root / 'home'), 'ZOOK_SKIP_UPDATE_CHECK': '1', 'ZOOK_NO_INTRO': '1', 'ZOOK_SHELL_ENV': '0', 'PATH': '/usr/bin:/bin', 'ZOOK_CLI_DIRS': ''}); self.env.start()
        self.dirs = patch.object(m.P, 'SEARCH_DIRS', ()); self.dirs.start()  # no AI CLI of this Mac is found
        (self.root / 'mcp.py').write_text(MCP); m._secret_cache.clear()
        self.store = m.Store(self.root / 'data'); self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'token'); self.app.bridge_token = 'bridge'
        self.device = hashlib.sha256(b'k' * 32).hexdigest()[:32]
        self.store.data['remoteDevices'] = [dict(id=self.device, name='iPhone', publicKey=base64.b64encode(b'k' * 32).decode(), createdAt=m.NOW(), lastSeenAt=m.NOW())]
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        self.command = '%s %s --api-key %s --port 3000' % (shlex.quote(sys.executable), shlex.quote(str(self.root / 'mcp.py')), ARG)

    def tearDown(self): self.app.shutdown(); self.app.server_close(); self.dirs.stop(); self.env.stop(); self.temp.cleanup()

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

    def older(self):
        """Connectors as an earlier version saved them, with their keys written out."""
        old = dict(id='old', name='Old', transport='stdio', command=self.command, url='', env={'API_KEY': ENV}, secretName='', secretId='', headers={}, moreSecrets={}, origin='')
        web = dict(old, id='web', name='Web', transport='http', command='', env={}, url='https://svc.example/mcp?api_key=' + URL)
        web['oauth'] = dict(secretId='a' * 32, url=web['url'], resource=web['url'], clientId='c', name='帳號 1')
        return [old, web]

    def kept(self): return {p.name: p.read_bytes() for p in self.keys.iterdir()}

    def works(self):
        self.assertEqual((self.config('old')['args'][2], self.config('old')['env']['API_KEY'], self.config('web')['url']), (ARG, ENV, 'https://svc.example/mcp?api_key=' + URL))

    def moved(self):
        """Wait for the keys to be moved after a restore (keys_move_test.py has the rest)."""
        end = time.time() + 20
        while 'FAKE' in json.dumps(self.store.data['connectors']): self.assertLess(time.time(), end); time.sleep(0.02)

    def test_a_new_version_moves_only_what_is_written_out(self):
        self.add(); odd = dict(self.older()[0], id='odd', name='Odd', command=['x'], env=['API_KEY=x'])
        saved, keys = json.loads(json.dumps(self.store.data['connectors'])), self.kept(); self.store.data['connectors'] += self.older() + [odd]; self.store.save()
        main = self.root / 'data/swarmr.json'; (self.root / 'data/keys-writing.json').unlink()  # an earlier version wrote none
        for _ in range(2):
            proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', self.temp.name], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=dict(os.environ))
            try:
                began = json.loads(proc.stdout.readline())
                for path in ('/api/state?full=1', '/api/state'):
                    conn = http.client.HTTPConnection('127.0.0.1', began['port'], timeout=60); conn.request('GET', path, headers={'Authorization': 'Bearer ' + began['token']})
                    answer = conn.getresponse(); text = answer.read().decode(); conn.close(); self.assertEqual(answer.status, 200)
                    for key in ALL: self.assertNotIn(key, text)
                end = time.time() + 20
                while ARG in main.read_text(encoding='utf-8') or URL in main.read_text(encoding='utf-8'): self.assertLess(time.time(), end); time.sleep(0.05)
            finally: proc.terminate(); proc.wait(20); proc.stdout.close()
            now = json.loads(main.read_text(encoding='utf-8'))['connectors']; self.assertEqual((now[:2], now[4], {k: v for k, v in self.kept().items() if k in keys}), (saved, odd, keys)); self.assertNotIn('FAKE', json.dumps(now[2:4]))
        m._secret_cache.clear(); self.store.data['connectors'] = now[:4]; self.works()

    def restore(self, name=None):
        code, out = self.req('POST', '/api/backups/%s/restore' % (name or m.backup_write(self.store, 'manual', self.store.data)), {}); self.assertEqual(code, 200, out); return out

    def test_a_restore_on_this_mac_keeps_the_keys(self):
        self.store.data['connectors'] = self.older(); self.store.save(); name = m.backup_write(self.store, 'manual', self.store.data)
        self.assertNotIn('FAKE', json.dumps(m.backup_read(m.backup_path(self.store, name)))); out = self.restore(name)
        self.moved(); self.works(); self.assertEqual((out['connectorKeys'], out['connectorsSkipped']), ([], [])); keys = self.kept(); self.assertEqual(len(keys), 2)
        self.store.data['connectors'] = []; self.store.save(); out = self.restore(name)  # taken off since: they come back without their keys
        self.assertEqual((out['connectorKeys'], self.kept()), (['Old', 'Web'], keys)); self.assertTrue(self.shown('old')['needsKey'])

    def test_keys_in_an_older_copy_are_moved_once_it_is_put_back(self):
        name = 'zook-manual-20200101-000000.json'; m.backup_home(self.store).joinpath(name).write_text(json.dumps(dict(json.loads(m.backup_pack(self.store.data)), connectors=self.older())), encoding='utf-8')
        out = self.restore(name); self.moved(); self.works(); self.assertEqual((out['connectorKeys'], len(self.kept())), ([], 2)); m.backup_home(self.store).joinpath(name).unlink(); self.nowhere()

    def test_a_restore_names_what_waits_for_a_key_and_what_was_left_out(self):
        base = dict(name='', transport='stdio', command='/usr/bin/true', url='')
        copy = dict(json.loads(m.backup_pack(self.store.data)), connectors=[dict(base, id='a', name='No command', command=''), dict(base, id='b', name='Fine'), dict(base, id='c'), dict(base, id='d', name='Named key', secretName='API_KEY', secretId='x' * 32),
                                                                           dict(base, id='e', name='More', moreSecrets={'K': 'y' * 32}), dict(base, id='here', name='Here', command='')])
        here = dict(self.older()[0], id='here', name='Here')
        code, made = self.req('POST', '/api/backups/file', {'data': copy}); self.assertEqual(code, 201)  # a file from elsewhere, and one of this Mac's own
        own = 'zook-manual-20200101-000000.json'; m.backup_home(self.store).joinpath(own).write_text(json.dumps(copy), encoding='utf-8')
        for name in (made['name'], own):
            self.store.data['connectors'] = [dict(here, moreSecrets=['x'])]; self.store.save(); out = self.restore(name)
            self.assertEqual((out['connectorsSkipped'], out['connectorKeys']), (['No command', '沒有名稱的連接器'], ['Named key', 'More']))
            self.assertEqual([c['id'] for c in self.store.data['connectors']], ['here', 'b', 'd', 'e']); self.assertNotIn('connectorsLeft', self.store.data)
        for odd in ('x', [1, {'id': 1, 'name': 2}, {'id': 'z'}], {'a': 1}): self.assertNotIn('connectorsLeft', m.backup_check(dict(copy, connectors=[], connectorsLeft=odd)))

    def test_ordinary_settings_come_back_whole_where_the_connector_is_gone(self):
        kept = ["sh -c 'server --auth oauth'", """sh -c 'server --token "$TOKEN"; echo done'"""] + ORDINARY
        for n, command in enumerate(kept):
            with patch.object(m, 'connector_first_test', lambda *a, **k: (False, {})): self.assertEqual(self.req('POST', '/api/connectors', dict(name='Kept %d' % n, transport='stdio', command=command, env={'AUTH': 'oauth', 'API_KEY': '${API_KEY}'}))[0], 201, command)
        self.assertEqual(self.kept(), {})  # nothing in them is a key
        with patch.object(m, 'connector_first_test', lambda *a, **k: (False, {})): code, made = self.req('POST', '/api/connectors', dict(name='Key', transport='stdio', command="sh -c 'server --auth oauth --token \"%s\"; echo done'" % ARG))
        self.assertEqual(code, 201); self.assertEqual(self.config(made['id'][5:])['args'][1], 'server --auth oauth --token "%s"; echo done' % ARG); self.assertTrue(self.kept()); self.nowhere()
        name = m.backup_write(self.store, 'manual', self.store.data); self.store.data['connectors'] = []; self.store.save(); out = self.restore(name)
        self.assertEqual([c['command'] for c in self.store.data['connectors']][:-1], kept); self.assertEqual({json.dumps(c['env']) for c in self.store.data['connectors'][:-1]}, {json.dumps({'AUTH': 'oauth', 'API_KEY': '${API_KEY}'})})
        self.assertEqual(out['connectorKeys'], ['Key'])

    def test_a_data_file_that_cannot_be_read_names_them_too(self):
        plain = dict(self.older()[0], id='plain', name='Plain', command='/usr/bin/true', env={})
        self.store.data['connectors'] = self.older() + [plain]; self.store.save(); m.backup_write(self.store, 'manual', self.store.data); self.store.path.write_text('{"bots": [')
        got = m.Store(self.root / 'data').data; note = got['settings']['recovered']
        self.assertEqual((note['connectorKeys'], note['connectorsSkipped'], [c['id'] for c in got['connectors']], self.kept()), (['Old', 'Web'], [], ['old', 'web', 'plain'], {}))
        page = (SERVER.parents[1] / 'frontend/js/39-upkeep.js').read_text(encoding='utf-8'); self.assertIn('connectorsTold(r)', page); self.assertIn('connectorsTold(done)', page)

    def during(self, step, change, body, ident):
        """An edit during which something else is saved, just before the step named."""
        real, left = getattr(m, step), [change]
        def late(*args, **kwargs):
            if left: left.pop()()
            return real(*args, **kwargs)
        with patch.object(m, step, late): return self.req('PATCH', '/api/connectors/' + ident, body)

    def test_two_edits_at_once_keep_the_newer_key(self):
        one, _ = self.add(); env = self.shown(one)['config']['env']
        newer = lambda: self.assertEqual(self.req('PATCH', '/api/connectors/' + one, dict(env=dict(env, API_KEY='FAKEenv-new-1')))[0], 200)
        for step in ('connector_values', 'connector_publish'):
            for body in (dict(name='Renamed ' + step), dict(env=dict(env, API_KEY='FAKEenv-late'))):
                code, out = self.during(step, newer, body, one); self.assertEqual(code, 409, out); self.assertIn('別處', out['error'])
                self.assertEqual((self.config(one)['env']['API_KEY'], self.config(one)['args'][2], self.shown(one)['name']), ('FAKEenv-new-1', ARG, 'Program')); self.nowhere()
        count = len(list(self.keys.iterdir())); self.assertEqual(self.req('PATCH', '/api/connectors/' + one, dict(name='After'))[0], 200); self.assertEqual(len(list(self.keys.iterdir())), count)  # none left over

    def test_an_edit_does_not_bring_back_one_that_was_removed(self):
        for step in ('connector_values', 'connector_publish'):
            one, two = self.add()
            code, _ = self.during(step, lambda: self.req('DELETE', '/api/connectors/' + one), dict(name='Renamed'), one); self.assertEqual(code, 409)
            self.assertEqual([c['id'] for c in self.store.data['connectors']], [two]); self.req('DELETE', '/api/connectors/' + two); self.assertEqual(list(self.keys.iterdir()), [])

    def test_odd_fields_stop_neither_the_page_nor_a_backup(self):
        base = dict(name='Odd', transport='stdio', command='/usr/bin/true', url='')
        odd = [dict(base, id='a', env=['API_KEY=x']), dict(base, id='b', env={'API_KEY': 12345678, 'PORT': 3000}), dict(base, id='c', command=['x'], env={}), dict(base, id='d', oauth='x', url=5, env=None, headers=[1])]
        self.store.data['connectors'] = json.loads(json.dumps(odd))
        code, state = self.req('GET', '/api/state'); self.assertEqual(code, 200); self.assertNotIn('12345678', json.dumps(state)); self.assertNotIn('12345678', m.backup_pack(self.store.data).decode())
        self.store.data['connectors'] = []; copy = dict(json.loads(m.backup_pack(self.store.data)), connectors=odd); m.backup_check(copy)
        self.assertEqual([(c['id'], c['env'], c['headers']) for c in copy['connectors']], [('a', {}, {}), ('b', {'API_KEY': '12345678', 'PORT': '3000'}, {}), ('d', {}, {})])  # c could not be started
        m.restore_keep_access(self.store.data, copy); self.store.data['connectors'] = copy['connectors']
        self.assertEqual((self.req('GET', '/api/state')[0], self.req('GET', '/api/integrations')[0], self.req('POST', '/api/export', {})[0]), (200, 200, 200))

    def test_a_sign_in_never_takes_the_key_to_the_browser(self):
        _, two = self.add(); found = dict(authorize='https://svc.example/authorize', token='https://svc.example/token', register='https://svc.example/register', scope='', local=False)
        asked = []
        for resource, code in (('https://svc.example/mcp?mode=a&api_key=' + URL, 409), ('https://svc.example/mcp?api_key=' + URL.replace('-', '%2D'), 409), ('https://svc.example/mcp', 200)):
            with patch.object(m, 'oauth_discover', lambda url: dict(found, resource=resource)), patch.object(m, '_oauth_request', lambda *a, **k: (asked.append(a), (201, {}, {'client_id': 'c'}))[1]), patch.dict(os.environ, {'ZOOK_NO_BROWSER': '1'}):
                got, out = self.req('POST', '/api/connectors/%s/login' % two, {})
            self.assertEqual((got, len(asked)), (code, int(code == 200)), out); self.assertNotIn('FAKEurl', json.dumps(out)); self.assertNotIn('FAKEurl', json.dumps([f['resource'] for f in self.app.__dict__.get('oauth_flows', {}).values()]))
        self.assertIn('api_key', self.config(two)['url'])

    def test_what_was_being_written_when_zook_ended_is_deleted(self):
        class Ended(BaseException): pass
        one, _ = self.add(); long = {'1': 'x' * 1500}; used = sorted(self.keys.iterdir()); real = m.secret_set; private = next(c for c in self.store.data['connectors'] if c['id'] == one)['private']
        def ends(at):
            left = [at]
            def write(ident, value):
                left[0] -= 1
                if not left[0]: raise Ended()
                real(ident, value)
            return write
        for ident, at in ((m.ID(), 3), (private, 3)):  # a new one, and one that was being renewed
            with patch.object(m, 'secret_set', ends(at)): self.assertRaises(Ended, m.blob_set, ident, long)
        m.blob_set(m.ID(), long); m.connector_keys_write(dict(moreSecrets={}, secretName='K'), 'fake-key-12345', {})  # written, never saved
        self.assertGreater(len(list(self.keys.iterdir())), len(used)); self.assertNotIn('FAKE', (self.root / 'data/keys-writing.json').read_text())
        with patch.object(m, 'secret_delete', lambda ident: False): m.keys_settle(self.store)  # cannot be deleted now: next time
        m.keys_settle(self.store); self.assertEqual(sorted(self.keys.iterdir()), used); self.assertFalse((self.root / 'data/keys-writing.json').exists()); self.assertEqual(self.config(one)['args'][2], ARG)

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
        for change in (dict(args='-p {prompt} --api-key ' + ARG), dict(login='mycli login --token=' + ARG), dict(login='mycli login --api-key abcdefghijklmnop'), dict(login='mycli login --api-key abc'), dict(login="sh -c 'mycli --token abcdefghij'"), dict(install='API_TOKEN=%s sh x' % ARG)):
            code, out = self.req('POST', '/api/accounts/custom', dict(body, **change)); self.assertEqual(code, 400); self.assertIn('金鑰', out['error'])
        self.assertEqual(self.req('POST', '/api/accounts/custom', dict(body, args='-p {prompt} --auth oauth --max-tokens 40960000 --token-file /a/b12345678'))[0], 201)
        for login in ('mycli login --auth oauth', 'mycli login --api-key $MY_KEY', 'mycli login --api-key "$(cat ~/.key)"', 'mycli login --api-key-env MY_KEY', 'mycli login --password-stdin'):
            self.assertEqual(self.req('POST', '/api/accounts/custom', dict(body, name='Fine', id='custom-fine', login=login))[0], 201, login)
        self.store.data['customProviders'] = [dict(id='custom-old', name='Old', command='mycli', args='--api-key %s {prompt}' % ARG, model_args='', models=[], install='', login='', status='')]; self.store.save()
        self.nowhere(data_file=False); self.assertEqual(self.req('GET', '/api/state')[1]['customProviders'], [dict(id='custom-old', name='Old')])
        self.assertEqual(self.req('POST', '/api/accounts/custom', dict(id='custom-old', name='New name', command='mycli', args='--api-key %s {prompt}' % ARG))[0], 201)  # what was there is not lost
        self.assertIn(ARG, self.store.data['customProviders'][0]['args'])


class FindingKeysTest(unittest.TestCase):
    def check(self, command, *keys):
        found = {}
        def put(value, name=''): return '【已存金鑰%s】' % found.setdefault(value, str(len(found) + 1))
        out = m.command_keys_out(command, put); values = {n: v for v, n in found.items()}
        self.assertEqual(sorted(found), sorted(keys), command)
        self.assertEqual([m.keys_in(w, values) for w in m.shlex.split(out)], m.shlex.split(command))  # the same words once the keys are put back
        if not keys: self.assertEqual(out, command)

    def test_commands(self):
        for command, keys in (('npx -y pkg --api-key abc', ['abc']), ("npx pkg --token='a b\"c'", ['a b"c']), ('npx pkg --password "it\'s"', ["it's"]), ('env API_TOKEN=abc123 node x', ['abc123']),
                              ('abc-server --secret abc', ['abc']), ('npx mcp-remote https://x.example/a?token=q1&b=2 --header "Authorization: ApiKey one two"', ['q1', 'ApiKey one two']),
                              ('npx mcp-remote https://x.example --header Authorization:Bearer\\ zz9', ['zz9']), ('npx pg postgres://u:pw@h/db', ['pw']), ('npx pkg sk-abcdefghijkl1234', ['sk-abcdefghijkl1234']),
                              ("bash -c 'API_KEY=abcd node x'", ['abcd']), ('npx pkg --api-key same1 --token same1', ['same1'])): self.check(command, *keys)

    def test_a_command_inside_the_command(self):
        for command, keys in (("sh -c 'server --api-key abcdefgh12345678'", ['abcdefgh12345678']), ("bash -lc 'cd /a && server --token \"a b\" --port 3000 | tee x'", ['"a b"']),
                              ("sh -c 'API_KEY=\"ab cd\" server'", ['"ab cd"']), ("sh -c 'server --token -Ab12345678 --verbose'", ['-Ab12345678']),
                              ('sh -c "server --api-key abc\\"d e\\"f"', ['abc"d e"f'])): self.check(command, *keys)
        for command in ("sh -c 'server --api-key \"$KEY\" --port 1'", "sh -c 'server --auth --token --port 3000'"): self.check(command)

    def test_common_commands_stay_as_they_are(self):
        self.assertGreaterEqual(len(ORDINARY), 30)
        for command in ORDINARY + ["sh -c 'server --auth oauth'", """sh -c 'server --token "$TOKEN"; echo done'"""]: self.check(command)

    def test_a_key_beside_what_a_shell_reads(self):
        for command, keys in (("sh -c 'server --token abcd1234; echo done'", ['abcd1234']), ("sh -c 'a --auth oauth && b --api-key abcd1234|tee x'", ['abcd1234']), ("sh -c '(API_KEY=abcd1234 server)'", ['abcd1234']),
                              ("sh -c 'server --token abcd1234\nother'", ['abcd1234']), ("sh -c 'server --header \"X-Api-Key: ab cd\"; echo'", ['ab cd']), ("sh -c 'server --token \"ab;cd\"&'", ['"ab;cd"']),
                              ("ssh host 'server --token abcd1234; echo done'", ['abcd1234']), ('sh -c "bash -c \'server --token abcd1234\'"', ['abcd1234']), ("sh -c 'x --cmd=\"server --token abcd1234\"'", ['abcd1234']),
                              ("sh -c 'echo Authorization: Bearer abcd1234 | x'", ['abcd1234']), ("sh -c 'server \"--token\" abcd1234'", ['abcd1234']), ('docker run --env=API_KEY=abcd1234 --env=MODE=fast x', ['abcd1234']), ('npx pkg --auth user:pw', ['user:pw']), ('npx pkg --auth 9f8e7d6c5b4a', ['9f8e7d6c5b4a']), ('npx pkg --auth abcdefghijklmnopqrst', ['abcdefghijklmnopqrst']), ('npx pkg --token oauth', ['oauth']),
                              ('npx pkg --token ab;cd', ['ab;cd']), ('npx pkg --token /aB3xK9+zz==', ['/aB3xK9+zz==']), ('npx pkg "Server=x;Password=ab12;Database=y"', ['ab12']), ('npx pkg --token "${T:-abcd1234}"', ['${T:-abcd1234}'])): self.check(command, *keys)

    def test_a_key_that_starts_like_an_option(self):
        self.check('npx pkg --token -Ab12345678 --port 3000', '-Ab12345678'); self.check('npx pkg --token --9fA_xyz', '--9fA_xyz')
        for command in ('npx pkg --auth --verbose', 'npx pkg --auth -v x', 'npx pkg --auth --max-tokens=5'): self.check(command)

    def test_headers_written_as_json(self):
        for text, key in (('{"X-Api-Key": "abc\'d-1"}', "abc'd-1"), ('{"Authorization": "Bearer zz9"}', 'zz9'), ("{'X-Api-Key':'abc1'}", 'abc1'), ('--api-key abc1 --port 3', 'abc1')):
            out, found = m.connector_hidden(dict(command='x', env={'EXTRA': text}))
            self.assertNotIn(key, out['env']['EXTRA']); self.assertEqual((list(found.values()), m.keys_in(out['env']['EXTRA'], found)), ([key], text))
        self.assertEqual(m.connector_hidden(dict(command='x', env={'EXTRA': '{"mode": "fast", "token": null}'}))[1], {})

    def test_what_is_not_a_key(self):
        for command in ('npx -y @scope/server /Users/a/keyboard', 'npx pkg --max-tokens 4096 --port 3000', 'npx pkg --no-auth https://x.example:8080/a?mode=b', 'npx pkg --token-file /a/b',
                        'npx pkg --api-key $API_KEY', 'uvx --from git+https://github.com/a/b tool', 'node "/a b/c.js" --author me'): self.check(command)


if __name__ == '__main__': unittest.main()
