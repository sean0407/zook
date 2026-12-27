# -*- coding: utf-8 -*-
"""A CLI kept open between messages: whether Zook's check ran is told for each reply on its own, by that CLI's own mark.
The fake Claude and Antigravity run the hook Zook gave them before a tool, as the real ones do, and stay open for the next message."""
import http.client, importlib.util, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
FAKE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys, time, uuid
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
def tool(path, checked, name='Read', wrong=False, parent=None):  # wrong: turned away before any hook, as Claude does with an edit of a file it has not read
    ident = '\ud800' if os.path.exists(os.path.join(here, 'badid')) else 'toolu_%s' % uuid.uuid4().hex; said = 'unchecked'
    if checked:
        if claude: done = run(hooks['PreToolUse'][0]['hooks'][0]['command'], {'hook_event_name': 'PreToolUse', 'tool_name': name, 'tool_input': {'file_path': path}, **({} if os.path.exists(os.path.join(here, 'unnamed')) else {'tool_use_id': ident}), 'cwd': os.getcwd()})
        else: done = run(json.load(open('.agents/hooks.json'))['zook-gate']['PreToolUse'][0]['hooks'][0]['command'], {'hookEventName': 'PreToolUse', 'cwd': os.getcwd(), 'toolCall': {'id': 'c', 'name': 'view_file', 'args': {'AbsolutePath': path}}})
        said = 'allow' if done.returncode == 0 and '"allow"' in done.stdout else 'refused'
    if claude:
        out({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': ident, 'name': name, 'input': {'file_path': path}}]}, 'parent_tool_use_id': parent, 'session_id': session})
        out({'type': 'user', 'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': ident, 'is_error': wrong or said == 'refused', 'content': '<tool_use_error>File has not been read yet. Read it first before writing to it.</tool_use_error>' if wrong else said}]}, 'parent_tool_use_id': parent, 'session_id': session})
    else: out({'event': 'step_update', 'step_update': {'step_index': 1, 'state': 'DONE', 'step_type': 'tool', 'tool_name': 'view_file', 'args': {'AbsolutePath': path}}})
    return said
def answer(text):
    path = os.path.join(os.path.expanduser('~'), 'Desktop', 'old.txt'); said = 'unchecked'
    flag = lambda name: os.path.exists(os.path.join(here, name))
    if claude: out({'type': 'system', 'subtype': 'init', 'session_id': session})
    if claude and '--input-format' in a: out({'type': 'user', 'message': {'role': 'user', 'content': text[:50]}, 'session_id': session})
    if not claude: out({'event': 'step_update', 'step_update': {'step_index': 0, 'state': 'DONE', 'step_type': 'user_input'}})
    if flag('notool'): said = 'no tool'
    else:
        late = os.path.join(here, 'late')  # an earlier reply's line, written only now
        if flag('late'):
            with open(os.environ['ZOOK_GATE_MARK'], 'a') as f: f.write(open(late).read())
        said = tool(path, not flag('nohook') and not (flag('nohook-added') and '補充' in text) and not (flag('nohook-first') and '補充' not in text))
        if flag('mixed'):  # tools the hook does not check, one turned away before it, and a helper's own call
            for name, wrong, parent in (('Skill', False, None), ('Edit', True, None), ('Read', False, 'toolu_helper')): tool(path, name == 'Read', name, wrong, parent)
        if flag('helper'): tool(path, False, 'Read', parent='toolu_helper')
        if flag('hold') and '補充' not in text:
            open(os.path.join(here, 'holding'), 'w').close(); end = time.time() + 20
            while flag('hold') and time.time() < end: time.sleep(0.02)
    if claude: out({'type': 'result', 'result': said, 'is_error': False, 'session_id': session, 'usage': {'input_tokens': 5, 'output_tokens': 2}})
    else: out({'event': 'result', 'result': {'status': 'SUCCESS', 'response': said, 'conversation_id': session, 'usage': {'input_tokens': 5, 'output_tokens': 2}}})
if claude and '--input-format' not in a: answer(sys.stdin.read())
else:
    for line in sys.stdin: answer(json.loads(line)['message']['content'])
