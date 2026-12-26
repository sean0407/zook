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

    def check_all(self, hosted):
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
                self.assertEqual(os.path.basename(seen['path']) == 'worker.key', hosted)  # in its runner's own folder, or not under one at all
                end = time.time() + 30
                while time.time() < end and os.path.exists(seen['path']): time.sleep(0.1)
                self.assertFalse(os.path.exists(seen['path']))

    def test_under_a_runner(self): self.check_all(True)

    def test_started_by_zook_itself(self):
        self.assertEqual(self.req('PATCH', '/api/settings', {'backgroundRuns': False})[0], 200)
        self.check_all(False)


class PlaceTest(unittest.TestCase):
    """Where the file goes, and when it is taken away."""
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('zook_worker_file', SERVER); cls.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(cls.m)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve(); (self.root / 'runs').mkdir(mode=0o700)
        self.app = types.SimpleNamespace(store=types.SimpleNamespace(dir=self.root, lock=threading.RLock(), data={'jobs': []}))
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

    def test_two_replies_have_a_file_each_and_one_ending_leaves_the_other(self):
        first = self.m.worker_popen(self.app, ['/bin/sleep', '30'], self.root, self.env, False, 'codex')
        second = self.m.worker_popen(self.app, ['/bin/sleep', '30'], self.root, dict(self.env, ZOOK_WORKER_TOKEN='u' * 40), False, 'codex')
        try:
            held = {p.read_text(): p for p in (self.root / 'runs').iterdir()}; self.assertEqual(set(held), {'t' * 40, 'u' * 40})
            first.kill(); first.wait(); self.m.bg_sweep(self.app)
            self.assertFalse(held['t' * 40].exists()); self.assertTrue(held['u' * 40].exists())
        finally:
            for proc in (first, second): proc.kill(); proc.wait(); proc.stdout.close(); proc.stderr.close()

    LEFT = '.zook-worker-%s.key' % ('a' * 32)

    def test_one_left_by_an_earlier_zook_goes(self):
        runs = self.root / 'runs'; (runs / self.LEFT).write_text('x')
        for name in ('note.key', 'b' * 32 + '.key'): (runs / name).write_text('x')  # not named as Zook names its own
        (runs / self.LEFT.replace('a', 'c')).mkdir(); (runs / self.LEFT.replace('a', 'd')).symlink_to(runs / 'note.key')  # not a file of Zook's
        kept = sorted(p.name for p in runs.iterdir() if p.name != self.LEFT)
        self.m.bg_sweep(self.app); self.assertEqual(sorted(p.name for p in runs.iterdir()), kept)

    def test_only_zooks_own_private_folder_is_tidied(self):
        other = self.root / 'other'; other.mkdir(mode=0o700); names = [self.LEFT, 'b' * 32 + '.key']
        for name in names: (other / name).write_text('x')
        (self.root / 'runs').rmdir(); (self.root / 'runs').symlink_to(other)
        self.m.bg_sweep(self.app); self.assertEqual(sorted(p.name for p in other.iterdir()), sorted(names))
        (self.root / 'runs').unlink(); other.rename(self.root / 'runs'); (self.root / 'runs').chmod(0o755)
        self.m.bg_sweep(self.app); self.assertEqual(sorted(p.name for p in (self.root / 'runs').iterdir()), sorted(names))

    def test_a_folder_put_in_its_place_meanwhile_is_not_tidied(self):
        other = self.root / 'other'; other.mkdir(mode=0o700); (other / self.LEFT).write_text('x'); (self.root / 'runs' / self.LEFT).write_text('x')
        real = self.m._bg_sweep_in
        def swapped(*a):
            (self.root / 'runs').rename(self.root / 'before'); (self.root / 'runs').symlink_to(other); return real(*a)
        with mock.patch.object(self.m, '_bg_sweep_in', swapped): self.m.bg_sweep(self.app)
        self.assertTrue((other / self.LEFT).exists()); self.assertFalse((self.root / 'before' / self.LEFT).exists())

    def test_no_file_is_made_through_a_link(self):
        other = self.root / 'other'; other.mkdir(); (self.root / 'runs').rmdir(); (self.root / 'runs').symlink_to(other)
        with self.assertRaises(RuntimeError): self.m.worker_handed(self.app.store, self.env, ['x'], self.root, 'codex')
        (self.root / 'ws').mkdir(); (self.root / 'ws/.grok').symlink_to(other)
        with self.assertRaises(RuntimeError): self.m.worker_handed(self.app.store, self.env, ['grok', '--sandbox', 'strict'], self.root / 'ws', 'grok')
        self.assertEqual(list(other.iterdir()), [])

    def test_nothing_is_left_when_the_cli_cannot_start(self):
        with self.assertRaises(OSError): self.m.worker_popen(self.app, [str(self.root / 'missing')], self.root, self.env, False, 'codex')
        self.assertEqual(list((self.root / 'runs').iterdir()), [])


