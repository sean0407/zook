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
        self.cli = self.root / 'my-cli'; self.cli.write_text(CLI); self.cli.chmod(0o755); m._secret_cache.clear(); getattr(m, '_secret_hang', [0])[0] = 0.0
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

    def test_a_backup_and_a_restore(self):
        m.keys_move(self.store); name = m.backup_write(self.store, 'manual', self.store.data); self.assertNotIn('FAKE', json.dumps(m.backup_read(m.backup_path(self.store, name))))
        self.assertEqual(self.req('POST', '/api/backups/%s/restore' % name, {})[0], 200); self.works(); self.moved()


if __name__ == '__main__': unittest.main()
