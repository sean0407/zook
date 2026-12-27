# -*- coding: utf-8 -*-
"""A CLI kept open between messages: whether Zook's check ran is told for each reply on its own, by that CLI's own mark.
The fake Claude and Antigravity run the hook Zook gave them before a tool, as the real ones do, and stay open for the next message."""
import http.client, importlib.util, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
FAKE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys, uuid
a = sys.argv[1:]; claude = os.path.basename(sys.argv[0]) == 'claude'; here = os.path.dirname(sys.argv[0])
if 'auth' in a: print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai'})); sys.exit(0)
if '--help' in a or a in (['--version'], ['models']) or a[:2] == ['-p', '/usage']:
    print('--print --output-format --mcp-config --allowedTools --tools --effort --resume --session-id --input-format --replay-user-messages --settings --mode --conversation --model'); sys.exit(0)
resume = '--resume' if claude else '--conversation'
session = a[a.index(resume) + 1] if resume in a else str(uuid.uuid4())
out = lambda value: print(json.dumps(value), flush=True)
def run(command, event): return subprocess.run(command, shell=True, input=json.dumps(event), capture_output=True, text=True)
if claude:
    hooks = json.loads(a[a.index('--settings') + 1])['hooks']; run(hooks['SessionStart'][0]['hooks'][0]['command'], {'hook_event_name': 'SessionStart'})
def answer(text):
    path = os.path.join(os.path.expanduser('~'), 'Desktop', 'old.txt'); said = 'unchecked'
    flag = lambda name: os.path.exists(os.path.join(here, name))
    if claude: out({'type': 'system', 'subtype': 'init', 'session_id': session})
    if claude and '--input-format' in a: out({'type': 'user', 'message': {'role': 'user', 'content': text[:50]}, 'session_id': session})
    if not claude: out({'event': 'step_update', 'step_update': {'step_index': 0, 'state': 'DONE', 'step_type': 'user_input'}})
    if flag('notool'): said = 'no tool'
    else:
        if not flag('nohook'):
            if claude: done = run(hooks['PreToolUse'][0]['hooks'][0]['command'], {'hook_event_name': 'PreToolUse', 'tool_name': 'Read', 'tool_input': {'file_path': path}, 'cwd': os.getcwd()})
            else: done = run(json.load(open('.agents/hooks.json'))['zook-gate']['PreToolUse'][0]['hooks'][0]['command'], {'hookEventName': 'PreToolUse', 'cwd': os.getcwd(), 'toolCall': {'id': 'c', 'name': 'view_file', 'args': {'AbsolutePath': path}}})
            said = 'allow' if done.returncode == 0 and '"allow"' in done.stdout else 'refused'
        if claude:
            out({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 't%s' % uuid.uuid4().hex, 'name': 'Read', 'input': {'file_path': path}}]}, 'session_id': session})
        else: out({'event': 'step_update', 'step_update': {'step_index': 1, 'state': 'DONE', 'step_type': 'tool', 'tool_name': 'view_file', 'args': {'AbsolutePath': path}}})
    if claude: out({'type': 'result', 'result': said, 'is_error': False, 'session_id': session, 'usage': {'input_tokens': 5, 'output_tokens': 2}})
    else: out({'event': 'result', 'result': {'status': 'SUCCESS', 'response': said, 'conversation_id': session, 'usage': {'input_tokens': 5, 'output_tokens': 2}}})
if claude and '--input-format' not in a: answer(sys.stdin.read())
else:
    for line in sys.stdin: answer(json.loads(line)['message']['content'])
