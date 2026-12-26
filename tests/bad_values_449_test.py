# -*- coding: utf-8 -*-
"""#449 #462 #450: a value of the wrong kind in the data file, or a save that fails, never stops Zook from opening, never leaves
a reply 執行中, never counts usage twice, and never leaves memory different from what the Bot was told."""
import http.client, importlib.util, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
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


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'backend' / file)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


server = load('zook_bad_values_server', 'server.py')
runtime = load('zook_bad_values_runtime', 'runtime.py')


def turn(i, c, o): return dict(input=i, cachedInput=c, output=o, model='m', costUsd=None)
def figures(u): return (u['input'], u['cachedInput'], u['output'])


class CodexTotals(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = server.Store(Path(self.temp.name) / 'data')

    def reply(self, thread, u, missing=(), job=None):
        seed = server.codex_seed(self.store, job, thread) if job else None
        mine = server.codex_turn_usage(self.store, thread, u, missing, seed)
        if job: job.update(status='completed', usage=dict(mine, provider='codex'))
        return figures(mine)

    def test_lost_totals_start_from_the_last_replys_thread_total(self):
        """① the last reply recorded only its own part: the next one starts from the thread's total then, not from that part."""
        jobs = self.store.data['jobs']
        for n, bad in ((1, None), (2, []), (3, ['x']), (4, 'x'), (5, {'t1': {'input': 'x'}})):
            jobs.clear(); self.store.data['codexTotals'] = {}
            for k in (1, 2):
                job = dict(id='j%d' % k, botId='b', chatId='c'); jobs.append(job)
                self.reply('t1', turn(1000 * k, 600 * k, 10 * k), job=job)
            if bad is None: self.store.data.pop('codexTotals')
            else: self.store.data['codexTotals'] = bad
            job = dict(id='j3', botId='b', chatId='c'); jobs.append(job)
            self.assertEqual(self.reply('t1', turn(3000, 1800, 30), job=job), (1000, 600, 10), bad)

    def test_a_kept_total_of_another_thread_is_not_a_start(self):
        job = dict(id='j1', botId='b', chatId='c', status='completed', usage=dict(turn(500, 0, 5), provider='codex', codexTotal=dict(input=500, cachedInput=0, output=5, thread='other')))
        self.store.data['jobs'].append(job)
        self.assertIsNone(server.codex_seed(self.store, dict(id='j2', botId='b', chatId='c'), 't1'))

    def test_a_figure_left_out_of_a_reset_is_never_counted_twice(self):
        """② a reset that left one figure out: that figure is not known, so it counts nothing until it is."""
        self.assertEqual(self.reply('t1', turn(9000, 5000, 90)), (9000, 5000, 90))
        self.assertEqual(self.reply('t1', turn(3000, 1000, 0), ('output',)), (3000, 1000, 0))  # reset, output left out
        self.assertEqual(self.reply('t1', turn(4000, 1600, 130)), (1000, 600, 0))  # not 130 again
        self.assertEqual(self.reply('t1', turn(5000, 2200, 140)), (1000, 600, 10))
        self.store.save(); self.assertEqual(server.Store(Path(self.temp.name) / 'data').data['codexTotals']['t1'], dict(input=5000, cachedInput=2200, output=140))
        self.reply('t2', turn(9000, 5000, 90)); self.reply('t2', turn(3000, 1000, 0), ('output',))
        self.assertEqual(self.reply('t2', turn(100, 50, 200)), (100, 50, 0))  # another reset while output is not known: it still counts nothing
        self.assertEqual(self.reply('t2', turn(200, 60, 210)), (100, 10, 10))


class DataFile(unittest.TestCase):
    def test_deleted_bots_of_another_kind_do_not_stop_zook_opening(self):
        """③ deletedBots as a string used to stop Zook in chats_adopt."""
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp) / 'data'; store = server.Store(folder); store.save(everything=True); store.chat_root().mkdir(exist_ok=True)
            self.assertEqual(json.loads((folder / 'swarmr.json').read_text()).get('layout'), server.CHAT_LAYOUT)  # so chats_adopt runs
            for bad in ('x', 5, {'a': 1}):
                data = json.loads((folder / 'swarmr.json').read_text()); data['deletedBots'] = bad
                (folder / 'swarmr.json').write_text(json.dumps(data))
                self.assertEqual(server.Store(folder).data['deletedBots'], [], bad)

    def test_every_backup_read_drops_the_cli_conversation(self):
        """#462 ②: restore and the automatic recovery both read a backup through backup_check; the next message goes from what Zook kept."""
        native = lambda: dict(session='s', preamble='abc', preambleFor='s')
        data = dict(bots=[dict(id='b1', name='N', chats=[dict(id='c1', native=native())])], deletedBots=[dict(id='b2', name='D', chats=[dict(id='c2', native=native())])], settings={})
        checked = server.backup_check(data)
        self.assertEqual([c for b in checked['bots'] + checked['deletedBots'] for c in b['chats'] if 'native' in c], [])

    def test_chat_native_of_another_kind_is_none(self):
        """#462 ①"""
        store = server.Store(Path(tempfile.mkdtemp()) / 'data'); bot = store.data['bots'][0]
        server.ensure_chats(bot); chat = bot['chats'][0]
        for bad in ('odd', [1], 5, None):
            chat['native'] = bad
            self.assertEqual(server.chat_native(store, dict(botId=bot['id'], chatId=chat['id'])), {}, bad)


