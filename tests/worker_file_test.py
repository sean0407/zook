# -*- coding: utf-8 -*-
"""A reply's tool token reaches its CLI in a file only this user can read. The CLI's environment and command line hold where the
file is, never the token, and the file goes when the CLI has ended. The same for every CLI, under a runner or not. Fake CLIs only."""
import http.client, importlib.util, json, os, stat, subprocess, sys, tempfile, threading, time, types, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
sys.path.insert(0, str(ROOT / 'backend'))
import zook_gate  # noqa: E402

BINS = {'codex': 'codex', 'claude': 'claude', 'grok': 'grok', 'antigravity': 'agy', 'cursor': 'cursor-agent', 'gemini': 'gemini'}
FAKE = r'''#!/usr/bin/env python3
import json, os, stat, sys, uuid
a = sys.argv[1:]; here = os.path.dirname(sys.argv[0]); name = os.path.basename(sys.argv[0])
if 'auth' in a: print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai'})); sys.exit(0)
if a and a[0] == 'status': print('Logged in as someone@example.com'); sys.exit(0)
if '--help' in a or a in (['--version'], ['models']) or a[:2] == ['-p', '/usage']: print('ok'); sys.exit(0)
if name not in ('grok', 'gemini'): sys.stdin.readline() if name == 'agy' else sys.stdin.read()
path = os.environ.get('ZOOK_WORKER_FILE', ''); held = open(path).read() if path else ''
seen = dict(env=dict(os.environ), args=a, path=path, held=held, mode=stat.S_IMODE(os.stat(path).st_mode) if path else 0, cwd=os.getcwd())
with open(os.path.join(here, name + '.tmp'), 'w') as f: json.dump(seen, f)
os.replace(os.path.join(here, name + '.tmp'), os.path.join(here, name + '.seen'))
if name == 'codex': print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'ok'}}))
elif name == 'grok': print(json.dumps({'type': 'text', 'data': 'ok'})); print(json.dumps({'type': 'end', 'stopReason': 'end_turn', 'usage': {'input_tokens': 1, 'output_tokens': 1}}))
elif name == 'agy': print(json.dumps(dict(event='result', result=dict(status='SUCCESS', response='ok', usage=dict(input_tokens=1, output_tokens=1)))))
elif name == 'gemini': print('ok')
else: print(json.dumps({'type': 'result', 'subtype': 'success', 'result': 'ok', 'is_error': False, 'session_id': str(uuid.uuid4()), 'usage': {}}))
'''


class EveryCliTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve()
        for name in ('assets', 'bin', 'home', 'secrets'): (self.root / name).mkdir()
        (self.root / 'assets/index.html').write_text('x')
        for name in BINS.values(): (self.root / 'bin' / name).write_text(FAKE); (self.root / 'bin' / name).chmod(0o755)
        env = dict(os.environ, HOME=str(self.root / 'home'), PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_CLI_DIRS=str(self.root / 'bin'), ZOOK_SKIP_UPDATE_CHECK='1',
                   ZOOK_NO_INTRO='1', ZOOK_SCHEDULE_TICK='1', ZOOK_SHELL_ENV='0', ZOOK_SECRETS_DIR=str(self.root / 'secrets'), ZOOK_CLAUDE_MANAGED_DIR=str(self.root / 'policy'), ZOOK_CLAUDE_MDM='[]')
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(timeout=15); self.proc.stdout.close(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); data = resp.read(); conn.close(); return resp.status, json.loads(data)

    def check_all(self):
        for provider, name in BINS.items():
            with self.subTest(provider=provider):
                seen_file = self.root / 'bin' / (name + '.seen')
                if seen_file.exists(): seen_file.unlink()
                status, bot = self.req('POST', '/api/bots', {'name': provider + str(time.time()), 'provider': provider}); self.assertIn(status, (200, 201), bot)
                status, sent = self.req('POST', '/api/chat', {'botId': bot['id'], 'content': 'hi'}); self.assertEqual(status, 202, sent)
                end = time.time() + 40
                while time.time() < end and (not seen_file.exists() or self.req('GET', '/api/jobs/' + sent['jobId'])[1]['status'] == 'running'): time.sleep(0.1)
                seen = json.loads(seen_file.read_text())
                self.assertNotIn('ZOOK_WORKER_TOKEN', seen['env'])
                self.assertTrue(seen['path']); self.assertGreaterEqual(len(seen['held']), 32)
                self.assertNotIn(seen['held'], json.dumps([seen['env'], seen['args']]))
                self.assertEqual(seen['mode'], 0o600)
                end = time.time() + 30
                while time.time() < end and os.path.exists(seen['path']): time.sleep(0.1)
                self.assertFalse(os.path.exists(seen['path']))

    def test_under_a_runner(self): self.check_all()

    def test_started_by_zook_itself(self):
        self.assertEqual(self.req('PATCH', '/api/settings', {'backgroundRuns': False})[0], 200)
        self.check_all()