'''


class LiveGateTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); self.home = self.root / 'home'
        (self.home / 'Desktop').mkdir(parents=True); (self.home / 'Desktop/old.txt').write_text('x')
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        for name in ('claude', 'agy'): cli = self.root / 'bin' / name; cli.write_text(FAKE); cli.chmod(0o755)
        env = dict(os.environ, HOME=str(self.home), PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_CLI_DIRS=str(self.root / 'bin'), ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1',
                   ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0', ZOOK_SECRETS_DIR=str(self.root / 'secrets'), ZOOK_CLAUDE_MANAGED_DIR=str(self.root / 'policy'), ZOOK_CLAUDE_MDM='[]')
        env.pop('CLAUDE_CONFIG_DIR', None)
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']
        end = time.time() + 20  # Zook has to have read each CLI's help before it keeps one open
        while time.time() < end and not {'claude', 'antigravity'} <= set(self.req('GET', '/api/state?full=1').get('abilityChecks') or {}): time.sleep(0.1)

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(timeout=20); self.proc.stdout.close(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); data = json.loads(resp.read()); conn.close(); self.assertLess(resp.status, 300, data)
        return data

    def bot(self, provider): return self.req('POST', '/api/bots', {'name': '助理', 'provider': provider, 'access': 'full', 'permissionMode': 'auto'})['id']

    def ask(self, bot, *flags):
        """One message; flags: nohook (a tool is used and its hook does not run), notool. (what it said, its reach, whether its CLI was kept, how many records of a missing check it left)"""
        for name in ('nohook', 'notool'): (self.root / 'bin' / name).write_text('') if name in flags else (self.root / 'bin' / name).unlink(missing_ok=True)
        was = len(self.records()); job = self.req('POST', '/api/chat', {'botId': bot, 'content': 'hi'})['jobId']; end = time.time() + 30
        while time.time() < end and self.req('GET', '/api/jobs/' + job)['status'] == 'running': time.sleep(0.05)
        done = self.req('GET', '/api/jobs/' + job); self.assertEqual(done['status'], 'completed', done.get('error'))
        saved = next(j for j in json.loads((self.root / 'data/swarmr.json').read_text(encoding='utf-8'))['jobs'] if j['id'] == job)
        return done['content'], saved['nativeAccess'][0], bool(saved.get('kept')), len(self.records()) - was

    def records(self):
        path = self.root / 'data/activity.jsonl'
        return [l for l in path.read_text(encoding='utf-8').splitlines() if '安全檢查沒有執行' in l] if path.exists() else []

    def mark(self):
        """The file the kept CLI's hook writes: the one with a tool's line written last."""
        return max((p for p in (self.root / 'data/tools/claude-gate').iterdir() if b':tool' in p.read_bytes()), key=lambda p: p.stat().st_mtime_ns)

    def test_seven_messages_to_a_kept_claude(self):
        bot = self.bot('claude')
        self.assertEqual(self.ask(bot), ('refused', 'workspace', False, 0))  # a new setup: the first reply still stays in its workspace
        self.assertEqual([self.ask(bot) for _ in range(6)], [('allow', 'full', False, 0)] + [('allow', 'full', True, 0)] * 5)

    def test_a_kept_claude_that_skips_the_check_loses_the_mac(self):
        bot = self.bot('claude'); self.ask(bot); self.ask(bot); self.assertEqual(self.ask(bot), ('allow', 'full', True, 0))
        self.assertEqual(self.ask(bot, 'notool'), ('no tool', 'full', True, 0))  # nothing used, nothing to check
        self.assertEqual(self.ask(bot, 'nohook'), ('unchecked', 'full', True, 1))  # what the replies before left does not count for this one
        self.assertEqual(self.ask(bot), ('refused', 'workspace', False, 0)); self.assertEqual(self.ask(bot)[:2], ('allow', 'full'))  # back once it was seen again

    def test_a_line_left_between_two_messages_proves_nothing(self):
        bot = self.bot('claude'); self.ask(bot); self.ask(bot); self.ask(bot); mark = self.mark(); line = mark.read_bytes().splitlines()[-1] + b'\n'
        with open(mark, 'ab') as f: f.write(line)
        self.assertEqual(self.ask(bot, 'nohook'), ('unchecked', 'full', True, 1)); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_the_mark_is_cleared_away_and_made_again(self):
        bot = self.bot('claude'); self.ask(bot); self.ask(bot); self.ask(bot); mark = self.mark()
        os.utime(mark, (time.time() - 90000,) * 2)  # Zook clears a mark nobody wrote for a day
        self.assertEqual(self.ask(bot), ('allow', 'full', True, 0)); self.assertEqual(mark.read_bytes().count(b':tool'), 1)
        self.assertEqual(self.ask(bot), ('allow', 'full', True, 0))
        os.utime(mark, (time.time() - 90000,) * 2)
        self.assertEqual(self.ask(bot, 'nohook'), ('unchecked', 'full', True, 1)); self.assertFalse(mark.exists()); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_a_kept_antigravity(self):
        bot = self.bot('antigravity')
        self.assertEqual([self.ask(bot) for _ in range(4)], [('allow', 'full', False, 0)] + [('allow', 'full', True, 0)] * 3)
        self.assertEqual(self.ask(bot, 'nohook'), ('unchecked', 'full', True, 1)); self.assertEqual(self.ask(bot), ('allow', 'full', True, 0))


class OwnCopyTest(unittest.TestCase):
    def test_the_next_reply_does_not_move_the_one_before(self):
        spec = importlib.util.spec_from_file_location('zook_server_for_live_gate', SERVER); m = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as tmp:
            mark = Path(tmp) / 'mark'; own = [str(mark), 'word', 0]; first = m.live_gate(own)
            mark.write_text('word:start\nword:tool\n'); os.utime(mark, (1, 1)); second = m.live_gate(own)
            self.assertGreater(mark.stat().st_mtime, time.time() - 60)  # not cleared away in the middle of the second
            self.assertFalse(m.gate_ran(second)); self.assertTrue(m.gate_ran(first))  # the first is looked at last, and still sees its own
            self.assertIsNone(m.live_gate(None))


if __name__ == '__main__': unittest.main()
