# -*- coding: utf-8 -*-
"""Whether Zook's check ran, for a Claude reply that was going on when Zook closed and is taken up when it opens again, and for one
that ends without an answer (out of time, too long). The fake Claude is live_gate_test's, which runs the hook Zook gave it."""
import json, os, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).resolve().parent))
import background_test, live_gate_test
from live_gate_test import SERVER, load

# early: waits before its tool, as it otherwise waits after it. word: what its hook was given, for the test to look for. big: a very long answer.
FAKE = live_gate_test.FAKE.replace("""    if flag('notool'): said""", """    open(os.path.join(here, 'word'), 'w').write(os.environ.get('ZOOK_GATE_NONCE', ''))
    if flag('early'):
        open(os.path.join(here, 'holding'), 'w').close()
        while flag('early'): time.sleep(0.02)
    if flag('notool'): said""", 1).replace("""    if claude: out({'type': 'result', 'result': said""", """    if flag('big'):
        for _ in range(12): out({'type': 'system', 'subtype': 'x', 'text': 'x' * 1000000})
    if flag('failing'): out({'type': 'result', 'subtype': 'error', 'result': 'API Error: 500', 'is_error': True, 'session_id': session}); sys.exit(1)
    if claude: out({'type': 'result', 'result': said""", 1)
assert FAKE.count("flag('early')") == 2 and FAKE.count("flag('big')") == 1 == FAKE.count("flag('failing')")


