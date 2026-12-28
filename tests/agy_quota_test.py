# -*- coding: utf-8 -*-
"""Antigravity's used-up quota is said as that, however agy tells it: on either output, cut short, late, in its result or without one,
in a new conversation and in one that goes on with a kept agy."""
import http.client, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from live_gate_test import SERVER, load

ERROR = 'error: Individual quota reached. Please upgrade your subscription to increase your limits. Resets in 160h4m51s.'
CODE = 'AGY_ERROR: ' + json.dumps({'short_error': 'RESOURCE_EXHAUSTED (code 429): Individual quota reached.', 'status': 'RESOURCE_EXHAUSTED', 'error_code': 429, 'code_kind': 'http', 'retryable': True})
# how: a JSON file with what it does at QUOTA: the lines it says, where (1 or 2), after how long, its result, whether it ends and with what.
AGY = """#!/usr/bin/env python3
import json, os, sys, time
a = sys.argv[1:]; here = os.path.dirname(sys.argv[0])
if a == ['models'] or a == ['--version'] or a[:2] == ['-p', '/usage'] or '--help' in a: print('--print --output-format --mode --conversation --model --input-format --effort'); sys.exit(0)
out = lambda v: print(json.dumps(v), flush=True)
for line in sys.stdin:
    text = json.loads(line)['message']['content']
    out(dict(event='step_update', step_update=dict(step_index=0, state='DONE', step_type='user_input')))
    how = json.load(open(os.path.join(here, 'how'))) if 'QUOTA' in text.splitlines()[-1] or 'QUOTA' in text else None
    if not how: out(dict(event='result', result=dict(status='SUCCESS', response='ok', conversation_id='c1'))); continue
    def say():
        time.sleep(how.get('late', 0)); os.write(how.get('to', 2), (how['said'] + chr(10)).encode())
    if how.get('first'): say(); out(dict(event='result', result=dict(how['result'], conversation_id='c1')))
    elif how.get('result'):
        out(dict(event='result', result=dict(how['result'], conversation_id='c1'))); say()
    elif how.get('late'):
        os.close(1); say()  # its answer's pipe ends first
    else: say()
    if not how.get('stays'): os._exit(how.get('code', 1))
"""


class Quota(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); (self.root / 'home').mkdir()
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        cli = self.root / 'bin/agy'; cli.write_text(AGY); cli.chmod(0o755)
        env = dict(os.environ, HOME=str(self.root / 'home'), PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_CLI_DIRS=str(self.root / 'bin'), ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1',
                   ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0', ZOOK_SECRETS_DIR=str(self.root / 'secrets')); (self.root / 'secrets').mkdir()
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']; end = time.time() + 20
        while time.time() < end and 'antigravity' not in (self.req('GET', '/api/state?full=1').get('abilityChecks') or {}): time.sleep(0.1)

    def tearDown(self): self.proc.terminate(); self.proc.wait(timeout=20); self.proc.stdout.close(); self.temp.cleanup()

    def req(self, method, path, body=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30); c.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        r = c.getresponse(); d = json.loads(r.read()); c.close(); self.assertLess(r.status, 300, d); return d

    def ask(self, bot, text):
        job = self.req('POST', '/api/chat', {'botId': bot, 'content': text})['jobId']; end = time.time() + 30
        while time.time() < end:
            done = self.req('GET', '/api/jobs/' + job)
            if done['status'] != 'running': return done
            time.sleep(0.05)
        self.fail('no reply')

    def test_every_way_it_is_told(self):
        both = ERROR + '\n' + CODE; empty = dict(status='SUCCESS', response=''); failed = dict(status='ERROR', error='agent execution terminated')
        ways = dict(both=dict(said=both), cut=dict(said=ERROR), code_only=dict(said=CODE), late=dict(said=both, late=0.6), late_cut=dict(said=ERROR, late=0.6), stdout=dict(said=both, to=1), stdout_cut=dict(said=ERROR, to=1),
                    ends_well=dict(said=both, code=0), in_result=dict(said='', result=dict(status='ERROR', error=ERROR[7:])), after_result=dict(said=both, late=0.4, result=failed), stays=dict(said=ERROR, late=0.4, result=failed, stays=True), empty=dict(said=both, late=0.4, result=empty), stdout_empty=dict(said=both, to=1, first=True, result=empty), stdout_empty_stays=dict(said=ERROR, to=1, first=True, result=empty, stays=True))
        wrong = {}
        for name, how in ways.items():
            (self.root / 'bin/how').write_text(json.dumps(how))
            for kept in (False, True):
                bot = self.req('POST', '/api/bots', {'name': 'A', 'provider': 'antigravity'})['id']
                if kept: self.assertEqual(self.ask(bot, 'hi')['content'], 'ok')
                done = self.ask(bot, 'QUOTA'); kind = (done.get('failure') or {}).get('kind')
                if done['status'] != 'failed' or '額度已用完' not in (done.get('error') or '') or kind not in (None, 'quota'): wrong[name, kept] = (done['status'], done.get('error'), kind)
        self.assertEqual(wrong, {})


class Words(unittest.TestCase):
    def test_what_agy_says_is_not_what_the_bot_says(self):
        m = load(); result = lambda **r: json.dumps(dict(event='result', result=r))
        self.assertEqual(m.classify_error(ERROR), 'quota'); self.assertIn('額度已用完', m.antigravity_error(ERROR))
        said = m.parse_cli_output('antigravity', ERROR + '\n' + result(status='SUCCESS', response=ERROR)); self.assertEqual((said['isError'], said['content']), (False, ERROR))
        self.assertTrue(m.parse_cli_output('antigravity', 'loading\n')['unparsable'])
        said = m.parse_cli_output('antigravity', ERROR + '\n' + CODE); self.assertEqual((said['isError'], said['unparsable'], m.classify_error(said['error'])), (True, False, 'quota'))
        self.assertEqual(m.classify_error('the quota page was reached'), 'unknown')


if __name__ == '__main__': unittest.main()
