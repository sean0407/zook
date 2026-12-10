# -*- coding: utf-8 -*-
"""#425: each backup runs on the model chosen for it. A Claude backup with none chosen runs Sonnet, never Claude's own default;
the reply's note and 備用模型's next try name that model; a backup put back keeps it."""
import http.client, importlib.util, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
CODEX = '''#!/usr/bin/env python3
import sys
sys.stdin.read(); sys.stderr.write('You have hit your usage limit.\\n'); sys.exit(1)
'''
CLAUDE = '''#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:3] == ['auth', 'status']: print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai'})); sys.exit(0)
sys.stdin.read()
args = sys.argv[1:]
if args[:1] in (['--version'], ['--help']): sys.exit(0)  # asked when Zook looks the CLI over, not a reply
with open(os.path.join(os.path.dirname(__file__), 'models.log'), 'a') as f: f.write((args[args.index('--model') + 1] if '--model' in args else '-') + '\\n')
print(json.dumps({'type': 'result', 'result': 'claude says hi', 'is_error': False}))
'''


class BackupModelTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        for name, body in (('codex', CODEX), ('claude', CLAUDE)):
            cli = self.root / 'bin' / name; cli.write_text(body); cli.chmod(0o755)
        env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1')
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']
        self.bot = self.req('POST', '/api/bots', {'name': 'Tester', 'provider': 'codex'})[1]

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(timeout=5)
        self.proc.stdout.close(); self.proc.stderr.close(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=10)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def ask(self):
        self.assertEqual(self.req('POST', '/api/chat', {'botId': self.bot['id'], 'content': 'hello'})[0], 202)
        end = time.time() + 20
        while time.time() < end:
            bot = next(b for b in self.req('GET', '/api/state')[1]['bots'] if b['id'] == self.bot['id'])
            if bot['messages'][-1].get('status') != 'running' and bot['messages'][-1].get('note'): return bot
            time.sleep(0.2)
        self.fail('no reply')

    def models(self): return (self.root / 'bin/models.log').read_text().split()

    def test_claude_backup_runs_sonnet_unless_another_model_is_chosen(self):
        self.req('PATCH', '/api/settings', {'fallbacks': ['claude']})  # old data: a backup list with no models
        bot = self.ask()
        self.assertEqual(self.models(), ['sonnet'])
        self.assertIn('這次改用 Claude · sonnet', bot['messages'][-1]['note'])
        self.assertEqual(bot['nextBackup'], 'Claude · sonnet')
        self.assertEqual(self.req('PATCH', '/api/settings', {'fallbackModels': {'claude': 'opus'}})[0], 200)
        bot = self.ask()
        self.assertEqual(self.models(), ['sonnet', 'opus'])
        self.assertIn('改用 Claude · opus', bot['messages'][-1]['note']); self.assertEqual(bot['nextBackup'], 'Claude · opus')

    def test_claude_backup_is_sonnet_even_when_the_default_model_is_claude_opus(self):
        self.req('PATCH', '/api/settings', {'provider': 'claude', 'model': 'opus', 'fallbacks': ['claude']})  # the Bot itself is on Codex
        bot = self.ask()
        self.assertEqual(self.models(), ['sonnet']); self.assertEqual(bot['nextBackup'], 'Claude · sonnet')

    def test_a_bots_own_list_has_its_own_models(self):
        self.req('PATCH', '/api/settings', {'fallbacks': ['claude'], 'fallbackModels': {'claude': 'opus'}})
        self.assertEqual(self.req('PATCH', '/api/bots/' + self.bot['id'], {'fallbacks': ['claude'], 'fallbackModels': {'claude': 'haiku'}})[0], 200)
        self.assertEqual(self.ask()['nextBackup'], 'Claude · haiku'); self.assertEqual(self.models(), ['haiku'])
        self.assertEqual(self.req('PATCH', '/api/bots/' + self.bot['id'], {'fallbackModels': {'claude': 'bad model;'}})[0], 400)
        self.assertEqual(self.req('PATCH', '/api/settings', {'fallbackModels': {'nope': 'x'}})[0], 400)


class BackupModelRestoreTest(unittest.TestCase):
    def test_a_copy_put_back_keeps_the_models(self):
        spec = importlib.util.spec_from_file_location('zook_server_for_backup_model', SERVER)
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        bot = dict(id='b1', name='寫手', provider='codex', fallbacks=['claude'], fallbackModels={'claude': 'opus'})
        new = dict(settings=dict(provider='codex', fallbacks=['claude'], fallbackModels={'claude': 'haiku'}), bots=[bot])
        m.restore_keep_access(dict(settings={'provider': 'codex'}, bots=[dict(bot)]), new)
        self.assertEqual((new['settings']['fallbackModels'], new['bots'][0]['fallbackModels']), ({'claude': 'haiku'}, {'claude': 'opus'}))
        # read field by field: only a backup in the same list, with a model name Zook accepts
        odd = dict(id='b2', name='乙', provider='codex', fallbacks=['claude'], fallbackModels={'claude': '--dangerous', 'grok': 'grok-4', 'x' * 300: 'a'})
        new = dict(settings=dict(provider='codex', fallbacks=['claude'], fallbackModels=['claude']), bots=[odd])
        m.restore_keep_access(dict(settings={'provider': 'codex'}, bots=[dict(odd)]), new)
        self.assertNotIn('fallbackModels', new['settings']); self.assertNotIn('fallbackModels', new['bots'][0])
        kept = dict(fallbacks=['claude', 'grok'], fallbackModels={'claude': 'opus', 'grok': 7}); m.clean_fallback_models(kept)
        self.assertEqual(kept['fallbackModels'], {'claude': 'opus'})

    def test_a_stalled_part_names_the_backups_model(self):
        spec = importlib.util.spec_from_file_location('zook_server_for_backup_model_stall', SERVER)
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        said = []
        m._stall_note = lambda store, job, text: said.append(text)
        m.stall_switch(None, dict(status='running', stallSwitch=dict(minutes=5)), 'claude', '', 'sonnet')
        self.assertIn('改用 Claude · sonnet 重做', said[0])


if __name__ == '__main__':
    unittest.main()
