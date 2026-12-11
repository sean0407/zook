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
        self.mine('t1', turn(1000, 600, 10))
        self.assertEqual(self.mine('t1', turn(2000, 1200, 0)), (1000, 600, 0))
        self.assertEqual(self.mine('t1', turn(3000, 1800, 30)), (1000, 600, 20))

    def test_the_last_running_total_of_one_run_counts(self):
        line = lambda n: json.dumps(dict(type='turn.completed', usage=dict(input_tokens=1000 * n, cached_input_tokens=600 * n, output_tokens=10 * n)))
        self.assertEqual(figures(self.m.parse_cli_output('codex', line(1) + '\n' + line(2))['usage']), (2000, 1200, 20))

    def test_threads_a_conversation_can_still_continue_are_kept(self):
        self.store.data['bots'].append(dict(id='b1', name='N', messages=[], chats=[dict(id='c1', native=dict(session='open'))]))
        self.mine('open', turn(1000, 600, 10))
        for i in range(600): self.mine('gone-%d' % i, turn(1, 0, 1))
        self.assertLessEqual(len(self.store.data['codexTotals']), 501)
        self.assertEqual(self.mine('open', turn(1500, 900, 15)), (500, 300, 5))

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


if __name__ == '__main__': unittest.main()
