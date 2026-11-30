# -*- coding: utf-8 -*-
"""#358 (使用者 2026-11-27，合規): an account that runs out is never replaced by another account of the same CLI; only the backup list
the user set (other CLIs) is used. The usage page has no 自動選用 switch any more (#359)."""
import http.client, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
CLI = '''#!/usr/bin/env python3
import json, os, sys
name = os.path.basename(sys.argv[0])
if 'auth' in sys.argv: print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai'})); sys.exit(0)
if '--help' in sys.argv or '--version' in sys.argv: sys.exit(0)
if 'login' in sys.argv: print('Logged in using an API key' if os.path.exists(os.path.join(os.environ.get('CODEX_HOME', '/nonexistent'), 'apikey')) else 'Logged in using ChatGPT'); sys.exit(0)
if set(sys.argv) & {'models', 'app-server'}: print('Logged in'); sys.exit(0)
sys.stdin.read()
home = os.environ.get('CODEX_HOME', '')
switch = os.environ.get('AUTO_SWITCH', '')
if name == 'codex' and not home and switch and os.path.exists(switch):  # #132: while it answers, the other account is signed in with a key
    open(os.path.join(open(switch).read(), 'apikey'), 'w').close(); sys.stderr.write('You have hit your usage limit.\\n'); sys.exit(1)
open(os.environ['AUTO_LOG'], 'a').write(name + ' ' + (os.path.basename(home) if home else '-') + '\\n')
if name == 'claude': print(json.dumps({'type': 'result', 'result': 'from ' + name, 'is_error': False}))
else: print('from ' + name)
'''
EXTRA = 'a' * 32
KEY = 'b' * 32


class AutoAccountTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); self.log = self.root / 'used.log'
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        for name in ('codex', 'claude'):
            cli = self.root / 'bin' / name; cli.write_text(CLI); cli.chmod(0o755)
        self.start()
        self.bot = self.req('POST', '/api/bots', {'name': 'Fixed', 'provider': 'codex'})[1]

    def tearDown(self):
        self.stop(); self.temp.cleanup()

    def start(self):
        env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', AUTO_LOG=str(self.log), AUTO_SWITCH=str(self.root / 'switch'), ZOOK_SECRETS_DIR=str(self.root / 'secrets'))
        env.pop('CODEX_HOME', None)
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def stop(self):
        self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close()

    def restart(self, change):
        self.stop()
        path = self.root / 'data/swarmr.json'; data = json.loads(path.read_text()); change(data); path.write_text(json.dumps(data))
        self.start()

    def with_accounts(self, codex_used=0, key=False, switches=None, extra_used=5):
        def change(data):
            data['accounts'] = [dict(id=EXTRA, provider='codex', name='Waifdance', type='login')] + ([dict(id=KEY, provider='codex', name='API', type='key')] if key else [])
            window = lambda used: {'windows': [{'label': '5 小時', 'usedPercent': used, 'resetsAt': time.time() + 3600}], 'updatedAt': '2026-11-21T00:00:00+00:00'}
            data['quota'] = {'codex': window(codex_used), 'codex@' + EXTRA: window(extra_used)}
            data.pop('autoStatus', None)
            if switches is not None: data['settings']['autoAccounts'] = switches
        self.restart(change)
        self.req('GET', '/api/quota')  # the usage page reads every sign-in
        for _ in range(150):
            if 'codex@' + EXTRA in (self.req('GET', '/api/state')[1].get('autoStatus') or {}): return
            time.sleep(.1)
        self.fail('the extra account never got a sign-in status')

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=60)  # the usage page asks each fake CLI in turn; slow when the whole suite runs
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def send(self, text):
        status, job = self.req('POST', '/api/chat', {'botId': self.bot['id'], 'content': text})
        self.assertLess(status, 300, job)
        for _ in range(150):
            state = self.req('GET', '/api/state')[1]
            bot = next(b for b in state['bots'] if b['id'] == self.bot['id'])
            if bot['messages'][-1].get('status') != 'running': return bot['messages'][-1], next(j for j in state['jobs'] if j['id'] == job['jobId'])
            time.sleep(.1)
        self.fail('reply did not finish')

    def set_bot(self, **fields):
        def change(data): next(b for b in data['bots'] if b['id'] == self.bot['id']).update(fields)
        self.restart(change)
        self.req('GET', '/api/quota')  # the usage page reads every sign-in
        for _ in range(150):
            if 'codex@' + EXTRA in (self.req('GET', '/api/state')[1].get('autoStatus') or {}): return
            time.sleep(.1)

    def test_a_used_up_default_account_never_moves_to_the_other_account(self):
        self.with_accounts(codex_used=100, switches={EXTRA: True})  # an old 自動選用 switch left on: ignored
        reply, job = self.send('幫我修這段 python 的 bug')
        self.assertEqual(self.log.read_text().split(), ['codex', '-'])  # its own account only; it says it is used up
        self.assertNotIn('autoChain', job); self.assertNotIn('auto', reply)

    def test_a_used_up_extra_account_never_moves_to_the_default_one(self):
        self.with_accounts(extra_used=100)
        self.set_bot(account=EXTRA)
        self.send('幫我修這段 python 的 bug')
        self.assertEqual(self.log.read_text().split(), ['codex', EXTRA])

    def test_the_backup_list_takes_another_cli_not_another_account(self):
        self.with_accounts(codex_used=100)
        self.set_bot(fallbacks=['claude'])
        reply, job = self.send('幫我修這段 python 的 bug')
        self.assertEqual(self.log.read_text().split(), ['claude', '-']); self.assertIn('這次改用 Claude', reply.get('note', ''))

    def test_usage_page_has_no_switch(self):
        self.with_accounts()
        codex = next(p for p in self.req('GET', '/api/quota')[1]['providers'] if p['id'] == 'codex')
        extra = next(a for a in codex['profiles'] if a['id'] == EXTRA)
        self.assertNotIn('autoOn', codex); self.assertNotIn('autoOn', extra); self.assertFalse(extra['autoBilled'])
        self.assertEqual(self.req('PATCH', '/api/settings', {'autoAccounts': {EXTRA: False, 'c' * 32: 'yes'}})[0], 200)  # old values: ignored, never an error


if __name__ == '__main__': unittest.main()

