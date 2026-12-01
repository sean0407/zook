# -*- coding: utf-8 -*-
"""自動配 (#359): a Bot made on 自動配 is matched once and keeps that model; Zook never picks one for a message."""
import http.client, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
CLI = '''#!/usr/bin/env python3
import json, os, sys
name = os.path.basename(sys.argv[0])
if 'auth' in sys.argv: print(json.dumps({'loggedIn': True, 'authMethod': os.environ.get('CLAUDE_METHOD', 'claude.ai')})); sys.exit(0)
if '--help' in sys.argv or '--version' in sys.argv: sys.exit(0)  # Zook asking what this CLI can do
if 'login' in sys.argv: print('Logged in using ChatGPT'); sys.exit(0)
if set(sys.argv) & {'models', '--version', '--help', 'app-server'}: print('Logged in'); sys.exit(0)
sys.stdin.read()
open(os.environ['AUTO_LOG'], 'a').write(name + '\\n')
if name == 'claude': print(json.dumps({'type': 'result', 'result': 'from ' + name, 'is_error': False}))
else: print('from ' + name)
'''


class AutoModelTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); self.log = self.root / 'used.log'
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        for name in ('codex', 'claude'):
            cli = self.root / 'bin' / name; cli.write_text(CLI); cli.chmod(0o755)
        # #387: this Mac's own sign-ins stay out (their files change whenever a real CLI refreshes, and then a check is asked again or not trusted).
        (self.root / 'home').mkdir(); self.env = {k: v for k, v in os.environ.items() if k not in ('CODEX_HOME', 'CLAUDE_CONFIG_DIR')}
        self.env.update(HOME=str(self.root / 'home'), PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_CLI_DIRS=str(self.root / 'bin'), ZOOK_SHELL_ENV='0',
                        ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', AUTO_LOG=str(self.log))
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=self.env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']
        self.bot = self.req('POST', '/api/bots', {'name': 'Auto', 'provider': 'auto', 'model': 'x'})[1]  # the sign-ins are checked first, once
        self.ready()

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close(); self.temp.cleanup()

    def ready(self):
        for _ in range(100):
            if len(self.req('GET', '/api/state')[1].get('autoStatus') or {}) >= 2: return
            time.sleep(.1)
        self.fail('sign-in status never arrived')

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def send(self, text):
        status, job = self.req('POST', '/api/chat', {'botId': self.bot['id'], 'content': text})
        self.assertLess(status, 300, job)
        for _ in range(100):
            bot = next(b for b in self.req('GET', '/api/state')[1]['bots'] if b['id'] == self.bot['id'])
            if bot['messages'][-1].get('status') != 'running': return bot['messages'][-1]
            time.sleep(.1)
        self.fail('reply did not finish')

    def quota(self, provider, used):
        path = self.root / 'data/swarmr.json'
        self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close()
        data = json.loads(path.read_text()); data['quota'] = {provider: {'windows': [{'label': '5 小時', 'usedPercent': used, 'resetsAt': time.time() + 3600}], 'updatedAt': '2026-11-18T00:00:00+00:00'}}
        path.write_text(json.dumps(data))
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=self.env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']
        self.ready()

    def test_auto_is_matched_once_and_every_message_uses_that_model(self):  # #359: no pick per message
        self.assertEqual((self.bot['provider'], self.bot['account']), ('claude', '')); self.assertTrue(self.bot['autoAssigned'])
        reply = self.send('幫我修這段 python 的 bug')
        self.assertNotIn('auto', reply); self.assertNotIn('note', reply)
        self.send('請分析這兩個方案的優缺點')
        self.assertEqual(self.log.read_text().split(), ['claude', 'claude'])

    def test_a_used_up_model_never_moves_to_a_model_zook_picks(self):  # nothing in the backup list: no other CLI, no other account
        self.quota('claude', 100)
        self.send('寫一個 python 函式')
        self.assertNotIn('codex', self.log.read_text().split() if self.log.exists() else [])

    def test_the_backup_list_the_user_set_is_still_used(self):
        self.quota('claude', 100)
        self.req('PATCH', '/api/settings', {'fallbacks': ['codex']})
        reply = self.send('寫一個 python 函式')
        self.assertEqual(self.log.read_text().split(), ['codex']); self.assertIn('這次改用 Codex', reply.get('note', ''))

    def test_named_redo_uses_the_model_named(self):
        self.send('寫 python')
        status, job = self.req('POST', '/api/chat/redo', {'botId': self.bot['id'], 'mode': 'again', 'provider': 'codex'})
        self.assertEqual(status, 202)
        for _ in range(100):
            found = next(j for j in self.req('GET', '/api/state')[1]['jobs'] if j['id'] == job['jobId'])
            if found['status'] != 'running': break
            time.sleep(.1)
        self.assertEqual(self.log.read_text().split(), ['claude', 'codex']); self.assertNotIn('autoChain', found)

    def test_settings_reject_unknown_models_and_auto_as_default(self):
        self.assertEqual(self.req('PATCH', '/api/settings', {'autoModels': ['nope'], 'autoAccounts': {'x': True}})[0], 200)  # old 自動選用 values: ignored (#359)
        self.assertNotIn('autoModels', self.req('GET', '/api/state')[1]['settings'])
        self.assertEqual(self.req('PATCH', '/api/settings', {'provider': 'auto'})[0], 400)

    def test_named_model_bot_is_unchanged(self):
        bot = self.req('POST', '/api/bots', {'name': 'Fixed', 'provider': 'claude'})[1]
        self.req('POST', '/api/chat', {'botId': bot['id'], 'content': '寫 python'})
        for _ in range(100):
            if self.log.exists(): break
            time.sleep(.1)
        self.assertEqual(self.log.read_text().split(), ['claude'])


if __name__ == '__main__': unittest.main()