class PlaceTest(unittest.TestCase):
    """Where the file goes, and when it is taken away."""
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('zook_worker_file', SERVER); cls.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(cls.m)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve(); (self.root / 'runs').mkdir(mode=0o700)
        self.app = types.SimpleNamespace(store=types.SimpleNamespace(dir=self.root, lock=threading.RLock()))
        self.env = dict(A='1', ZOOK_WORKER_URL='http://127.0.0.1:1/api/worker/x', ZOOK_WORKER_TOKEN='t' * 40)

    def tearDown(self): self.temp.cleanup()

    def test_a_grok_held_to_its_folder_finds_it_there(self):
        # Its strict sandbox reads nothing of Zook's data: next to the tool program Zook puts in the same folder.
        (self.root / 'ws/.grok').mkdir(parents=True)
        env, path = self.m.worker_handed(self.app.store, self.env, ['grok', '--sandbox', 'strict'], self.root / 'ws', 'grok')
        self.assertEqual(path.parent, self.root / 'ws/.grok'); self.assertEqual(path.read_text(), 't' * 40); self.assertEqual(env['ZOOK_WORKER_FILE'], str(path))
        env, path = self.m.worker_handed(self.app.store, self.env, ['grok', '--permission-mode', 'bypassPermissions'], self.root / 'ws', 'grok')
        self.assertEqual(path.parent, self.root / 'runs')

    def test_a_cli_without_tools_gets_no_file(self):
        env, path = self.m.worker_handed(self.app.store, {'A': '1'}, ['x'], self.root, 'generic')
        self.assertEqual((env, path), ({'A': '1'}, None))

    def test_it_stays_while_the_cli_runs_and_goes_after(self):
        proc = self.m.worker_popen(self.app, ['/bin/sleep', '30'], self.root, self.env, False, 'codex')
        try:
            path, = (self.root / 'runs').glob('*.key')
            self.m.worker_sweep(self.app); self.assertTrue(path.exists())
        finally: proc.kill(); proc.wait(); proc.stdout.close(); proc.stderr.close()
        self.m.worker_sweep(self.app); self.assertFalse(path.exists())

    def test_one_left_by_an_earlier_zook_goes(self):
        left = self.root / 'runs' / ('a' * 32 + '.key'); left.write_text('x'); other = self.root / 'runs/note.key'; other.write_text('x')
        self.m.worker_sweep(self.app); self.assertFalse(left.exists()); self.assertTrue(other.exists())

    def test_nothing_is_left_when_the_cli_cannot_start(self):
        with self.assertRaises(OSError): self.m.worker_popen(self.app, [str(self.root / 'missing')], self.root, self.env, False, 'codex')
        self.assertEqual(list((self.root / 'runs').iterdir()), [])


class ReadersTest(unittest.TestCase):
    def test_a_command_that_reads_the_file_is_asked(self):
        for path in ('/x/runs/%s.key' % ('a' * 32), '/x/runs/%s/worker.key' % ('a' * 32)):
            self.assertEqual(zook_gate.command_boundary('cat ' + path)[0], 'secret'); self.assertEqual(zook_gate.boundary('Read', {'file_path': path})[0], 'secret')
        self.assertIsNotNone(zook_gate.command_boundary('cat "$ZOOK_WORKER_FILE"'))

    def test_the_file_counts_before_the_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'k'; path.write_text('from-file\n')
            spec = importlib.util.spec_from_file_location('adapter_for_file', ROOT / 'backend/tool_server.py'); adapter = importlib.util.module_from_spec(spec); spec.loader.exec_module(adapter)
            for read in (adapter.worker_token, zook_gate.worker_token):
                with mock.patch.dict(os.environ, {'ZOOK_WORKER_FILE': str(path), 'ZOOK_WORKER_TOKEN': 'from-env'}): self.assertEqual(read(), 'from-file')
                with mock.patch.dict(os.environ, {'ZOOK_WORKER_FILE': str(path) + '-gone', 'ZOOK_WORKER_TOKEN': 'from-env'}): self.assertEqual(read(), '')  # no guessing
                with mock.patch.dict(os.environ, {'ZOOK_WORKER_TOKEN': 'from-env'}): self.assertEqual(read(), 'from-env')  # a reply started before an update


if __name__ == '__main__': unittest.main()