'''


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_live_gate', SERVER); m = importlib.util.module_from_spec(spec)
    if str(SERVER.parent) not in sys.path: sys.path.insert(0, str(SERVER.parent))
    spec.loader.exec_module(m); return m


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

    def flags(self, *on):
        for name in ('nohook', 'notool', 'nohook-added', 'nohook-first', 'mixed', 'helper', 'hold', 'holding', 'badid'):
            path = self.root / 'bin' / name; path.write_text('') if name in on else path.unlink(missing_ok=True)

    def ask(self, bot, *flags, added=''):
        """One message; flags: the fake's switches: nohook (a tool is used and its hook does not run), notool, … (what it said, its reach, whether its CLI was kept, how many records of a missing check it left)"""
        self.flags(*flags)
        was = len(self.records()); job = self.req('POST', '/api/chat', {'botId': bot, 'content': 'hi'})['jobId']; end = time.time() + 30
        if added:  # said while the tool of the first message is done and its answer is not
            while time.time() < end and not (self.root / 'bin/holding').exists(): time.sleep(0.02)
            self.assertTrue(self.req('POST', '/api/chat', {'botId': bot, 'content': added}).get('interjected')); (self.root / 'bin/hold').unlink()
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
        bot = self.bot('claude'); self.ask(bot); self.ask(bot); self.ask(bot); mark = self.mark(); lines = b'\n'.join(mark.read_bytes().splitlines()[-2:]) + b'\n'
        with open(mark, 'ab') as f: f.write(lines)
        self.assertEqual(self.ask(bot, 'nohook'), ('unchecked', 'full', True, 1)); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_an_earlier_line_that_comes_late_proves_nothing(self):
        bot = self.bot('claude'); self.ask(bot); self.ask(bot); self.ask(bot)
        (self.root / 'bin/late').write_bytes(b'\n'.join(self.mark().read_bytes().splitlines()[-2:]) + b'\n')  # written once this message has reached the CLI
        self.assertEqual(self.ask(bot, 'nohook'), ('unchecked', 'full', True, 1)); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_a_message_added_midway_is_checked_too(self):
        bot = self.bot('claude'); self.ask(bot); self.ask(bot)
        self.assertEqual(self.ask(bot, 'hold', added='補充：改短一點'), ('allow\n\nallow', 'full', True, 0)); self.assertEqual(self.ask(bot), ('allow', 'full', True, 0))
        for missing, said in (('nohook-added', 'allow\n\nunchecked'), ('nohook-first', 'unchecked\n\nallow')):  # the other one's check does not stand in for it
            self.assertEqual(self.ask(bot, 'hold', missing, added='補充：改短一點'), (said, 'full', True, 1), missing)
            self.assertEqual(self.ask(bot)[1], 'workspace'); self.assertEqual(self.ask(bot), ('allow', 'full', False, 0))

    def test_tools_without_the_check_and_helpers(self):
        bot = self.bot('claude'); self.ask(bot); self.ask(bot)
        self.assertEqual(self.ask(bot, 'mixed'), ('allow', 'full', True, 0)); self.assertEqual(self.ask(bot), ('allow', 'full', True, 0))
        self.assertEqual(self.ask(bot, 'helper'), ('allow', 'full', True, 1)); self.assertEqual(self.ask(bot)[1], 'workspace')  # a helper's call that skipped it

    def test_a_name_that_cannot_be_used_is_taken_as_not_checked(self):
        bot = self.bot('claude'); self.ask(bot); self.ask(bot)
        self.assertEqual(self.ask(bot, 'badid'), ('allow', 'full', True, 1)); self.assertEqual(self.ask(bot)[1], 'workspace'); self.assertEqual(self.ask(bot)[1], 'full')  # the reply itself is finished

    def test_a_claude_that_does_not_name_its_calls_is_started_for_each_message(self):
        (self.root / 'bin/unnamed').write_text(''); bot = self.bot('claude')
        self.assertEqual([self.ask(bot) for _ in range(4)], [('refused', 'workspace', False, 0)] + [('allow', 'full', False, 0)] * 3)
        self.assertEqual(self.ask(bot, 'hold', 'nohook-added', added='補充：改短一點'), ('allow\n\nunchecked', 'full', False, 1)); self.assertEqual(self.ask(bot)[1], 'workspace')
        self.assertEqual(self.ask(bot), ('allow', 'full', False, 0)); self.assertEqual(self.ask(bot, 'nohook'), ('unchecked', 'full', False, 1))

    def test_a_reply_that_ends_after_the_mac_was_taken_back_does_not_give_it_again(self):
        one, two = self.bot('claude'), self.bot('claude'); self.ask(one); self.ask(one); self.ask(two)
        self.flags('hold'); job = self.req('POST', '/api/chat', {'botId': one, 'content': 'hi'})['jobId']; end = time.time() + 20
        while time.time() < end and not (self.root / 'bin/holding').exists(): time.sleep(0.02)
        (self.root / 'bin/nohook').write_text(''); other = self.req('POST', '/api/chat', {'botId': two, 'content': '補充'})['jobId']  # its tool skips the check, and it ends first
        while time.time() < end and self.req('GET', '/api/jobs/' + other)['status'] == 'running': time.sleep(0.05)
        self.assertEqual((len(self.records()), self.req('GET', '/api/jobs/' + job)['status']), (1, 'running')); (self.root / 'bin/hold').unlink()
        while time.time() < end and self.req('GET', '/api/jobs/' + job)['status'] == 'running': time.sleep(0.05)
        self.assertEqual(self.ask(one)[1], 'workspace'); self.assertEqual((self.ask(one)[1], self.ask(two)[1]), ('full', 'full'))  # one that starts after it does

    def test_the_mark_is_cleared_away_and_made_again(self):
        bot = self.bot('claude'); self.ask(bot); self.ask(bot); self.ask(bot); mark = self.mark()
        os.utime(mark, (time.time() - 90000,) * 2)  # Zook clears a mark nobody wrote for a day
        self.assertEqual(self.ask(bot), ('allow', 'full', True, 0)); self.assertEqual(mark.read_bytes().count(b':tool\n'), 1)
        self.assertEqual(self.ask(bot), ('allow', 'full', True, 0))
        os.utime(mark, (time.time() - 90000,) * 2)
        self.assertEqual(self.ask(bot, 'nohook'), ('unchecked', 'full', True, 1)); self.assertFalse(mark.exists()); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_a_kept_antigravity(self):
        bot = self.bot('antigravity')
        self.assertEqual([self.ask(bot) for _ in range(4)], [('allow', 'full', False, 0)] + [('allow', 'full', True, 0)] * 3)
        self.assertEqual(self.ask(bot, 'nohook'), ('unchecked', 'full', True, 1)); self.assertEqual(self.ask(bot), ('allow', 'full', True, 0))


class OwnCopyTest(unittest.TestCase):
    def test_the_next_reply_does_not_move_the_one_before(self):
        m = load()
        with tempfile.TemporaryDirectory() as tmp:
            mark = Path(tmp) / 'mark'; own = [str(mark), 'word', 0]; first = m.live_gate(own)
            mark.write_text('word:start\nword:tool\n'); os.utime(mark, (1, 1)); second = m.live_gate(own)
            self.assertGreater(mark.stat().st_mtime, time.time() - 60)  # not cleared away in the middle of the second
            self.assertFalse(m.gate_ran(second)); self.assertTrue(m.gate_ran(first))  # the first is looked at last, and still sees its own
            self.assertIsNone(m.live_gate(None))

    def test_a_mark_whose_size_cannot_be_read_counts_for_nothing(self):
        m = load()
        with tempfile.TemporaryDirectory() as tmp:
            mark = Path(tmp) / 'mark'; own = [str(mark), 'word', 0]; self.assertEqual(m.live_gate(own)[2], 0)  # not there yet
            mark.write_text('word:tool\nword:tool:toolu_1\n')
            for kind in ('claude', 'antigravity'):
                with mock.patch('os.path.getsize', side_effect=PermissionError()): gate = m.live_gate(own, kind)
                if kind == 'claude': gate[3]['calls']['toolu_1'] = True
                self.assertFalse(m.gate_ran(gate)); self.assertFalse(m.gate_ran(gate))  # readable again at the end: still not taken

    def test_which_calls_have_to_be_checked(self):
        m = load(); calls = {}; line = lambda kind, **block: m.gate_calls(calls, json.dumps({'type': kind, 'message': {'content': [block]}}).encode())
        for ident, name in (('a', 'Bash'), ('b', 'Agent'), ('c', 'Edit'), ('d', 'Read'), ('e', 'Skill'), ('f', 'WebFetch'), ('g', 'mcp__zook__x')): line('assistant', type='tool_use', id=ident, name=name, input={})
        turned = lambda words: '<tool_use_error>%s</tool_use_error>' % words; result = lambda ident, said, error=True: line('user', type='tool_result', tool_use_id=ident, is_error=error, content=said)
        unread = turned('File has not been read yet. Read it first before writing to it.')
        result('a', 'Exit code 1\n' + turned('Blocked: sleep 9')); result('b', [{'type': 'text', 'text': unread}]); result('c', unread); result('z', 'x')
        self.assertEqual(calls, {'a': True, 'b': True, 'c': 'Edit', 'd': 'Read'})  # b: not what an Agent is turned away with
        for said, error in ((turned('Something else went wrong.'), True), (unread + ' and more', True), (unread, False)):
            calls.clear(); line('assistant', type='tool_use', id='c', name='Edit'); result('c', said, error); self.assertEqual(calls, {'c': True}, said)
        result('c', unread); self.assertEqual(calls, {'c': True})  # seen to have run: a later answer does not change that
        calls.clear(); line('assistant', type='tool_use', id='s', name='Bash'); result('s', turned('Blocked: sleep 100 followed by: ls\nls')); self.assertEqual(calls, {'s': 'Bash'})
        for bad in (None, 7, '', '\ud800', 'a b', 'x' * 101, 'toolu_1\n'):
            calls.clear(); line('assistant', type='tool_use', id=bad, name='Read'); result(bad, 'x'); self.assertEqual(calls, {'': True}, repr(bad))
            with tempfile.TemporaryDirectory() as tmp:
                mark = Path(tmp) / 'mark'; mark.write_text('word:tool\nword:tool\n'); self.assertFalse(m.gate_ran([str(mark), 'word', 0, {'calls': calls, 'first': True}]))

    def test_a_claude_that_names_no_call_is_counted_only_in_its_first_reply(self):
        m = load()
        with tempfile.TemporaryDirectory() as tmp:
            mark = Path(tmp) / 'mark'; mark.write_text('word:tool\n'); calls = {'a': True}
            ran = lambda **info: m.gate_ran([str(mark), 'word', 0, dict(calls=calls, **info)])
            self.assertTrue(ran(first=True)); self.assertFalse(ran(first=False)); calls['b'] = True; self.assertFalse(ran(first=True))  # two ran, one was checked

    def test_an_event_that_cannot_be_read_still_leaves_its_mark(self):
        big = 'x' * (4 * 1024 * 1024); event = lambda **more: json.dumps(dict({'tool_name': 'Write', 'tool_input': {'content': big, 'note': '"tool_use_id": "toolu_no"'}}, **more))
        for raw, left in ((event(tool_use_id='toolu_1'), 'word:tool\nword:tool:toolu_1\n'), ('{"tool_use_id": "toolu_1", broken', 'word:tool\nword:tool:toolu_1\n'), (event(), None), ('not json', None),
                          ('{"tool_use_id": "toolu_1", "x": {"tool_use_id": "toolu_2"}, broken', None)):
            with tempfile.TemporaryDirectory() as tmp:
                mark = Path(tmp) / 'mark'; done = subprocess.run([sys.executable, str(SERVER.parent / 'zook_gate.py')], input=raw, capture_output=True, text=True, env=dict(os.environ, ZOOK_GATE_MARK=str(mark), ZOOK_GATE_NONCE='word'))
                self.assertEqual((done.returncode, mark.read_text() if mark.exists() else None), (2, left), raw[:60])


if __name__ == '__main__': unittest.main()
