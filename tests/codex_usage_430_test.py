# -*- coding: utf-8 -*-
"""#430: a continued Codex conversation reports the whole thread's tokens so far; each reply is given only its own part."""
import http.client, importlib.util, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
# A fake codex that, like the real one, reports the thread's running total: every run adds 1000 input, 600 cached, 10 output.
CODEX = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]; here = os.path.dirname(sys.argv[0]); sys.stdin.read()
thread = a[a.index('resume') + 1] if 'resume' in a else 'thread-%d' % len(os.listdir(here))
path = os.path.join(here, 'total-' + thread); n = int(open(path).read()) + 1 if os.path.exists(path) else 1
open(path, 'w').write(str(n))
print(json.dumps(dict(type='thread.started', thread_id=thread)))
print(json.dumps(dict(type='item.completed', item=dict(type='agent_message', text='ok'))))
print(json.dumps(dict(type='turn.completed', usage=dict(input_tokens=1000 * n, cached_input_tokens=600 * n, output_tokens=10 * n))))
'''


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_430', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


def turn(i, c, o): return dict(input=i, cachedInput=c, output=o, model='m', costUsd=None)
def figures(u): return (u['input'], u['cachedInput'], u['output'])


class CodexTurnUsage(unittest.TestCase):
    def setUp(self):
        self.m = load(); self.temp = tempfile.TemporaryDirectory(); self.store = self.m.Store(Path(self.temp.name) / 'data')

    def tearDown(self): self.temp.cleanup()

    def mine(self, thread, u): return figures(self.m.codex_turn_usage(self.store, thread, u))

    def test_each_message_counts_only_what_it_added(self):
        self.assertEqual(self.mine('t1', turn(1000, 600, 10)), (1000, 600, 10))  # the first message is the whole thread
        self.assertEqual(self.mine('t1', turn(2500, 1500, 30)), (1500, 900, 20))
        self.assertEqual(self.mine('t1', turn(4000, 2400, 45)), (1500, 900, 15))
        self.assertEqual(self.mine('t2', turn(800, 0, 5)), (800, 0, 5))  # a new thread starts from nothing
        self.assertEqual(self.mine('t1', turn(5000, 3000, 50)), (1000, 600, 5))  # the other thread did not disturb this one

    def test_a_total_that_went_down_counts_what_it_reported(self):
        self.mine('t1', turn(9000, 5000, 90))
        self.assertEqual(self.mine('t1', turn(3000, 1000, 120)), (3000, 1000, 120))  # reset or compacted
        self.assertEqual(self.mine('t1', turn(4000, 1600, 130)), (1000, 600, 10))  # and it goes on from there

    def test_a_missing_figure_is_not_a_reset(self):
        """(1000,600,10) → one figure left out → (3000,1800,30): the three replies add up to the thread's total, never more."""
        for left_out, raw in (('input', 'input_tokens'), ('cachedInput', 'cached_input_tokens'), ('output', 'output_tokens')):
            counted = [0, 0, 0]
            for n in (1, 2, 3):
                u = dict(input_tokens=1000 * n, cached_input_tokens=600 * n, output_tokens=10 * n)
                if n == 2: u.pop(raw)
                parsed = self.m.parse_cli_output('codex', json.dumps(dict(type='turn.completed', usage=u)))
                self.assertEqual(parsed['usageMissing'], [left_out] if n == 2 else [])
                counted = [x + y for x, y in zip(counted, figures(self.m.codex_turn_usage(self.store, 'miss-' + left_out, parsed['usage'], parsed['usageMissing'])))]
            self.assertEqual(tuple(counted), (3000, 1800, 30), left_out)

    def test_a_missing_figure_counts_nothing_and_the_next_catches_up(self):
        mine = lambda u, missing=(): figures(self.m.codex_turn_usage(self.store, 't1', u, missing))
        self.assertEqual(mine(turn(1000, 600, 10)), (1000, 600, 10))
        self.assertEqual(mine(turn(0, 1200, 20), ('input',)), (0, 600, 10))  # input left out: not a reset
        self.assertEqual(mine(turn(3000, 1800, 30)), (2000, 600, 10))  # 3000 in all, never more
        self.assertEqual(mine(turn(4000, 0, 40), ('cachedInput',)), (1000, 0, 10))
        self.assertEqual(mine(turn(5000, 3000, 0), ('output',)), (1000, 1200, 0))
        self.assertEqual(mine(turn(6000, 3600, 60)), (1000, 600, 20))

    def test_totals_of_the_wrong_shape_never_stop_a_reply(self):
        for bad in ([], 'x', None, 5, {'t1': [1]}, {'t1': 'x'}, {'t1': {'input': 'x', 'output': None}}, {'t1': {'input': -5, 'cachedInput': True, 'output': 1}}):
            self.store.data['codexTotals'] = bad
            self.assertEqual(self.mine('t1', turn(1000, 600, 10)), (1000, 600, 10), bad)
            self.assertEqual(self.mine('t1', turn(1500, 900, 15)), (500, 300, 5), bad)
        for bad in ([], 'x', None, {'t1': [1]}):
            data = dict(bots=[], settings={}, codexTotals=bad)
            self.assertIsInstance(self.m.backup_check(data)['codexTotals'], dict)  # a backup with them is put right when read
            (Path(self.temp.name) / 'data/swarmr.json').write_text(json.dumps(dict(bots=[], settings={}, jobs=[], codexTotals=bad)))
            self.assertIsInstance(self.m.Store(Path(self.temp.name) / 'data').data['codexTotals'], dict)  # and so is the data file

    def test_a_figure_that_is_not_a_count_is_missing(self):
        parsed = self.m.parse_cli_output('codex', json.dumps(dict(type='turn.completed', usage=dict(input_tokens=True, cached_input_tokens=-3, output_tokens='9'))))
        self.assertEqual((figures(parsed['usage']), parsed['usageMissing']), ((0, 0, 0), ['input', 'cachedInput', 'output']))
        self.assertIs(type(self.m.codex_turn_usage(self.store, 't1', parsed['usage'], parsed['usageMissing'])['input']), int)

    def test_the_last_running_total_of_one_run_counts(self):
        line = lambda n: json.dumps(dict(type='turn.completed', usage=dict(input_tokens=1000 * n, cached_input_tokens=600 * n, output_tokens=10 * n)))
        self.assertEqual(figures(self.m.parse_cli_output('codex', line(1) + '\n' + line(2))['usage']), (2000, 1200, 20))

    def test_threads_a_conversation_can_still_continue_are_kept(self):
        self.store.data['bots'].append(dict(id='b1', name='N', messages=[], chats=[dict(id='c1', native=dict(session='open')), dict(id='c2', native='odd'), 'odd']))
        self.store.data['deletedBots'] = [dict(id='b2', name='D', chats=[dict(id='c3', native=dict(session='aside'))]), 'odd']  # a deleted Bot can be brought back and go on
        self.mine('open', turn(1000, 600, 10)); self.mine('aside', turn(1000, 600, 10))
        for i in range(600): self.mine('gone-%d' % i, turn(1, 0, 1))
        self.assertEqual(len(self.store.data['codexTotals']), 500); self.assertNotIn('gone-0', self.store.data['codexTotals'])
        self.assertEqual(self.mine('open', turn(1500, 900, 15)), (500, 300, 5))
        self.assertEqual(self.mine('aside', turn(1500, 900, 15)), (500, 300, 5))

    def test_no_thread_id_counts_what_it_reported(self):
        self.assertEqual(self.mine('', turn(1000, 600, 10)), (1000, 600, 10))
        self.assertEqual(self.mine('', turn(2000, 1200, 20)), (2000, 1200, 20))
        self.assertNotIn('', self.store.data.get('codexTotals') or {})

    def test_totals_survive_a_restart(self):
        self.mine('t1', turn(1000, 600, 10)); self.store.save()
        self.store = self.m.Store(Path(self.temp.name) / 'data')
        self.assertEqual(self.mine('t1', turn(2500, 1500, 30)), (1500, 900, 20))


class CodexUsageInApp(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir(); (self.root / 'home').mkdir()
        cli = self.root / 'bin/codex'; cli.write_text(CODEX); cli.chmod(0o755)
        self.env = dict(os.environ, HOME=str(self.root / 'home'), PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_CLI_DIRS=str(self.root / 'bin'), ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0')
        self.start(); self.bot = self.req('POST', '/api/bots', {'name': 'N', 'provider': 'codex'})[1]

    def start(self):
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def stop(self): self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close(); self.proc.stderr.close()

    def tearDown(self): self.stop(); self.temp.cleanup()

    def req(self, method, path, body=None):
        c = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20); c.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        r = c.getresponse(); d = r.read(); c.close(); return r.status, json.loads(d)

    def say(self, text):
        sent = self.req('POST', '/api/chat', {'botId': self.bot['id'], 'content': text})[1]; end = time.time() + 40
        while time.time() < end:
            job = self.req('GET', '/api/jobs/' + sent['jobId'])[1]
            if job['status'] != 'running': self.assertEqual(job['status'], 'completed', job.get('error')); return job
            time.sleep(0.1)
        self.fail('no reply')

    def test_each_reply_and_the_budget_count_that_reply_only(self):
        for text in ('一', '二', '三'): self.assertEqual(figures(self.say(text)['usage']), (1000, 600, 10))
        self.stop(); self.start()  # Zook restarted: the thread's total is still known
        self.assertEqual(figures(self.say('四')['usage']), (1000, 600, 10))
        spend = json.loads((self.root / 'data/swarmr.json').read_text())['spend']
        self.assertEqual(sum(v for month in spend.values() for v in month.values()), 4 * 1010)  # input + output of each reply


    def test_a_restore_keeps_this_macs_totals(self):
        self.say('一'); old = self.req('POST', '/api/backups', {})[1]['name']
        self.say('二'); self.say('三'); totals = json.loads((self.root / 'data/swarmr.json').read_text())['codexTotals']
        self.assertEqual(self.req('POST', '/api/backups/%s/restore' % old, {})[0], 200)
        saved = json.loads((self.root / 'data/swarmr.json').read_text())
        self.assertEqual([c for b in saved['bots'] for c in b.get('chats') or [] if c.get('native')], [])  # the next message goes from what Zook kept
        self.assertEqual(saved['codexTotals'], totals); self.assertEqual(figures(self.say('四')['usage'])[2], 10)

    def test_totals_of_the_wrong_shape_in_the_data_file(self):
        self.say('一'); self.stop()
        data = json.loads((self.root / 'data/swarmr.json').read_text()); data['codexTotals'] = []
        (self.root / 'data/swarmr.json').write_text(json.dumps(data)); self.start()
        self.assertEqual(self.say('二')['status'], 'completed')


    def test_a_thread_from_before_this_change_starts_from_its_last_reply(self):
        self.say('一'); self.say('二'); self.stop()
        data = json.loads((self.root / 'data/swarmr.json').read_text()); data.pop('codexTotals')
        last = [j for j in data['jobs'] if j.get('usage')][-1]; last['usage'].update(input=2000, cachedInput=1200, output=20)  # as an older Zook recorded it: the whole thread
        (self.root / 'data/swarmr.json').write_text(json.dumps(data)); self.start()
        self.assertEqual(figures(self.say('三')['usage']), (1000, 600, 10))


if __name__ == '__main__': unittest.main()