class TakenUp(live_gate_test.LiveGateTest):
    limits = ''
    for name in dir(live_gate_test.LiveGateTest):
        if name.startswith('test_'): locals()[name] = None  # only what is set up there
    del name

    def setUp(self):
        self.more = {'ZOOK_RESUME_DELAY': '0.2'}; slow = live_gate_test.SLOW.replace('m.main()', self.limits + 'm.main()')
        with mock.patch.dict(os.environ, self.more), mock.patch.multiple(live_gate_test, FAKE=FAKE, SLOW=slow): super().setUp()
        self.args, self.env = self.proc.args, dict(os.environ, HOME=str(self.home), PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_CLI_DIRS=str(self.root / 'bin'), ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1',
            ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0', ZOOK_SECRETS_DIR=str(self.root / 'secrets'), ZOOK_CLAUDE_MANAGED_DIR=str(self.root / 'policy'), ZOOK_CLAUDE_MDM='[]', **self.more)
        self.env.pop('CLAUDE_CONFIG_DIR', None)

    def tearDown(self):
        self.flags(); (self.root / 'bin/early').unlink(missing_ok=True)
        self.proc.terminate(); self.proc.wait(timeout=20); self.proc.stdout.close(); background_test.end_leftovers(self.root); self.temp.cleanup()

    def flags(self, *on):
        super().flags(*on)
        for name in ('early', 'big', 'short', 'broken', 'failing'):
            path = self.root / 'bin' / name; path.write_text('') if name in on else path.unlink(missing_ok=True)

    def until(self, true):
        end = time.time() + 60
        while not true():
            self.assertLess(time.time(), end); time.sleep(0.03)

    def close(self, hard=False): (self.proc.kill if hard else self.proc.terminate)(); self.proc.wait(timeout=20); self.proc.stdout.close()

    def open(self):
        self.proc = subprocess.Popen(self.args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=self.env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def through(self, bot, *flags, added='', meanwhile=None, away=False, hard=False, closed=None):
        """One message, with Zook closed and opened again in the middle of its reply: (what it said, how many records of a missing check it left).
        away: the reply goes on, and ends, while Zook is closed."""
        was = len(self.records()); self.flags(*flags); job = self.send(bot); self.until(lambda: (self.root / 'bin/holding').exists())
        if added: self.assertTrue(self.req('POST', '/api/chat', {'botId': bot, 'content': added}).get('interjected'))
        if meanwhile: meanwhile()
        self.close(hard)
        go = lambda: [(self.root / 'bin' / name).unlink(missing_ok=True) for name in ('hold', 'early')]
        if away: go(); time.sleep(2.5)
        if closed: closed(job)
        self.open(); go(); self.until(self.ended(job)); done = self.req('GET', '/api/jobs/' + job)
        self.assertEqual(done['status'], 'completed', done.get('error')); self.assertTrue(self.saved(job).get('adopted'))
        return done['content'], len(self.records()) - was

    def ready(self, keep=True):
        if not keep: self.req('PATCH', '/api/settings', {'keepCli': False})
        bot = self.bot('claude'); self.ask(bot); self.assertEqual(self.ask(bot)[:2], ('allow', 'full')); return bot

    def test_checked_before_zook_closed(self):
        for keep in (True, False):
            with self.subTest(keep=keep):
                bot = self.ready(keep); self.assertEqual(self.through(bot, 'hold'), ('allow', 0)); self.assertEqual(self.ask(bot)[1], 'full')
                self.assertEqual(self.through(bot, 'hold', hard=True), ('allow', 0)); self.assertEqual(self.ask(bot)[1], 'full')  # a crash too

    def test_a_tool_used_only_after_it_was_taken_up(self):
        for keep in (True, False):
            with self.subTest(keep=keep):
                bot = self.ready(keep); self.assertEqual(self.through(bot, 'early'), ('allow', 0)); self.assertEqual(self.ask(bot)[1], 'full')
                self.assertEqual(self.through(bot, 'early', 'nohook'), ('unchecked', 1)); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_one_of_two_tools_not_checked(self):
        for keep in (True, False):
            with self.subTest(keep=keep): bot = self.ready(keep); self.assertEqual(self.through(bot, 'hold', 'second'), ('allow', 1)); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_not_checked_before_zook_closed(self):
        bot = self.ready(); self.assertEqual(self.ask(bot), ('allow', 'full', True, 0))  # what the reply before left does not count for this one
        self.assertEqual(self.through(bot, 'hold', 'nohook'), ('unchecked', 1)); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_a_message_added_before_zook_closed(self):
        for away in (False, True):
            with self.subTest(away=away):
                bot = self.ready(); self.assertEqual(self.through(bot, 'hold', added='補充：改短一點', away=away), ('allow\n\nallow', 0)); self.assertEqual(self.ask(bot)[1], 'full')
                self.assertEqual(self.through(bot, 'hold', 'nohook-added', added='補充：改短一點', away=away), ('allow\n\nunchecked', 1)); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_without_the_key_or_the_file_it_counts_as_not_checked(self):
        for lose in (lambda: (self.root / 'secrets/runner-key').write_text('another'), lambda: self.mark().unlink()):
            bot = self.ready(); self.assertEqual(self.through(bot, 'hold', meanwhile=lose), ('allow', 1)); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_it_does_not_give_back_what_was_taken_back_meanwhile(self):
        one, two = self.ready(), self.bot('claude'); self.ask(two)
        def other():
            (self.root / 'bin/nohook').write_text(''); self.until(self.ended(self.send_added(two))); self.assertEqual(len(self.records()), 1); (self.root / 'bin/nohook').unlink()
        self.assertEqual(self.through(one, 'hold', meanwhile=other)[0], 'allow'); self.assertEqual((self.ask(one)[1], self.ask(one)[1]), ('workspace', 'full'))

    def send_added(self, bot): return self.req('POST', '/api/chat', {'botId': bot, 'content': '補充'})['jobId']  # the fake does not wait in this one

    def test_a_record_that_names_another_replys_file_is_not_taken(self):
        bot = self.ready(keep=False); other = self.mark().name  # an earlier reply's file, with its own check in it
        def swap(job):
            path = self.root / 'data/swarmr.json'; data = json.loads(path.read_text(encoding='utf-8')); gate = next(j for j in data['jobs'] if j['id'] == job)['runner']['gate']
            self.assertNotEqual(gate[0], other); gate[0] = other; path.write_text(json.dumps(data), encoding='utf-8')
        self.assertEqual(self.through(bot, 'hold', 'nohook', closed=swap), ('unchecked', 1)); self.assertEqual(self.ask(bot)[1], 'workspace')

    def test_the_word_is_kept_nowhere_but_the_mark(self):
        bot = self.ready(); self.flags('hold')
        job = self.send(bot); self.until(lambda: (self.root / 'bin/holding').exists()); word = (self.root / 'bin/word').read_text(); self.assertGreaterEqual(len(word), 32)
        self.assertIn('gate', self.saved(job)['runner'])
        for path in (self.root / 'data').rglob('*'):
            if path.is_file() and path.parent.name != 'claude-gate': self.assertNotIn(word.encode(), path.read_bytes(), path)
        self.assertNotIn(word, subprocess.run(['/bin/ps', '-axww', '-o', 'command='], capture_output=True, text=True).stdout)
        self.assertNotIn('"runner"', json.dumps(self.req('GET', '/api/state?full=1')['jobs']))

    def test_a_kept_antigravity_taken_up(self):
        bot = self.bot('antigravity'); self.ask(bot); self.assertEqual(self.through(bot, 'hold'), ('allow', 0)); self.assertEqual(self.through(bot, 'hold', 'nohook'), ('unchecked', 1))


class WithoutAnAnswer(TakenUp):
    limits = """
class Quiet(float):  # asked anew each time: a reply is out of time once bin/short is there
    __le__ = lambda self, now: now >= (3 if os.path.exists(here + '/short') else 900)
m.reply_quiet = lambda kind, job: Quiet(8); m.MAX_CLI_OUTPUT = 5000000; after = m.claude_gate_after
def broken(*a, **k):
    if os.path.exists(here + '/broken'): raise KeyError('x')
    return after(*a, **k)
m.claude_gate_after = broken
"""
    for name in dir(TakenUp):
        if name.startswith('test_'): locals()[name] = None
    del name

    def failed(self, bot, *flags):
        was = len(self.records()); self.flags(*flags); job = self.send(bot); 'big' in flags or self.until(lambda: (self.root / 'bin/holding').exists())
        (self.root / 'bin/short').write_text(''); self.until(self.ended(job)); (self.root / 'bin/short').unlink(); done = self.req('GET', '/api/jobs/' + job); self.flags()
        self.assertEqual(done['status'], 'failed'); return done['error'], len(self.records()) - was  # known by the time it shows as failed

    def test_out_of_time(self):
        for keep in (True, False):
            with self.subTest(keep=keep):
                bot = self.ready(keep)
                error, more = self.failed(bot, 'hold'); self.assertIn('逾時', error); self.assertEqual((more, self.ask(bot)[1]), (0, 'full'))
                error, more = self.failed(bot, 'early'); self.assertIn('逾時', error); self.assertEqual((more, self.ask(bot)[1]), (0, 'full'))  # no tool yet: nothing to check
                error, more = self.failed(bot, 'hold', 'nohook'); self.assertIn('逾時', error); self.assertEqual((more, self.ask(bot)[1]), (1, 'workspace'))

    def test_too_long(self):
        for keep in (True, False):
            with self.subTest(keep=keep):
                bot = self.ready(keep); error, more = self.failed(bot, 'big'); self.assertIn('大小限制', error); self.assertEqual((more, self.ask(bot)[1]), (0, 'full') if keep else (1, 'workspace'))  # started for one reply: what it did after the cut is not known
                self.ask(bot)
                error, more = self.failed(bot, 'big', 'nohook'); self.assertIn('大小限制', error); self.assertEqual((more, self.ask(bot)[1]), (1, 'workspace'))


    def test_one_of_two_tools_not_checked(self):
        bot = self.ready(keep=False); error, more = self.failed(bot, 'hold', 'second'); self.assertIn('逾時', error); self.assertEqual((more, self.ask(bot)[1]), (1, 'workspace'))

    def test_a_reply_without_an_answer_never_gives_the_mac(self):
        self.req('PATCH', '/api/settings', {'keepCli': False}); bot = self.bot('claude'); error, more = self.failed(bot, 'hold'); self.assertIn('逾時', error)
        self.assertEqual((more, self.ask(bot)[1], self.ask(bot)[1]), (0, 'workspace', 'full'))

    def test_a_reply_that_says_it_failed(self):
        def fails(bot, *flags):
            was = len(self.records()); self.flags('failing', *flags); job = self.send(bot); self.until(self.ended(job)); self.flags()
            self.assertEqual(self.req('GET', '/api/jobs/' + job)['status'], 'failed'); return self.saved(job)['nativeAccess'][0], len(self.records()) - was
        for keep in (True, False):
            with self.subTest(keep=keep):
                bot = self.ready(keep)
                for flags in ((), ('notool',), ()): self.assertEqual(fails(bot, *flags), ('full', 0), flags)  # a failure alone takes nothing back
                self.assertEqual(fails(bot, 'nohook'), ('full', 1))
                for flags in ((), ('notool',), ()): self.assertEqual(fails(bot, *flags), ('workspace', 0), flags)  # nor does it give anything
                self.assertEqual([self.ask(bot)[1] for _ in range(2)], ['workspace', 'full'])

    def test_antigravity_too(self):
        bot = self.bot('antigravity')
        for flags, more in ((('hold',), 0), (('hold', 'nohook'), 1), (('big',), 0), (('big', 'nohook'), 1)): self.assertEqual(self.failed(bot, *flags)[1], more, flags)

    def test_the_look_itself_fails(self):
        bot = self.ready(); error, more = self.failed(bot, 'hold', 'broken'); self.assertIn('逾時', error); self.assertEqual((more, self.ask(bot)[1]), (1, 'workspace'))
        bot = self.ready(); self.assertEqual(self.ask(bot, 'broken')[0::3], ('allow', 1)); self.assertEqual(self.ask(bot)[1], 'workspace')


# Every way a Claude reply ends (one: started for this reply, kept: kept open) by its tools and their checks: what happens to the whole Mac.
# Three letters for each: this version when it had the Mac, this version when it had not, and 0.25.107 (Y has it after, n has not; two for
# had / had not). 0.25.107 did not look at a reply without a whole answer at all, and gave the Mac to one that failed.
# Tools: none; done: one that came back; begun: one that did not; two: one checked, one not (both came back).
ENDS = ('answered', 'said it failed', 'failed code', 'failed code 0', 'unreadable', 'stopped', 'out of time', 'cut', 'not readable')
CASES = ('none', 'done checked', 'done unchecked', 'begun checked', 'begun unchecked', 'two half checked')
TABLE = {  # each cell: now/0.25.107
    ('one', 'answered'):        'Yn/Yn YY/YY nn/nn YY/YY nn/nn YY/YY',
    ('one', 'said it failed'):  'Yn/Yn Yn/YY nn/nn Yn/YY nn/nn nn/YY',
    ('one', 'failed code'):     'Yn/Yn Yn/YY nn/nn Yn/YY nn/nn nn/YY',
    ('one', 'failed code 0'):   'Yn/Yn Yn/YY nn/nn Yn/YY nn/nn nn/YY',
    ('one', 'unreadable'):      'Yn/Yn Yn/YY nn/nn Yn/YY nn/nn nn/YY',
    ('one', 'stopped'):         'Yn/Yn Yn/YY nn/nn Yn/YY nn/nn nn/YY',
    ('one', 'out of time'):     'Yn/Yn Yn/Yn nn/Yn Yn/Yn nn/Yn nn/Yn',
    ('one', 'cut'):             'nn/Yn nn/Yn nn/Yn nn/Yn nn/Yn nn/Yn',
    ('one', 'not readable'):    'nn/Yn nn/Yn nn/Yn nn/Yn nn/Yn nn/Yn',
    ('kept', 'answered'):       'Yn/Yn YY/YY nn/nn YY/YY nn/nn nn/nn',
    ('kept', 'said it failed'): 'Yn/Yn Yn/YY nn/nn Yn/YY nn/nn nn/nn',
    ('kept', 'failed code'):    'Yn/Yn Yn/YY nn/nn Yn/YY nn/nn nn/nn',
    ('kept', 'failed code 0'):  'Yn/Yn Yn/YY nn/nn Yn/YY nn/nn nn/nn',
    ('kept', 'unreadable'):     'Yn/Yn Yn/YY nn/nn Yn/YY nn/nn nn/nn',
    ('kept', 'stopped'):        'Yn/Yn Yn/YY nn/nn Yn/YY nn/nn nn/nn',
    ('kept', 'out of time'):    'Yn/Yn Yn/Yn nn/Yn Yn/Yn nn/Yn nn/Yn',
    ('kept', 'cut'):            'Yn/Yn Yn/Yn nn/Yn Yn/Yn nn/Yn nn/Yn',
    ('kept', 'not readable'):   'nn/Yn Yn/Yn nn/Yn Yn/Yn nn/Yn nn/Yn'}


def one_end(m, tmp, mode, end, case, had, old=False):
    """Whether the whole Mac is there after one reply that ended so. old: as 0.25.107 did it, for its own server."""
    store = type('S', (), dict(lock=threading.RLock(), dir=Path(tmp), data={'settings': {}, 'bots': [], 'claudeGate': {}}, find=lambda *a: {'status': 'cancelled' if end == 'stopped' else 'running'}))()
    env = {'CLAUDE_CONFIG_DIR': '/x'}; store.data['claudeGate']['/x'] = had; mark = Path(tmp) / 'mark'; use = {'none': (), 'two half checked': 'ab'}.get(case, 'a'); marked = 'unchecked' not in case and use
    mark.write_text('w:tool:toolu_a\n' if marked else ''); lines = []
    for ident in use:
        lines.append({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 'toolu_' + ident, 'name': 'Bash', 'input': {'command': 'ls'}}]}})
        if 'begun' not in case: lines.append({'type': 'user', 'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'toolu_' + ident, 'content': 'ok'}]}})
    failed = end in ('said it failed', 'failed code 0')
    if end not in ('unreadable', 'out of time', 'cut', 'not readable'): lines.append({'type': 'result', 'result': 'x', 'is_error': failed})
    output = b''.join(json.dumps(l).encode() + b'\n' for l in lines); info = {'taken': 0}
    if mode == 'kept':
        info.update(calls={}, tools={}, first=True)
        for line in output.split(b'\n'): m.gate_calls(info, line)
    gate = [str(mark), 'w', 0, info]
    with mock.patch.object(m, 'log_activity'), mock.patch.object(m, 'held_tell'):
        if end in ('out of time', 'cut', 'not readable'):
            if not old:
                pipes = mock.Mock(**({'result.side_effect': RuntimeError('x')} if end == 'not readable' else {'result.return_value': (output, b'')}))
                with mock.patch.object(m, 'MAX_CLI_OUTPUT', -1 if end == 'cut' else m.MAX_CLI_OUTPUT): m.gate_end(store, 'j', [(env, gate, 'claude')], pipes)
        else:
            parsed = m.parse_cli_output('claude', output.decode())
            if old: m.claude_gate_after(store, env, gate, any(w.get('_ref') for w in parsed['web']), stopped=end == 'stopped')
            else: m.gate_end(store, 'j', [(env, gate, 'claude')], output=output, parsed=parsed, code=1 if end in ('said it failed', 'failed code') else 0)
    return bool(m.claude_gate_seen(store, env))


class EndTest(unittest.TestCase):
    def store(self, m, tmp):
        return type('S', (), dict(lock=threading.RLock(), dir=Path(tmp), data={'settings': {}, 'bots': [], 'claudeGate': {}}, find=lambda *a: {'status': 'running'}))()

    def test_every_way_it_ends(self):
        m = load(); self.assertEqual(set(TABLE), {(mode, end) for mode in ('one', 'kept') for end in ENDS})
        with tempfile.TemporaryDirectory() as tmp:
            for (mode, end), row in TABLE.items():
                self.assertEqual(len(row.split()), len(CASES))
                for case, cell in zip(CASES, row.split()):
                    with self.subTest(mode=mode, end=end, case=case):
                        now, before = cell.split('/'); self.assertEqual(''.join('nY'[one_end(m, tmp, mode, end, case, had)] for had in (True, False)), now)
                        self.assertTrue(all(b == 'Y' or n == 'n' for n, b in zip(now, before)))  # the same as 0.25.107, or stricter: never wider

    def test_taking_it_back_fails_too(self):
        m = load()
        class Stuck(dict):
            def __setitem__(self, *a): raise KeyError('x')
        with tempfile.TemporaryDirectory() as tmp:
            store, env = self.store(m, tmp), {'CLAUDE_CONFIG_DIR': '/x'}; store.data['claudeGate'] = Stuck({'/x': True}); self.assertTrue(m.claude_gate_seen(store, env))
            job = {'gateTaken': m.claude_gate_taken(store, env)}
            with mock.patch.object(m, 'claude_gate_after', side_effect=KeyError('x')), mock.patch.object(m, 'log_activity', side_effect=KeyError('x')): m.gate_end(store, 'j', [(env, ['x', 'w', 0], 'claude')], None)
            self.assertFalse(m.claude_gate_seen(store, env)); self.assertTrue(m.claude_gate_moved(store, env, job))  # also for one already made ready
            store.data['claudeGate'] = {}; mark = Path(tmp) / 'mark'; mark.write_text('w:tool\n'); m.claude_gate_after(store, env, [str(mark), 'w', 0], True); self.assertTrue(m.claude_gate_seen(store, env))  # seen checking again
            store.data['claudeGate'] = 'x'; self.assertFalse(m.claude_gate_seen(store, env))

    def test_a_kept_cli_whose_mark_cannot_be_looked_at_is_not_used_again(self):
        m = load(); cli = m.LiveCli(('b', 'c'), ['/bin/sleep', '30'], tempfile.gettempdir(), dict(os.environ), 'm', 'live-x', 't')
        try:
            turn = cli.begin('j', 'x', 1000, None, ['x', 'w', 0, {'calls': {}, 'tools': {}, 'first': True}])
            with mock.patch.object(m, 'gate_lines', side_effect=KeyError('x')): cli.end(turn)
            self.assertTrue(cli.spoiled)
        finally: cli.close(5)

    def test_the_other_clis_are_looked_at_once_too(self):
        m = load(); codex = lambda state, kind, **more: json.dumps({'type': 'item.' + state, 'item': dict({'id': 'i', 'type': kind}, **more)})
        grok = json.dumps({'type': 'tool_call', 'toolName': 'write', 'rawInput': {}}); agy = json.dumps({'event': 'step_update', 'step_update': {'step_type': 'tool', 'tool_name': 'view_file'}})
        with tempfile.TemporaryDirectory() as tmp:
            store = self.store(m, tmp); mark = Path(tmp) / 'mark'; said = []
            with mock.patch.object(m, 'log_activity', side_effect=lambda store, kind, text, by='': said.append(text)):
                for kind, out, line, records in (('codex', codex('started', 'command_execution', command='ls'), '', 1), ('codex', codex('started', 'command_execution', command='ls'), 'w:tool\n', 0), ('codex', codex('completed', 'file_change', changes=[]), '', 1),
                                                 ('codex', codex('started', 'mcp_tool_call'), '', 0), ('codex', codex('completed', 'agent_message', text='{"type": "command_execution"}'), '', 0), ('grok', grok, '', 1), ('grok', grok, 'w:tool\n', 0),
                                                 ('antigravity', agy, '', 1), ('antigravity', '', '', 0), ('generic', 'done', '', 0), ('generic', 'done', 'w:did\n', 0), ('grok', None, '', 1)):
                    mark.write_text(line); said.clear(); due = [({}, [str(mark), 'w', 0, {'taken': 0}], kind)]
                    pipes = mock.Mock(**({'result.side_effect': KeyError('x')} if out is None else {'result.return_value': (out.encode() + b'\n', b'')}))
                    for _ in range(2): m.gate_end(store, 'j', due, pipes)
                    self.assertEqual(len(said), records, (kind, out, line))
                line = codex('started', 'command_execution', command='ls') + '\n' + json.dumps({'type': 'turn.failed', 'error': {'message': 'x'}}) + '\n'
                for left, records in (('', 1), ('w:tool\n', 0)):  # it ended by itself, with a whole output, before its tool came back
                    mark.write_text(left); said.clear(); m.gate_end(store, 'j', [({}, [str(mark), 'w', 0, {'taken': 0}], 'codex')], output=line.encode(), parsed=m.parse_cli_output('codex', line)); self.assertEqual(len(said), records)
            with mock.patch.object(m, 'cli_gate_after', side_effect=KeyError('x')), mock.patch.object(m, 'log_activity', side_effect=KeyError('x')): m.gate_end(store, 'j', [({}, [str(mark), 'w', 0], 'grok')], None)

    def test_the_key_is_read_without_holding_everyone_up(self):
        m = load(); held = []
        with tempfile.TemporaryDirectory() as tmp:
            store = self.store(m, tmp); real = m.bg_key
            def key(s): held.append(store.lock._is_owned()); return real(s)
            with mock.patch.object(m, 'bg_key', key): m.claude_gate_env(store, {}, ['Read'], 'full', Path(tmp), Path(tmp))
        self.assertTrue(held); self.assertFalse(any(held))

    def test_once_and_whatever_happens(self):
        m = load(); calls = []; store = self.store(m, '/')
        m.claude_gate_after = lambda store, env, gate, used, stopped=False: calls.append((gate, used, stopped))
        line = json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'tool_use', 'id': 'a', 'name': 'Bash', 'input': {'command': 'ls'}}]}}).encode() + b'\n'
        class Out:
            def __init__(self, out): self.out = out
            def result(self):
                if self.out is None: raise RuntimeError('x')
                return self.out, b''
        for pipes, used in ((Out(line), True), (Out(b''), False), (Out(None), True), (None, False)):  # what cannot be read counts as used
            due = [({}, ['g', 'w', 0, {'taken': 0}], 'claude')]; m.gate_end(store, 'j', due, pipes); m.gate_end(store, 'j', due, pipes)
            self.assertEqual([(gate[0], gate[3]['taken'], *more) for gate, *more in calls], [('g', None, used, False)]); calls.clear()
        m.gate_end(store, 'j', [], None); self.assertEqual(calls, [])


if __name__ == '__main__': unittest.main()