class Memories(unittest.TestCase):
    """#450: a save that fails leaves memory as it was, so the Bot's failure is the truth."""
    def setUp(self):
        server.refresh_auto_status = lambda store, wait=False: None
        patcher = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1'}); patcher.start(); self.addCleanup(patcher.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = server.Store(Path(self.temp.name) / 'data')
        self.app = server.App(('127.0.0.1', 0), self.store, self.temp.name, 'token'); self.addCleanup(self.app.server_close)
        self.bot = self.store.data['bots'][0]

    def tool(self, name): return {s['name']: h for s, h, _ in self.app.app_tools(self.bot, runtime, origin='user')}[name]

    def test_a_failed_save_puts_memory_back(self):
        self.tool('zook_remember')({'content': '交貨日 4/18'})
        old = next(m for m in self.store.data['memories'] if m['content'] == '交貨日 4/18')
        before = json.dumps(self.store.data['memories'])
        with mock.patch.object(self.store, 'save', side_effect=OSError('disk full')):
            for name, args in (('zook_remember', {'content': '交貨日 5/2'}), ('zook_remember', {'content': '交貨日 5/2', 'replaces': old['id']}), ('zook_forget', {'content': '交貨日 4/18'})):
                with self.assertRaises(OSError, msg=name): self.tool(name)(args)
                self.assertEqual(json.dumps(self.store.data['memories']), before, name)


class InApp(unittest.TestCase):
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
        sent = self.req('POST', '/api/chat', {'botId': self.bot['id'], 'content': text})[1]; end = time.time() + 20
        while time.time() < end:
            job = self.req('GET', '/api/jobs/' + sent['jobId'])[1]
            if job['status'] != 'running': self.assertEqual(job['status'], 'completed', job.get('error')); return job
            time.sleep(0.1)
        self.fail('still 執行中')

    def native(self):
        data = json.loads((self.root / 'data/swarmr.json').read_text())
        return next(c for b in data['bots'] if b['id'] == self.bot['id'] for c in b.get('chats') or [] if 'native' in c), data

    def test_a_native_of_another_kind_does_not_hold_the_reply(self):
        """#462 ①"""
        self.say('一'); self.stop()
        chat, data = self.native(); chat['native'] = 'odd'
        (self.root / 'data/swarmr.json').write_text(json.dumps(data)); self.start()
        self.say('二')

    def test_a_restore_sends_the_whole_preamble_again(self):
        """#462 ②"""
        self.say('一'); old = self.req('POST', '/api/backups', {})[1]['name']
        self.assertTrue(self.native()[0]['native'].get('preamble'))
        self.assertEqual(self.req('POST', '/api/backups/%s/restore' % old, {})[0], 200)
        self.assertNotIn('"native"', (self.root / 'data/swarmr.json').read_text())  # a new CLI conversation, told everything


if __name__ == '__main__': unittest.main()