class RunnerTest(unittest.TestCase):
    """The runner takes its CLI's file away itself, so it goes while Zook is closed too."""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve(); (self.root / 'run').mkdir(); (self.root / 'ws/.grok').mkdir(parents=True)

    def tearDown(self): self.temp.cleanup()

    def run_one(self, args, path, held='t' * 40, stop=False):
        path.write_text(held)
        cfg = dict(dir=str(self.root / 'run'), args=args, cwd=str(self.root), env={'PATH': '/usr/bin:/bin', 'ZOOK_WORKER_FILE': str(path)}, key='k' * 40, token='t' * 40)
        proc = subprocess.Popen([sys.executable, '-I', str(ROOT / 'backend/runner.py'), str(self.root / 'run')], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            proc.stdin.write(json.dumps(cfg).encode() + b'\n'); proc.stdin.flush()
            if stop:
                end = time.time() + 20
                while time.time() < end and not (self.root / 'run/info').exists(): time.sleep(0.05)
                self.assertTrue(path.exists())  # there for as long as the CLI runs
                proc.terminate()
            proc.wait(timeout=30)
        finally:
            if proc.poll() is None: proc.terminate(); proc.wait(timeout=15)
            proc.stdin.close()
        return json.loads((self.root / 'run/exit').read_text())

    def test_it_goes_however_the_cli_ended(self):
        for path in (self.root / 'run/worker.key', self.root / 'ws/.grok' / PlaceTest.LEFT):
            for args, stop, code in ((['/usr/bin/true'], False, 0), (['/bin/sleep', '60'], True, -15), ([str(self.root / 'missing')], False, 127)):
                with self.subTest(path=path.name, args=args):
                    self.assertEqual(self.run_one(args, path, stop=stop)['code'], code); self.assertFalse(path.exists())
                    for left in (self.root / 'run').iterdir(): left.unlink()

    def test_a_file_that_does_not_hold_its_token_stays(self):
        path = self.root / 'run/worker.key'; self.run_one(['/usr/bin/true'], path, held='another'); self.assertEqual(path.read_text(), 'another')


class ReadersTest(unittest.TestCase):
    def test_a_file_in_groks_folder_is_asked_by_every_way_of_reading(self):
        import runtime
        PlaceTest.setUpClass(); m = PlaceTest.m
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp).resolve() / 'ws'; (ws / '.grok').mkdir(parents=True); asked = []
            store = types.SimpleNamespace(dir=ws.parent)
            session = runtime.RuntimeSession([], ['builtin:workspace'], False, ws, lambda *a, **k: asked.append(a) or False, lambda *a, **k: None, inventory={'skills': [], 'mcp': [], '_private': {}}, permission_mode='auto')
            try:
                paths = [m.worker_handed(store, {'ZOOK_WORKER_TOKEN': c * 40}, ['grok', '--sandbox', 'strict'], ws, 'grok')[1] for c in 'tu']  # two replies at once
                self.assertNotEqual(*paths)
                for path in paths:
                    given = str(path.relative_to(ws)); asked.clear()
                    self.assertEqual(session.classify('zook_workspace_read', {'path': given}), 'danger')
                    try: result = json.dumps(session.call('zook_workspace_read', {'path': given}))
                    except RuntimeError as exc: result = str(exc)
                    self.assertEqual(len(asked), 1); self.assertNotIn(path.read_text(), result)  # refused on the card: not read
                    self.assertEqual(zook_gate.boundary('Read', {'file_path': str(path)})[0], 'secret')
                    self.assertEqual(zook_gate.command_boundary('cat ' + str(path))[0], 'secret')
            finally: session.close()

    def test_without_a_usable_file_nothing_is_allowed(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, data, mode in (('empty', b'', 0o600), ('blank', b' \n', 0o600), ('broken', b'\xff\xfe', 0o600), ('shut', b'x' * 40, 0), ('gone', None, 0)):
                path = Path(tmp) / name
                if data is not None: path.write_bytes(data); path.chmod(mode)
                with self.subTest(name=name), mock.patch.dict(os.environ, {'ZOOK_WORKER_URL': 'http://127.0.0.1:9/api/worker/x', 'ZOOK_WORKER_FILE': str(path), 'ZOOK_WORKER_TOKEN': 'from-env'}), \
                        mock.patch.object(zook_gate.urllib.request, 'urlopen') as sent:
                    self.assertFalse(zook_gate.ask([('delete', 'x')])); sent.assert_not_called()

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
