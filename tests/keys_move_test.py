# -*- coding: utf-8 -*-
"""Keys an earlier version left written out in the data are moved to the Keychain once: written, read back, and only then replaced by a
mark. Whatever fails on the way, no key is lost and everything still works. Every key here is made up, and kept in a temporary folder."""
import base64, copy, http.client, importlib.util, json, os, shlex, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest.mock import patch

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
spec = importlib.util.spec_from_file_location('zook_keys_move_test', SERVER)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
CLI = r'''#!/usr/bin/env python3
import json, os, sys
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'ran.jsonl'), 'a') as f: f.write(json.dumps([sys.argv[1:], os.environ.get('MY_TOKEN')]) + '\n')
print('done ' + ' '.join(sys.argv[1:2]) + ' ' + (os.environ.get('MY_TOKEN') or ''))
'''
ARG, MODEL, LOGIN, STATUS = 'FAKEarg "1\' $x', 'FAKEmodel-12345678', 'FAKElogin-12345678', 'FAKEstatus-12345678'
INSTALL = "FAKEinstall's $HOME `x` \\ \"q\" 值"


class Ended(BaseException): pass


class KeysMoveTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); self.keys = self.root / 'keys'; self.keys.mkdir(); (self.root / 'home').mkdir()
        self.env = patch.dict(os.environ, {'ZOOK_SECRETS_DIR': str(self.keys), 'HOME': str(self.root / 'home'), 'ZOOK_SKIP_UPDATE_CHECK': '1', 'ZOOK_NO_INTRO': '1', 'ZOOK_SHELL_ENV': '0', 'ZOOK_SCHEDULE_TICK': '3600', 'PATH': '/usr/bin:/bin', 'ZOOK_CLI_DIRS': ''}); self.env.start()
        self.dirs = patch.object(m.P, 'SEARCH_DIRS', ()); self.dirs.start()  # no AI CLI of this Mac is found
        self.cli = self.root / 'my-cli'; self.cli.write_text(CLI); self.cli.chmod(0o755); m._secret_cache.clear(); m._secret_hang[0] = m._held_wait[0] = 0.0; m._blob_gone.clear(); m._oauth_held.clear()
        self.store = m.Store(self.root / 'data'); self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'token')
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        cli = shlex.quote(str(self.cli))
        self.custom = dict(id='custom-mine', name='Mine', command=str(self.cli), args='-p {prompt} --api-key %s' % shlex.quote(ARG), model_args='--model {model} --token=' + MODEL, models=['big'],
                           install='export MY_TOKEN=%s; %s install && true' % (shlex.quote(INSTALL), cli), login='%s login --token "%s"' % (cli, LOGIN), status='%s status --token %s' % (cli, STATUS))
        base = dict(transport='stdio', command='/usr/bin/true --api-key FAKEcmd-12345678 --port 3000', url='', env={'API_KEY': 'FAKEenv 值 "1', 'MODE': 'fast'}, secretName='', secretId='', headers={}, moreSecrets={}, origin='')
        self.old = dict(base, id='old', name='Old'); self.web = dict(base, id='web', name='Web', transport='http', command='', env={}, url='https://svc.example/mcp?api_key=FAKEurl-12345678')
        self.store.data['connectors'] = copy.deepcopy([self.old, self.web]); self.store.data['customProviders'] = [copy.deepcopy(self.custom)]; self.store.save()

    def tearDown(self): self.app.shutdown(); self.app.server_close(); self.dirs.stop(); self.env.stop(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=60)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer token'}); resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def disk(self): return json.loads((self.root / 'data/swarmr.json').read_text(encoding='utf-8'))
    def texts(self): return ''.join(p.read_text(encoding='utf-8', errors='replace') for p in (self.root / 'data').rglob('*') if p.is_file())
    def kept(self): return sorted(p.name for p in self.keys.iterdir())
    def ran(self):
        file = self.root / 'ran.jsonl'; out = [json.loads(x) for x in file.read_text().splitlines()] if file.exists() else []
        if file.exists(): file.unlink()
        return out

    def works(self, store=None):
        """What is started and reached has the keys, whether they are still in the data or not."""
        m._secret_cache.clear(); store = store or self.store; m._active['data'] = store.data
        found = m.inventory_for(store)['_private']['mcp']
        self.assertEqual((found['zook:old']['args'], found['zook:old']['env']['API_KEY'], found['zook:web']['url']), (['--api-key', 'FAKEcmd-12345678', '--port', '3000'], 'FAKEenv 值 "1', self.web['url']))
        mine = m.P.spec(store.data, 'custom-mine')
        self.assertEqual(m.P.command_args(mine, 'f', 'hi', 'big')[0][1:], ['-p', 'hi', '--api-key', ARG, '--model', 'big', '--token=' + MODEL])
        self.assertEqual(m.login_args('custom-mine', 'custom'), [str(self.cli), 'login', '--token', LOGIN])
        self.assertEqual(m.install_args('custom-mine'), ['/bin/bash', '-lc', self.custom['install']])

    def moved(self, data=None):
        data = data or self.disk(); self.assertNotIn('FAKE', json.dumps(data, ensure_ascii=False)); self.assertTrue(all(x['private'] for x in data['connectors'] + data['customProviders']))

    def notices(self): return [n for n in self.app.notices if '鑰匙圈' in n['title']]

    def test_opening_zook_moves_them_and_everything_still_works(self):
        (self.root / 'run').mkdir(); err = open(self.root / 'run/err', 'w')
        for turn in range(2):
            proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', self.temp.name], stdout=subprocess.PIPE, stderr=err, env=dict(os.environ))
            try:
                began = json.loads(proc.stdout.readline()); end = time.time() + 20
                while 'FAKE' in self.texts() or (self.root / 'data/keys-writing.json').exists() and self.notes(): self.assertLess(time.time(), end); time.sleep(0.05)
                self.assertTrue(began['port'])
            finally: proc.terminate(); proc.wait(20); proc.stdout.close()
            self.moved()
            if not turn: first = self.disk(), self.kept()
        err.close(); self.assertNotIn('FAKE', (self.root / 'run/err').read_text())
        self.assertEqual(([self.disk()[k] for k in ('connectors', 'customProviders')], self.kept()), ([first[0][k] for k in ('connectors', 'customProviders')], first[1]))  # once
        self.works(m.Store(self.root / 'data'))

    def notes(self): return m.key_notes(self.root / 'data')

    def test_an_earlier_version_opened_again_deletes_none_of_them(self):
        m.keys_move(self.store); self.moved(); self.assertEqual(self.notes(), {})  # it deletes what is listed there and it does not find in the data

    def test_a_custom_cli_runs_signs_in_and_installs_with_its_keys(self):
        m.keys_move(self.store); self.moved()
        bot = self.store.data['bots'][0]['id']; self.assertEqual(self.req('PATCH', '/api/bots/' + bot, {'provider': 'custom-mine', 'model': 'big'})[0], 200)
        job = self.req('POST', '/api/chat', {'botId': bot, 'content': 'hello'})[1]['jobId']; self.wait(lambda: self.req('GET', '/api/jobs/' + job)[1]['status'] != 'running')
        self.assertEqual(self.req('GET', '/api/jobs/' + job)[1]['status'], 'completed'); args = self.ran()[-1][0]
        self.assertEqual((args[0], args[2:]), ('-p', ['--api-key', ARG, '--model', 'big', '--token=' + MODEL]))
        p = self.provider(); self.assertEqual((p['status'], p['issue']), ('logged_in', '')); self.assertNotIn('FAKE', json.dumps(p)); self.assertIn([['status', '--token', STATUS], None], self.ran())
        for action, key, want in (('login', 'login', [['login', '--token', LOGIN], None]), ('install', 'install', [['install'], INSTALL])):
            self.assertEqual(self.req('POST', '/api/accounts/custom-mine/' + action, {})[0], 202); self.wait(lambda: self.provider()[key]['state'] != 'running')
            flow = self.provider()[key]; self.assertEqual(flow['state'], 'succeeded'); self.assertIn(want, self.ran()); self.assertNotIn('FAKE', json.dumps(flow, ensure_ascii=False)); self.assertIn('done ' + action, json.dumps(flow))
        self.store.save(everything=True); self.assertNotIn('FAKE', self.texts())

    def provider(self): return next(x for x in self.req('GET', '/api/accounts')[1]['providers'] if x['id'] == 'custom-mine')
    def wait(self, ready):
        end = time.time() + 30
        while not ready(): self.assertLess(time.time(), end); time.sleep(0.05)

    def test_whatever_fails_they_stay_as_they_were_and_it_is_said_once(self):
        real = m.blob_get
        before = copy.deepcopy([self.store.data['connectors'], self.store.data['customProviders']])
        for step, how in (('secret_set', dict(side_effect=RuntimeError('locked'))), ('blob_get', dict(side_effect=lambda ident: dict(real(ident) or {}, **{'1': 'other'}))), ('blob_get', dict(return_value=None)), ('blob_set', dict(side_effect=OSError('full')))):
            with patch.object(m, step, **how): m.keys_move(self.store)
            self.assertEqual([self.store.data['connectors'], self.store.data['customProviders']], before, step); self.assertEqual(self.kept(), [], step); self.assertIn('FAKEarg', json.dumps(self.disk())); self.works()
        with patch.object(self.store, 'save_main', side_effect=OSError('full')): m.keys_move(self.store)
        self.assertEqual([self.store.data['connectors'], self.store.data['customProviders']], before); self.works()
        self.assertEqual(len(self.notices()), 1); self.assertNotIn('FAKE', json.dumps(self.notices())); self.assertIn('照常可以用', self.notices()[0]['body'])
        m.keys_settle(self.store); self.assertEqual(self.kept(), [])  # what was written before the save failed
        m.keys_move(self.store); self.moved(); self.works(); self.assertEqual(len(self.notices()), 1); self.assertNotIn('keysMoveTold', self.disk()['settings'])

    def test_one_that_fails_holds_up_no_other(self):
        real = m.blob_set
        def one(ident, value):
            if 'FAKEenv 值 "1' in value.values(): raise RuntimeError('no')
            real(ident, value)
        with patch.object(m, 'blob_set', one): m.keys_move(self.store)
        self.assertEqual(self.store.data['connectors'][0], self.old); self.assertTrue(self.store.data['connectors'][1]['private'] and self.store.data['customProviders'][0]['private']); self.works()

    def test_a_save_that_fails_after_the_file_was_written_loses_nothing(self):
        with patch.object(self.store, 'chats_drop_gone', side_effect=OSError('late')): m.keys_move(self.store)
        self.works(); fresh = m.Store(self.root / 'data'); m.keys_settle(fresh); self.works(fresh)  # Zook ends right there: the file already names them

    def test_zook_ending_at_any_step_loses_nothing(self):
        start = json.loads(json.dumps(self.store.data)); points = 0
        for step in ('secret_set', 'secret_delete', '_write_whole', 'key_noted', 'save_main', 'after'):
            for at in range(1, 40):
                for file in self.keys.iterdir(): file.unlink()
                self.store.data = m._active['data'] = copy.deepcopy(start); (self.root / 'data/keys-writing.json').unlink(missing_ok=True); self.store.save(); m._secret_cache.clear()
                left = [at]; owner, name = (self.store, 'save_main') if step in ('save_main', 'after') else (m, step); real = getattr(owner, name)
                def ends(*args, **kwargs):
                    left[0] -= 1
                    if not left[0] and step != 'after': raise Ended()
                    out = real(*args, **kwargs)
                    if not left[0]: raise Ended()
                    return out
                with patch.object(owner, name, ends):
                    try: m.keys_move(self.store)
                    except Ended: pass
                if left[0] > 0: break  # there is no such step any more
                points += 1; m._secret_cache.clear(); fresh = m.Store(self.root / 'data'); self.works(fresh)
                m.keys_settle(fresh); m.keys_move(fresh); self.moved(); self.works(fresh)
                self.assertEqual(len(self.kept()), 3, (step, at))  # and nothing is left over
        self.assertGreater(points, 12); self.store.data = m._active['data'] = copy.deepcopy(start)

    def test_what_the_user_saves_meanwhile_is_never_written_over(self):
        real, left = m.blob_set, [1]
        def slow(ident, value):
            real(ident, value)
            if left:  # saved in the window between the Keychain and the data
                left.pop(); self.assertEqual(self.req('PATCH', '/api/connectors/old', dict(name='Renamed', env={'API_KEY': 'FAKEnewer-1234', 'MODE': 'slow'}))[0], 200)
        with patch.object(m, 'blob_set', slow): m.keys_move(self.store)
        one = next(c for c in self.store.data['connectors'] if c['id'] == 'old'); self.assertEqual((one['name'], one['env']['MODE']), ('Renamed', 'slow')); self.moved()
        self.assertEqual(m.inventory_for(self.store)['_private']['mcp']['zook:old']['env']['API_KEY'], 'FAKEnewer-1234'); self.assertEqual(len(self.kept()), 3)
        with patch.object(m, 'blob_set', lambda ident, value: (real(ident, value), self.store.data['connectors'].clear())):
            self.store.data['connectors'] = [copy.deepcopy(self.web)]; m.keys_move(self.store)
        self.assertEqual((self.store.data['connectors'], self.notices()), ([], []))  # taken off meanwhile: not brought back

    def security(self, answer):
        """The real way to the Keychain with `security` itself replaced: nothing of this Mac's Keychain is read or changed."""
        calls = []
        real = subprocess.run
        def run(args, input=None, timeout=None, **more):
            if args[0] == str(self.cli): return real(args, input=input, timeout=timeout, **more)
            assert args[0] == '/usr/bin/security', args
            calls.append((args, timeout)); self.assertNotIn('FAKE', json.dumps(args)); return answer(args, input, timeout)
        return calls, (patch.object(m, '_secret_file', lambda ident: None), patch.object(m.subprocess, 'run', run), patch.object(m, 'KEYCHAIN_SERVICE', 'zook-test'))

    def test_no_key_is_on_a_command_line_and_it_is_read_back(self):
        items = {}
        def answer(args, given, timeout):
            if args[1] == '-i': words = shlex.split(given.decode()); items[words[words.index('-a') + 1]] = words[words.index('-w') + 1]; return subprocess.CompletedProcess(args, 0, b'')
            ident = args[args.index('-a') + 1]; gone = ident not in items
            if args[1] == 'delete-generic-password': items.pop(ident, None); return subprocess.CompletedProcess(args, 44 if gone else 0, b'')
            return subprocess.CompletedProcess(args, 44 if gone else 0, b'' if gone else items[ident].encode())
        calls, how = self.security(answer)
        with how[0], how[1], how[2]: m.keys_move(self.store)
        self.moved(); self.assertEqual(len(items), 3); self.assertEqual(self.kept(), []); self.assertTrue(all(t <= 20 for _, t in calls))
        for ident, value in items.items(): (self.keys / ident).write_text(value)
        self.works()

    def test_a_keychain_that_does_not_answer_holds_nothing_up(self):
        def answer(args, given, timeout): time.sleep(timeout); raise subprocess.TimeoutExpired(args, timeout)
        calls, how = self.security(answer); began = time.monotonic()
        with how[0], how[1], how[2]:
            mover = threading.Thread(target=m.keys_move, args=(self.store, 1)); mover.start(); time.sleep(0.2)
            asked = time.monotonic()
            with self.store.lock: self.store.data['settings']['rules'] = 'saved meanwhile'; self.store.save()
            self.assertLess(time.monotonic() - asked, 0.5); mover.join(10); self.assertLess(time.monotonic() - began, 4)
            self.assertEqual((m.KEYS_MOVE_SECONDS, self.disk()['settings']['rules']), (20, 'saved meanwhile'))
            m.key_note('a' * 32, 40); began = time.monotonic()
            with patch.object(m, 'KEYS_SETTLE_SECONDS', 0.5): m.keys_settle(self.store)  # nor does opening Zook wait for it
            self.assertLess(time.monotonic() - began, 3); self.assertIn('a' * 32, self.notes())
        self.assertEqual((self.store.data['connectors'], self.store.data['customProviders'], len(self.notices())), ([self.old, self.web], [self.custom], 1)); self.works()

    def test_settings_that_would_not_come_back_the_same_are_left_alone(self):
        odd = [dict(self.old, id='a', env=['API_KEY=x']), dict(self.old, id='b', env={'API_KEY': 12345678}), dict(self.old, id='c', command=['x'], env={'API_KEY': 'FAKE-odd-1234'}), dict(self.old, id='d', command='x --api-key FAKE-odd "'), 'x', {'name': 'no id'}]
        rows = [dict(id='custom-e', name='E', args=5), 'y']
        self.store.data['connectors'] = copy.deepcopy(odd); self.store.data['customProviders'] = copy.deepcopy(rows)
        for kind, ident in [('connectors', x) for x in 'abcd'] + [('customProviders', 'custom-e')]:
            m._keys_by.end = time.monotonic() + 9; m._key_move(self.store, kind, ident)
        self.assertEqual(self.store.data['connectors'][1:4], odd[1:4]); self.assertEqual(self.store.data['customProviders'], rows); self.assertEqual(len(self.kept()), int(self.store.data['connectors'][0] != odd[0]))

    def test_a_mark_without_its_key_is_never_used_in_its_place(self):
        m.keys_move(self.store); [f.unlink() for f in self.keys.iterdir()]; m._secret_cache.clear()  # the data on another Mac
        bot = self.store.data['bots'][0]['id']; self.assertEqual(self.req('PATCH', '/api/bots/' + bot, {'provider': 'custom-mine', 'model': ''})[0], 200)
        job = self.req('POST', '/api/chat', {'botId': bot, 'content': 'hello'})[1]['jobId']; self.wait(lambda: self.req('GET', '/api/jobs/' + job)[1]['status'] != 'running')
        job = self.req('GET', '/api/jobs/' + job)[1]; self.assertEqual(job['status'], 'failed'); self.assertIn('請重新設定金鑰', job['error'])
        p = self.provider(); self.assertIn('請重新設定金鑰', p['issue']); self.assertNotEqual(p['status'], 'logged_in')
        for action in ('login', 'install'):
            code, out = self.req('POST', '/api/accounts/custom-mine/' + action, {}); self.assertEqual(code, 409); self.assertIn('請重新設定金鑰', out['error'])
        self.assertFalse([x for x in self.ran() if x[0] != ['--version']])
        reached = []
        with patch.object(m, 'oauth_discover', lambda url: reached.append(url)), patch.object(m, 'oauth_token', lambda info, resource, lost: reached.append(resource)):
            self.store.data['connectors'][1]['oauth'] = dict(secretId='a' * 32, url=self.store.data['connectors'][1]['url'], resource='')
            code, out = self.req('POST', '/api/connectors/web/login', {}); self.assertEqual(code, 409); self.assertIn('重新貼上金鑰', out['error']); self.assertEqual(m.oauth_access(self.store, self.store.data['connectors'][1]), '')
        self.assertEqual(reached, [])
        for ident in ('old', 'web'): out = self.req('POST', '/api/mcp/zook:%s/test' % ident, {})[1]; self.assertEqual(out['status'], 'error'); self.assertIn('重新貼上金鑰', out['error'])

    def test_a_keychain_that_was_locked_is_read_again(self):
        m.keys_move(self.store); m._secret_cache.clear(); real = m._secret_read
        with patch.object(m, '_secret_read', lambda ident: ''): self.assertIn('請重新設定金鑰', self.provider()['issue'])
        self.works_custom(); self.assertEqual(self.provider()['issue'], '')

    def works_custom(self): self.assertIn(ARG, m.P.command_args(m.P.spec(self.store.data, 'custom-mine'), 'f', 'hi', '')[0])

    def form(self, **change): return dict({k: self.store.data['customProviders'][0][k] for k in ('id', 'name', 'command', 'args', 'model_args', 'models', 'install', 'login', 'status')}, **change)

    def test_editing_a_custom_cli(self):
        m.keys_move(self.store); kept = self.kept()
        code, out = self.req('POST', '/api/accounts/custom', self.form(name='Renamed')); self.assertEqual(code, 201); self.assertNotIn('private', out); self.works(); self.assertEqual(self.store.data['customProviders'][0]['name'], 'Renamed')
        self.assertEqual(self.req('POST', '/api/accounts/custom', dict(self.custom, name='Older form'))[0], 201); self.moved(); self.works()  # opened before they were moved
        for args in ('--api-key 【已存金鑰99】', '--api-key FAKEother-123'): self.assertEqual(self.req('POST', '/api/accounts/custom', self.form(args=args))[0], 400)
        self.assertEqual(self.req('POST', '/api/accounts/custom', dict(name='Other', command='x', args='--api-key 【已存金鑰1】'))[0], 400)  # another one's key
        self.works(); self.assertEqual(self.kept(), kept)
        with patch.object(self.store, 'save_main', side_effect=OSError('full')): self.assertEqual(self.req('POST', '/api/accounts/custom', self.form(args='-p {prompt}', model_args='', install='', login='', status=''))[0], 500)
        self.assertEqual(self.kept(), kept)
        self.assertEqual(self.req('POST', '/api/accounts/custom', self.form(args='-p {prompt}', model_args='', install='', login='', status=''))[0], 201)
        self.assertEqual(len(self.kept()), 2); self.assertNotIn('private', self.store.data['customProviders'][0])

    def test_a_mark_stays_in_the_line_its_key_was_in(self):
        self.store.data['customProviders'][0].update(login='echo hi', status='echo hi'); m.keys_move(self.store); before = copy.deepcopy(self.store.data['customProviders'])
        for line in ('login', 'status', 'install', 'model_args'):
            code, out = self.req('POST', '/api/accounts/custom', self.form(**{line: 'echo --token 【已存金鑰1】'})); self.assertEqual(code, 400, line); self.assertIn('重新設定金鑰', out['error'])
        self.assertEqual(self.store.data['customProviders'], before)
        self.assertEqual(self.req('POST', '/api/accounts/custom', self.form(args='--api-key 【已存金鑰1】 -p {prompt}'))[0], 201)

    def test_a_keychain_that_could_not_be_read_is_asked_again(self):
        """Locked, refused or too slow is not the same as no such item: nothing is kept, and nobody is asked to paste a key again."""
        m.keys_move(self.store); how, asked = [36], []
        def answer(args, given, timeout):
            asked.append(args); ident = args[args.index('-a') + 1]; file = self.keys / ident
            if how[0] == 'slow': raise subprocess.TimeoutExpired(args, timeout)
            return subprocess.CompletedProcess(args, how[0] or (0 if file.exists() else 44), file.read_bytes() if not how[0] and file.exists() else b'')
        fake = self.security(answer)[1]; m._secret_cache.clear()
        with fake[0], fake[1], fake[2]:
            for state in (36, 'slow', 128):
                how[0] = state; m._secret_cache.clear(); one = next(x for x in self.req('GET', '/api/integrations')[1]['mcp'] if x['id'] == 'zook:old')
                self.assertTrue(one['needsKey'] and one['keyLater'], state); self.assertEqual(self.req('POST', '/api/mcp/zook:old/test', {})[1]['error'], m.KEY_LATER); self.assertIn('稍後再試', self.provider()['issue'])
                code, out = self.req('PATCH', '/api/connectors/old', {'name': 'Again'}); self.assertEqual((code, out.get('error')), (409, m.KEY_LATER))
                self.assertEqual(self.req('POST', '/api/connectors/web/login', {})[1]['error'], m.KEY_LATER)
                how[0] = 0; one = next(x for x in self.req('GET', '/api/integrations')[1]['mcp'] if x['id'] == 'zook:old'); self.assertFalse(one['needsKey'] or one['keyLater'], state); self.assertEqual(self.provider()['issue'], '')
            how[0] = 44; m._secret_cache.clear(); one = next(x for x in self.req('GET', '/api/integrations')[1]['mcp'] if x['id'] == 'zook:old')
            self.assertEqual((one['needsKey'], one['keyLater']), (True, False)); self.assertIn('重新設定金鑰', self.provider()['issue'])

    def test_a_keychain_that_hangs_is_waited_for_once(self):
        m.keys_move(self.store); m._secret_cache.clear(); asked = []
        def answer(args, given, timeout): asked.append(args); time.sleep(1.1); raise subprocess.TimeoutExpired(args, timeout)
        fake = self.security(answer)[1]
        try:
            with fake[0], fake[1], fake[2]: m.inventory_for(self.store); self.assertEqual(len(asked), 1)
        finally: m._secret_hang[0] = 0.0

    def test_keys_that_could_not_be_deleted_are_deleted_later(self):
        m.keys_move(self.store); gone = {self.store.data['customProviders'][0]['private'], self.store.data['connectors'][0]['private']}; real = m._secret_read
        with patch.object(m, 'secret_delete', lambda ident: False), patch.object(m, '_secret_read', lambda ident: None): m._secret_cache.clear(); self.removed()
        self.assertEqual((len(self.kept()), set(self.notes())), (3, gone)); m.keys_settle(m.Store(self.root / 'data')); self.assertEqual((len(self.kept()), self.notes()), (1, {}))

    def test_zook_ending_while_they_are_deleted_leaves_none(self):
        m.keys_move(self.store); m._secret_cache.clear()
        with patch.object(m, 'blob_delete', lambda ident: None): self.removed()  # it ended right after the data was saved
        self.assertEqual(len(self.kept()), 3); m.keys_settle(m.Store(self.root / 'data')); self.assertEqual(len(self.kept()), 1)

    def removed(self): self.assertEqual([self.req('POST', '/api/accounts/custom-mine/remove', {})[0], self.req('DELETE', '/api/connectors/old')[0]], [200, 200])

    def test_a_key_another_one_still_uses_is_not_deleted(self):
        m.keys_move(self.store); self.store.data['customProviders'].append(dict(self.store.data['customProviders'][0], id='custom-two', name='Two')); self.store.data['connectors'].append(dict(self.store.data['connectors'][0], id='two', name='Two')); self.store.save()
        self.removed(); m.keys_settle(self.store); self.assertEqual(len(self.kept()), 3); m._secret_cache.clear()
        self.assertIn(ARG, m.P.command_args(m.P.spec(self.store.data, 'custom-two'), 'f', 'hi', '')[0]); self.assertEqual(m.inventory_for(self.store)['_private']['mcp']['zook:two']['args'][1], 'FAKEcmd-12345678')

    def test_a_key_of_several_lines_is_moved_whole_or_not_at_all(self):
        lines = 'FAKEone-1234\nFAKEtwo-1234\nFAKEthree-12'
        for text in ('export MY_TOKEN="%s"; echo ok', "export MY_TOKEN='%s' && echo ok", 'x --api-key "%s" --port 3', "bash -c 'x --token \"%s\"\necho ok'", 'x --token="%s"\necho ok'):
            row = dict(id='custom-l', name='L', command='x', args='', model_args='', models=[], install=text % lines, login='', status=''); self.store.data['customProviders'] = [copy.deepcopy(row)]; m.keys_move(self.store)
            now = self.store.data['customProviders'][0]; self.assertNotIn('FAKE', json.dumps(now), text); self.assertIn('ok' if 'ok' in text else '--port 3', now['install']); self.assertEqual(m.custom_open(dict(now, custom=True), 'install')['install'], row['install'])
        for text in ('x --header "Authorization: Bearer %s"', 'x --token "%s', 'bash -c "x --token=\\"%s\\""', "x --data '{\"token\": \"%s\"}'"):
            row = dict(id='custom-l', name='L', command='x', args='', model_args='', models=[], install=text % lines, login='', status=''); self.store.data['customProviders'] = [copy.deepcopy(row)]; m.keys_move(self.store)
            now = self.store.data['customProviders'][0]
            if now != row: self.assertNotIn('FAKE', json.dumps(now), text); self.assertEqual(m.custom_open(dict(now, custom=True), 'install')['install'], row['install'])
        for change in (dict(command="/usr/bin/true --api-key '%s'" % lines), dict(env={'NOTE': 'MY_TOKEN="%s"' % lines}), dict(env={'NOTE': 'Authorization: Bearer ' + lines}), dict(command='/usr/bin/true --header "Authorization: Bearer %s"' % lines)):
            row = dict(self.old, env={}, command='/usr/bin/true'); row.update(change); self.store.data['connectors'] = [copy.deepcopy(row)]; m.keys_move(self.store); now = self.store.data['connectors'][0]
            if now != row: self.assertNotIn('FAKE', json.dumps(now), change)

    def test_removing_a_custom_cli_deletes_its_keys(self):
        m.keys_move(self.store); self.assertEqual(self.req('POST', '/api/accounts/custom-mine/remove', {})[0], 200); self.assertEqual((self.store.data['customProviders'], len(self.kept())), ([], 2))

    # ---- 「讀不到」 is never taken for 「沒有」
    def locked(self): m._secret_cache.clear(); return patch.object(m, '_secret_read', lambda ident: None)
    def one(self, ident): return next(x for x in m.inventory_for(self.store)['mcp'] if x['id'] == ident)

    def signed_in(self, life=3600):
        """A connector and Google, both signed in and in use."""
        tokens = dict(access='FAKEaccess-1', refresh='FAKErefresh-1', expiresAt=time.time() + life, life=3600, secret=''); info = dict(clientId='client', tokenEndpoint='https://svc.example/token', local=False)
        for ident in ('a' * 32, 'b' * 32): m.blob_set(ident, tokens)
        url = 'https://svc.example/mcp'; self.store.data['connectors'] = [dict(self.web, url=url, oauth=dict(info, secretId='a' * 32, url=url, resource=url))]
        self.store.data['settings'].update(google=dict(info, secretId='b' * 32, email='me@example.com'), sharedMcp=['zook:web', m.GOOGLE_ID]); self.store.save()

    def test_a_sign_in_that_cannot_be_read_is_not_signed_out(self):
        self.signed_in(); before, kept = self.disk(), self.kept(); record = self.store.data['connectors'][0]
        with self.locked():
            self.assertEqual((m.oauth_access(self.store, record), m.google_access(self.store)), ('', '')); found = m.inventory_for(self.store)
            for ident in ('zook:web', m.GOOGLE_ID):
                one = next(x for x in found['mcp'] if x['id'] == ident); self.assertTrue(one['needsKey'] and one['keyLater'], ident); self.assertFalse(one['needsLogin'] or one.get('needsSetup'), ident)
                self.assertEqual(m.runtime_module().test_connection(ident, found)['error'], m.KEY_LATER)
            with self.assertRaisesRegex(ValueError, '稍後再試'): m.google_begin(self.app, '', '', False, add=True)
        self.assertEqual((self.disk(), self.kept()), (before, kept)); self.assertEqual((m.oauth_access(self.store, record), m.google_access(self.store)), ('FAKEaccess-1', 'FAKEaccess-1'))  # and works again by itself
        self.assertFalse(self.one('zook:web')['keyLater'] or self.one(m.GOOGLE_ID).get('keyLater'))
        for file in self.keys.iterdir(): file.unlink()
        m._secret_cache.clear(); m.oauth_access(self.store, record); m.google_access(self.store)  # surely gone: this one is a sign-out
        self.assertTrue(self.store.data['connectors'][0]['oauth']['needsLogin'] and self.store.data['settings']['google']['needsLogin'])

    def test_renewed_tokens_are_kept_until_the_keychain_takes_them(self):
        answers = lambda *a, form=None, **k: (200, {}, dict(access_token='FAKEaccess-2', refresh_token='FAKErefresh-2', expires_in=3600)) if form['refresh_token'] == 'FAKErefresh-1' else (400, {}, {'error': 'invalid_grant'})
        for broken in ('reads', 'writes'):
            self.signed_in(life=60); before = self.disk(); record = self.store.data['connectors'][0]; now = [False]; read, write = m._secret_read, m._secret_write
            def answer(*a, **k): now[0] = True; m._secret_cache.clear() if broken == 'reads' else None; return answers(*a, **k)  # it is locked while the service answers
            def writes(ident, value):
                if now[0]: raise OSError('locked')
                write(ident, value)
            with patch.object(m, '_oauth_request', answer), patch.object(m, '_secret_read', lambda ident: None if now[0] and broken == 'reads' else read(ident)), patch.object(m, '_secret_write', writes):
                for _ in range(2): self.assertEqual(m.oauth_access(self.store, record), 'FAKEaccess-2', broken)
                self.assertEqual(self.disk(), before)
            m._secret_cache.clear(); self.assertEqual(m.blob_get('a' * 32)['refresh'], 'FAKErefresh-1')  # nothing was written over
            self.assertEqual(m.oauth_access(self.store, record), 'FAKEaccess-2'); m._secret_cache.clear(); self.assertEqual(m.blob_get('a' * 32)['refresh'], 'FAKErefresh-2', broken)
        self.signed_in(life=60)
        def leaves(*a, **k): m.blob_delete('c' * 32); self.store.data['connectors'][0].pop('oauth'); m.blob_delete('a' * 32); return answers(*a, **k)
        with patch.object(m, '_oauth_request', leaves): self.assertEqual(m.oauth_access(self.store, copy.deepcopy(self.store.data['connectors'][0])), '')  # signed out meanwhile: not brought back
        self.assertIsNone(m.blob_get('a' * 32))

    def test_signed_out_while_the_keychain_is_locked_is_not_brought_back(self):
        renewed = lambda *a, **k: (200, {}, dict(access_token='FAKEaccess-2', refresh_token='FAKErefresh-2', expires_in=3600))
        for when in ('before', 'during', 'held', 'writing'):
            self.signed_in(life=60); record = copy.deepcopy(self.store.data['connectors'][0]); real = m.blob_set  # what a reply already running has
            def out():
                self.store.data['connectors'][0].pop('oauth', None)
                with patch.object(m, 'secret_delete', lambda ident: False): m.blob_delete('a' * 32)
            def answer(*a, **k): when == 'during' and out(); return renewed()
            def writes(ident, value): real(ident, value); out()
            with patch.object(m, '_oauth_request', answer):
                if when == 'before': out()
                if when == 'held':
                    with patch.object(m, 'blob_set', side_effect=RuntimeError('locked')): self.assertEqual(m.oauth_access(self.store, record), 'FAKEaccess-2')
                    out()
                with patch.object(m, 'blob_set', writes if when == 'writing' else real):
                    for _ in range(2): self.assertEqual(m.oauth_access(self.store, record), '', when)
            m._secret_cache.clear(); self.assertNotEqual((m.blob_get('a' * 32) or {}).get('refresh'), 'FAKErefresh-2', when)
            getattr(m, '_blob_gone', set()).clear(); getattr(m, '_oauth_held', {}).clear()

    def test_a_write_that_hangs_is_not_tried_at_every_use(self):
        renewed = lambda *a, **k: (200, {}, dict(access_token='FAKEaccess-2', refresh_token='FAKErefresh-2', expires_in=3600)); self.signed_in(life=60); record = self.store.data['connectors'][0]; tried = []; clock = [0.0]; now = time.monotonic
        def hangs(ident, value): tried.append(ident); clock[0] += 20; raise RuntimeError('timed out')
        try:
            with patch.object(m, '_oauth_request', renewed), patch.object(m.time, 'monotonic', lambda: now() + clock[0]):
                with patch.object(m, 'blob_set', hangs):
                    for _ in range(3): self.assertEqual(m.oauth_access(self.store, record), 'FAKEaccess-2')
                    self.assertEqual(len(tried), 1); self.assertFalse(m.secret_hung())  # reading goes on
                    clock[0] += 31; m._secret_hang[0] = now() + clock[0] + 30; m.oauth_access(self.store, record); self.assertEqual(len(tried), 1)  # nor while reading hangs
                clock[0] += 31; self.assertEqual(m.oauth_access(self.store, record), 'FAKEaccess-2')
            m._secret_hang[0] = 0.0; m._secret_cache.clear(); self.assertEqual(m.blob_get('a' * 32)['refresh'], 'FAKErefresh-2')
        finally: m._secret_hang[0] = 0.0; m._oauth_held.clear(); getattr(m, '_held_wait', [0])[0] = 0.0

    def test_a_value_half_of_which_cannot_be_read_is_not_written_over(self):
        ident = 'a' * 32; m.blob_set(ident, dict(v=1)); old = m._secret_read(m._blob_part_id(ident, 0, 0)); m.blob_set(ident, dict(v=2)); m.secret_set(m._blob_part_id(ident, 0, 0), old)  # Zook ended before the old one was deleted
        kept = {p.name: p.read_text() for p in self.keys.iterdir()}; self.store.data['settings']['note'] = ident; self.store.save(); m.key_note(ident, 1); real = m._secret_read
        m._secret_cache.clear()
        with patch.object(m, '_secret_read', lambda x: None if x == m._blob_part_id(ident, 0, 1) else real(x)):
            self.assertIsNone(m.blob_get(ident)); self.assertTrue(m.blob_unread(ident))  # the older value is not taken for it
            with self.assertRaises(RuntimeError): m.blob_set(ident, dict(v=3))
            m.keys_settle(self.store); self.assertEqual(self.notes(), {ident: 1})
        self.assertEqual({p.name: p.read_text() for p in self.keys.iterdir()}, kept); m._secret_cache.clear(); self.assertEqual(m.blob_get(ident), dict(v=2))

    def test_a_key_from_the_form_that_cannot_be_read_starts_nothing(self):
        for key in 'cd': m.secret_set(key * 32, 'FAKEform-12345678')
        base = dict(self.old, command='/usr/bin/true', env={})
        self.store.data['connectors'] = [dict(base, id='main', name='M', secretName='API_KEY', secretId='c' * 32), dict(base, id='more', name='N', moreSecrets={'OTHER_KEY': 'd' * 32}), dict(self.web, id='head', name='H', url='https://svc.example/mcp', secretId='c' * 32)]
        self.store.data['settings']['gmail'] = dict(address='me@example.com', secretId='c' * 32); self.store.save(); before = self.disk()
        with self.locked():
            found = m.inventory_for(self.store)
            for ident in ('zook:main', 'zook:more', 'zook:head', m.GMAIL_ID):
                one = next(x for x in found['mcp'] if x['id'] == ident); self.assertTrue(one['needsKey'] and one['keyLater'], ident); self.assertFalse(one.get('needsSetup'), ident)
                self.assertEqual(found['_private']['mcp'][ident]['missingKey'], m.KEY_LATER, ident)
                with patch('subprocess.Popen', side_effect=AssertionError('started')): self.assertEqual(m.runtime_module().test_connection(ident, found)['error'], m.KEY_LATER, ident)
        self.assertEqual(self.disk(), before); m._secret_cache.clear(); found = m.inventory_for(self.store)
        for ident in ('zook:main', 'zook:more', 'zook:head', m.GMAIL_ID): self.assertNotIn('missingKey', found['_private']['mcp'][ident])

    def test_an_account_whose_key_cannot_be_read_is_not_added_again(self):
        m.secret_set('e' * 32, 'FAKEaccount-12345678'); account = dict(id='e' * 32, provider='codex', name='Work', type='key'); self.store.data['accounts'] = [account]; self.store.save()
        with self.locked():
            with self.assertRaises(RuntimeError) as seen: m.provider_env('codex', account)
            self.assertIn('稍後再試', str(seen.exception)); self.assertNotIn('重新新增', str(seen.exception)); self.assertEqual(m.account_view(account)['status'], 'unknown')
        m._secret_cache.clear(); self.assertEqual(m.account_view(account)['status'], 'logged_in'); self.assertIn('FAKEaccount-12345678', m.provider_env('codex', account).values())
        m.secret_delete('e' * 32); self.assertEqual(m.account_view(account)['status'], 'not_logged_in')
        with self.assertRaisesRegex(RuntimeError, '重新新增'): m.provider_env('codex', account)

    def test_a_mail_schedule_waits_for_the_keychain(self):
        self.signed_in(); m.secret_set('c' * 32, 'FAKEgmail-12345678'); bot = self.store.data['bots'][0]['id']; st = self.store.data['settings']
        self.store.data['schedules'] = [dict(id='s1', botId=bot, on=True, trigger='mail', content='x', mailState={'uid': 5})]
        for gmail in (None, dict(address='me@example.com', secretId='c' * 32)):
            if gmail: st['gmail'] = gmail
            self.store.save(); before = self.disk()
            with self.locked(): self.app._trigger_look('s1', time.time(), {})
            self.assertEqual(self.disk(), before)

    LINES = 'FAKEone-1234\nFAKEtwo-1234\nab'  # a key of several lines, the last one short

    def test_no_line_of_a_key_is_in_a_backup_an_export_or_the_page(self):
        key = self.LINES.replace('ab', 'FAKEend'); row = dict(id='custom-l', name='L', command='x', args='', model_args='', models=[], install='', login='', status='')
        shapes = ('x --header "Authorization: Bearer %s"', 'x --token "%s', "x --data '{\"token\": \"%s\"}'", 'cat <<END\nAuthorization: Bearer %s\nEND', 'export MY_TOKEN="%s"; echo ok')
        self.store.data['customProviders'] = [dict(row, id='custom-%d-%s' % (i, line), **{line: text % key}) for i, text in enumerate(shapes) for line in m.CUSTOM_LINES]
        self.store.data['connectors'] = [dict(self.old, id='c%d' % i, name='C%d' % i, env={}, command=text % key) for i, text in enumerate(shapes) if i != 1] + [dict(self.old, id='e%d' % i, name='E%d' % i, command='/usr/bin/true', env={name: value % key}) for i, (name, value) in enumerate((('NOTE', 'Authorization: Bearer %s'), ('NOTE', 'MY_TOKEN="%s"'), ('API_KEY', '%s')))]
        for moved in (False, True):  # those that cannot be moved whole are still written out after the move
            if moved: m.keys_move(self.store)
            self.store.save(); name = m.backup_write(self.store, 'manual', self.store.data); path = m.backup_path(self.store, name)
            for where, text in (('backup', json.dumps(m.backup_read(path), ensure_ascii=False)), ('export', json.dumps(self.req('POST', '/api/export', {})[1], ensure_ascii=False)), ('page', json.dumps(self.req('GET', '/api/state')[1], ensure_ascii=False)), ('list', json.dumps(self.req('GET', '/api/integrations')[1], ensure_ascii=False))):
                self.assertIn('customProviders' if where != 'list' else 'zook:c0', text); self.assertNotIn('FAKE', text, (where, moved))
        self.assertIn('FAKE', json.dumps(self.disk()))  # what could not be moved whole still works from the data
        code, out = self.req('PATCH', '/api/connectors/c0', dict(command=next(x for x in self.req('GET', '/api/integrations')[1]['mcp'] if x['id'] == 'zook:c0')['config']['command'])); self.assertEqual(code, 400, out); self.assertIn('FAKEend', self.store.data['connectors'][0]['command'])  # the form saves nothing over it

    def test_a_key_of_several_lines_is_taken_out_of_what_a_sign_in_prints(self):
        self.store.data['customProviders'] = [dict(id='custom-l', name='L', command=str(self.cli), args='', model_args='', models=[], install='', status='', login='')]; m._active['data'] = self.store.data
        def said(login, script, moved=True):
            self.store.data['customProviders'][0].update(login=login); m.keys_move(self.store); self.assertEqual('private' in self.store.data['customProviders'][0], moved); flow = m.LoginFlow('custom-l', [sys.executable, '-c', script]); flow.proc.wait(20); flow.reader.join(10)
            for pipe in (flow.proc.stdin, flow.proc.stdout): pipe.close()
            return flow.view()['log']
        login = 'x --token "%s"' % self.LINES; whole = repr('before\n' + self.LINES + '\nabout to end'); blob = self.LINES.split('\n')
        for script in ('print(%s)' % whole, 'import sys; sys.stdout.write(%s.replace("\\n", "\\r\\n"))' % whole, 'print("before"); print("got %s"); print("about to end")' % blob[1], 'print("before", %r); print("about to end")' % ' '.join(blob), 'print("before", repr(%r)); print("about to end")' % self.LINES):
            log = said(login, script); text = '\n'.join(log); self.assertNotIn('FAKE', text, script); self.assertNotIn('ab', text.replace('about', ''), script); self.assertIn('before', text); self.assertIn('about to end', text)  # a short line alone is ordinary text
        self.store.data['customProviders'][0].pop('private'); key = self.LINES.replace('ab', 'FAKEend-1234')
        for shape in ('x --header "Authorization: Bearer %s"', "x --data '{\"token\": \"%s\"}'", 'cat <<END\nAuthorization: Bearer %s\nEND'):  # one that cannot be moved whole: where the key ends is not known
            self.assertNotIn('FAKE', '\n'.join(said(shape % key, 'print(%r)' % ('before\n' + key + '\nabout to end'), False)), shape)
        both = m.runtime_module().Redactor({'_private': {'mcp': {'a': {'args': ['one ordinary line\nanother ordinary line']}}, 'secrets': [self.LINES]}})
        self.assertNotIn('FAKE', both.text('a tool said FAKEtwo-1234')); self.assertEqual(both.text('another ordinary line'), 'another ordinary line')

    def test_a_short_line_of_a_key_never_shows_while_the_rest_is_on_its_way(self):
        key = 'q7\nzz-1\nFAKEmid-1234\nk\nw9x'; keys = self.root / 'go'
        self.store.data['customProviders'] = [dict(id='custom-l', name='L', command=str(self.cli), args='', model_args='', models=[], install='', status='', login='x --token "%s"' % key)]; m._active['data'] = self.store.data; m.keys_move(self.store)
        for quote in ('', '"', "'"):
            for upto in range(1, 6):  # it stops after so many lines: still running, then ended with an error
                if keys.exists(): keys.unlink()
                lines = [quote + key.split('\n')[0]] + key.split('\n')[1:]; lines[-1] += quote; script = 'import os, sys, time\nprint("before\\nthe k is ordinary\\n" + %r, flush=True)\nwhile not os.path.exists(%r): time.sleep(0.02)\nsys.exit(3)' % ('\n'.join('  ' + x for x in lines[:upto]), str(keys))
                flow = m.LoginFlow('custom-l', [sys.executable, '-c', script])
                try:
                    self.wait(lambda: len(flow.lines) >= 3); time.sleep(0.1); running = flow.view()
                finally: keys.touch(); flow.proc.wait(20); flow.reader.join(10)
                self.wait(lambda: flow.view()['state'] != 'running')
                for pipe in (flow.proc.stdin, flow.proc.stdout): pipe.close()
                self.assertEqual((running['state'], flow.view()['state']), ('running', 'failed'))
                for view in (running, flow.view()): self.assertEqual(view['log'][:2], ['before', 'the k is ordinary']); self.assertEqual(set(view['log'][2:]), {'【金鑰】'}, (quote, upto))
        said = m.KeysOut([key]); [said.add(x) for x in ['got q7'] + key.split('\n')[1:-1] + ['w9x done']]; self.assertEqual(said.said, ['got 【金鑰】 done'])  # words around it on the first and the last line

    def test_moving_them_waits_for_nothing_past_its_time(self):
        self.store.data['connectors'] = [dict(self.old, id='n%d' % i, name='N%d' % i) for i in range(30)]; self.store.save(); before = copy.deepcopy([self.store.data['connectors'], self.store.data['customProviders']])
        same = lambda: self.assertEqual([self.store.data['connectors'], self.store.data['customProviders']], before)
        over = lambda: setattr(m._keys_by, 'end', time.monotonic() - 1); real_move, real_note, real_set, tried = m._key_move, m.key_note, m.blob_set, []
        def first(*a): tried.append(a); over(); return False
        with patch.object(m, '_key_move', first): m.keys_move(self.store, 5)
        self.assertEqual(len(tried), 1); self.assertEqual(len(self.notices()), 1)  # the others are not gone through
        for when in ('at the start', 'before the save'):
            held, free = threading.Event(), threading.Event()
            def hold():
                with self.store.lock: held.set(); free.wait(8)
            holder = threading.Thread(target=hold)
            def slow(ident, value): real_set(ident, value); holder.start(); held.wait(5)
            if when == 'at the start': holder.start(); held.wait(5)
            with patch.object(m, 'blob_set', slow if when == 'before the save' else real_set):
                began = time.monotonic()
                mover = threading.Thread(target=m.keys_move, args=(self.store, 1)); mover.start(); mover.join(3); took = time.monotonic() - began
            free.set(); holder.join(10); mover.join(10); self.assertLess(took, 1.7, when); same()
        self.store.data['connectors'] = before[0] = before[0][:1]; m.keys_move(self.store); self.store.data['connectors'][0]['env']['OTHER_KEY'] = 'FAKEother-12345678'; self.store.save(); before = copy.deepcopy([self.store.data['connectors'], self.store.data['customProviders']])
        def note(ident, pieces=0):
            real_note(ident, pieces)
            if ident == before[0][0]['private']: over()  # writing the note took the rest of the time
        with patch.object(m, 'key_note', note): m.keys_move(self.store, 5)
        same(); m.keys_settle(self.store); m._secret_cache.clear(); self.assertEqual(m.inventory_for(self.store)['_private']['mcp']['zook:n0']['args'][1], 'FAKEcmd-12345678'); self.assertEqual(self.notes(), {})
        m.keys_move(self.store); self.moved()

    def test_what_could_not_be_moved_is_said_within_the_time_or_at_the_next_start(self):
        """Nothing is written once the time is over, and yet a Keychain that hangs at every start does not keep it from being said."""
        real = m._lock_by; saves = []; save = self.store.save
        def late(store):  # the lock is had, but the time ran out just then
            if not self.store.data['settings'].get('keysMoveTold') and tried: m._keys_by.end = time.monotonic() - 1; return self.store.lock
            return real(store)
        tried = []
        def fails(*a): tried.append(a); return False
        with patch.object(m, '_lock_by', late), patch.object(m, '_key_move', fails), patch.object(self.store, 'save', lambda *a, **k: saves.append(a) or save(*a, **k)): m.keys_move(self.store, 5)
        self.assertEqual((saves, self.notices(), self.store.data['settings'].get('keysMoveTold')), ([], [], None))
        ends = []; told = m._keys_told
        class Clock:  # moved on by hand: the time is the real one, so what is kept for saying it is too, and a slow machine changes nothing
            on = 0
            def __getattr__(self, name): return getattr(time, name)
            def monotonic(self): return time.monotonic() + self.on
        clock = Clock()
        def hangs(*a): clock.on += max(0, m._keys_by.end - clock.monotonic()); return False  # every call takes all the time there is
        with patch.object(m, 'time', clock), patch.object(m, '_key_move', hangs), patch.object(m, '_keys_told', lambda *a: (ends.append(clock.monotonic()), told(*a))): began = clock.monotonic(); m.keys_move(self.store)
        self.assertGreater(clock.on, m.KEYS_MOVE_SECONDS / 2); self.assertLess(ends[0] - began, m.KEYS_MOVE_SECONDS); self.assertEqual(len(self.notices()), 1); self.assertTrue(self.disk()['settings']['keysMoveTold'])

    def test_a_slow_activity_line_is_the_last_write(self):
        """The activity line took the rest of the time: no save is begun, and the next save writes that it was said."""
        real, save, saves = m.log_activity, self.store.save, []
        def slow(*a, **k): real(*a, **k); m._keys_by.end = time.monotonic() - 1
        with patch.object(m, '_key_move', lambda *a: False), patch.object(m, 'log_activity', slow), patch.object(self.store, 'save', lambda *a, **k: saves.append(a) or save(*a, **k)): m.keys_move(self.store, 5)
        self.assertEqual(saves, []); self.assertEqual(len(self.notices()), 1)
        self.store.save(); self.assertTrue(self.disk()['settings']['keysMoveTold'])
        with patch.object(m, '_key_move', lambda *a: False): m.keys_move(self.store, 5)
        self.assertEqual(len(self.notices()), 1)

    def test_a_key_in_use_is_never_deleted_whatever_became_of_its_note(self):
        real, save, over = m.key_noted, self.store.save, []
        def slow(*a, **k): save(*a, **k); over.append(1); m._keys_by.end = time.monotonic() - 1  # the save ends after the time is over
        with patch.object(self.store, 'save', slow): m.keys_move(self.store, 5)
        self.assertEqual((len(over), self.notes()), (1, {}))  # its note is taken back all the same
        with patch.object(m, 'key_noted', lambda ident: None): m.keys_move(self.store)  # or it is not: Zook ended there, or the disk was full
        self.moved(); used = {x['private'] for x in self.store.data['connectors'] + self.store.data['customProviders']}; self.assertTrue(set(self.notes()) and set(self.notes()) <= used); kept, notes = self.kept(), self.notes()
        for _ in range(2):  # at the next starts
            fresh = m.Store(self.root / 'data'); m._secret_cache.clear(); m.keys_settle(fresh); self.assertEqual(self.kept(), kept); self.works(fresh)
        m._write_whole(self.root / 'data/keys-writing.json', json.dumps(notes)); m._secret_cache.clear()
        with patch.object(m, '_secret_read', lambda ident: None): m.keys_settle(m.Store(self.root / 'data'))
        self.assertEqual((self.kept(), self.notes()), (kept, notes)); [m.blob_delete(x) for x in used]; self.assertEqual(self.kept(), kept)

    def test_every_piece_is_deleted_even_when_the_first_is_gone(self):
        big = {'1': 'FAKE' + 'x' * 1500}; ident = 'a' * 32; real = m.secret_delete
        for lost_note in (False, True):
            m._blob_gone.discard(ident); before = self.kept(); m.blob_set(ident, big); pieces = m.blob_size(ident); self.assertGreater(pieces, 2); second = m._blob_part_id(ident, 1)
            with patch.object(m, 'secret_delete', lambda x: x != second and real(x)): m.blob_delete(ident)
            self.assertNotIn(m._blob_part_id(ident, 0), self.kept()); self.assertIn(second, self.kept()); self.assertGreaterEqual(self.notes()[ident], pieces)
            with patch.object(m, 'secret_delete', lambda x: x != second and real(x)): m.blob_delete(ident)
            self.assertIn(ident, self.notes())  # still not all gone
            if lost_note: m.key_noted(ident)
            m.blob_delete(ident); self.assertEqual((self.kept(), self.notes()), (before, {}))

    def test_moving_them_ends_on_time(self):
        """Over the limit by no more than ending the one call under way and one save: 0.7 of a second here."""
        self.store.data['connectors'] = [dict(self.old, id='n%d' % i, name='N%d' % i) for i in range(30)]; self.store.save(); before = copy.deepcopy(self.store.data['connectors']); items = {}
        def slow(wait):
            def answer(args, given, timeout):
                if wait >= timeout: time.sleep(timeout); raise subprocess.TimeoutExpired(args, timeout)
                time.sleep(wait)
                if args[1] == '-i': words = shlex.split(given.decode()); items[words[words.index('-a') + 1]] = words[words.index('-w') + 1]; return subprocess.CompletedProcess(args, 0, b'')
                ident = args[args.index('-a') + 1]; there = ident in items
                if args[1] == 'delete-generic-password': items.pop(ident, None)
                return subprocess.CompletedProcess(args, 0 if there else 44, items.get(ident, '').encode())
            return answer
        for wait in (0.03, 0.2, 60):
            self.store.data['connectors'] = copy.deepcopy(before); m._secret_cache.clear(); m._secret_hang[0] = 0.0; calls, how = self.security(slow(wait)); began = time.monotonic()
            with how[0], how[1], how[2]: m.keys_move(self.store, 1); took = time.monotonic() - began; self.assertLess(took, 1.7, wait)
            for i, row in enumerate(self.store.data['connectors']): self.assertTrue(row == before[i] or row['private'] and 'FAKE' not in json.dumps(row))
            self.assertIn(before[-1], self.store.data['connectors'])
            for ident in {x['private'] for x in self.store.data['connectors'] if x.get('private')}: self.assertIn(m._blob_part_id(ident, 0), items)
        self.store.data['connectors'] = copy.deepcopy(before[:1]); self.store.data['customProviders'] = []; m._secret_hang[0] = 0.0; real = m.blob_get  # the time is over right after it was read back
        def last(ident): out = real(ident); m._keys_by.end = time.monotonic() - 1; return out
        with patch.object(m, 'blob_get', last): m.keys_move(self.store, 5)
        self.assertEqual(self.store.data['connectors'], before[:1]); self.assertTrue(self.notes())  # what was written is deleted at the next start
        m.keys_settle(self.store); self.assertEqual((self.kept(), self.notes()), ([], {}))

    def test_only_an_answer_ends_the_wait_for_the_keychain(self):
        m.keys_move(self.store); m._secret_cache.clear(); asked = []; real = m._secret_read
        def read(ident): asked.append(ident); return real(ident)
        with patch.object(m, '_secret_read', read):
            try:
                m._secret_hang[0] = until = time.monotonic() + 30
                for action in ('login', 'install'): code, out = self.req('POST', '/api/accounts/custom-mine/' + action, {}); self.assertEqual(code, 409); self.assertIn('稍後再試', out['error'])
                with self.assertRaisesRegex(RuntimeError, '稍後再試'): m.P.command_args(m.P.spec(self.store.data, 'custom-mine'), 'f', 'hi', '')
                with self.assertRaisesRegex(RuntimeError, '稍後再試'): m.blob_set('a' * 32, {'1': 'x'})
                with self.assertRaisesRegex(RuntimeError, '稍後再試'): m.oauth_begin(self.app, dict(self.web, url='https://svc.example/mcp', env={}))
                with self.assertRaisesRegex(ValueError, '稍後再試'): m.google_begin(self.app, 'client-12345678', 'secret-12345678', False)
                self.assertEqual((asked, m._secret_hang[0]), ([], until))
                m.secret_set('b' * 32, 'FAKEnew-12345678'); self.assertFalse(m.secret_hung())  # written and read back: it answers again
                m._secret_hang[0] = 0.0; self.works_custom(); self.assertTrue(asked)
            finally: m._secret_hang[0] = 0.0

    def test_a_backup_and_a_restore(self):
        m.keys_move(self.store); name = m.backup_write(self.store, 'manual', self.store.data); self.assertNotIn('FAKE', json.dumps(m.backup_read(m.backup_path(self.store, name))))
        self.assertEqual(self.req('POST', '/api/backups/%s/restore' % name, {})[0], 200); self.works(); self.moved()


if __name__ == '__main__': unittest.main()
