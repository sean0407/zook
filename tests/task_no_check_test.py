# -*- coding: utf-8 -*-
"""驗收方式「不驗收」 in 任務引擎: finished work is done as it is, with no check of it, whichever way it got there; files it says it
handed in must still be there. The other ways of checking stay as they were."""
import json, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import resume_test, task_engine_test as base
from check_after_done_task_test import CHECK, handed
from task_engine_test import PLAN, WAKE, SUMMARY, create, done, load

NOTE = '依設定不驗收'
JS = (base.ROOT / 'frontend/js/35-groups.js').read_text(encoding='utf-8')


class NoCheckRun(base.TaskEngineTest):
    for _name in [n for n in dir(base.TaskEngineTest) if n.startswith('test_')]: locals()[_name] = None
    del _name
    autoaccept = False

    def mixed(self, mode):
        codex = self.req('POST', '/api/bots', {'name': '丁', 'provider': 'codex'})[1]  # another vendor that could check
        self.group = self.req('POST', '/api/groups', {'name': '混合', 'botIds': [self.bots['主持']['id'], self.bots['甲']['id'], codex['id']], 'hostId': self.bots['主持']['id'], 'checkMode': mode})[1]
        self.engine()

    def stats(self): return json.loads((self.root / 'data/swarmr.json').read_text(encoding='utf-8')).get('taskStats')

    def test_work_is_done_without_a_check(self):
        self.mixed('none')
        self.rules([{'match': PLAN, 'calls': [create(1, '甲')], 'reply': '分好了'}, {'match': CHECK, 'calls': []}, {'match': '=== 工作 1', 'calls': [done()]}, {'match': WAKE, 'reply': SUMMARY}])
        group = self.send(); task = group['taskRun']['tasks'][0]
        self.assertEqual((group['taskRun']['status'], task['status'], task['note'], len(task['attempts'])), ('done', 'done', NOTE, 1))
        self.assertEqual([r for r in self.runs() if CHECK in r['prompt']], [])
        self.assertFalse(self.stats())  # never counted as checked
        plan = next(r['prompt'] for r in self.runs() if r['match'] == PLAN)
        self.assertIn('設定不驗收', plan); self.assertNotIn('Zook 會請另一家模型的成員', plan); self.assertNotIn('先建立被查的工作', plan)
        self.assertIn(NOTE, next(m['content'] for m in group['messages'] if m.get('taskBoard')))

    def test_a_missing_file_still_goes_back_first(self):
        self.mixed('none')
        self.rules([{'match': PLAN, 'calls': [create(1, '甲')], 'reply': '分好了'}, {'match': CHECK, 'calls': []},
                    {'match': '這項工作上一次沒有完成', 'write': '報價單.xlsx', 'calls': [handed('補存好了。', ['報價單.xlsx'])]},
                    {'match': '=== 工作 1', 'calls': [handed('做好了。', ['報價單.xlsx'])]}, {'match': WAKE, 'reply': SUMMARY}])
        group = self.send(); task = group['taskRun']['tasks'][0]
        self.assertEqual((task['status'], task['failures'], len(task['attempts']), task['note']), ('done', 1, 2, NOTE))
        self.assertEqual([r for r in self.runs() if CHECK in r['prompt']], [])
        said = next(m['content'] for m in group['messages'] if m['role'] == 'system' and '找不到' in m['content'])
        self.assertIn('退回給它補存', said); self.assertNotIn('驗收', said)

    def test_the_default_still_checks(self):
        self.mixed('auto')
        self.rules([{'match': PLAN, 'calls': [create(1, '甲')], 'reply': '分好了'}, {'match': CHECK, 'calls': [{'name': 'zook_task_verdict', 'arguments': {'result': 'pass', 'reasons': '都對得上'}}]},
                    {'match': '=== 工作 1', 'calls': [done()]}, {'match': WAKE, 'reply': SUMMARY}])
        task = self.send()['taskRun']['tasks'][0]
        self.assertEqual((task['status'], task['verify']['verdict']), ('done', 'pass')); self.assertNotIn(NOTE, task.get('note') or '')
        self.assertEqual(len([r for r in self.runs() if CHECK in r['prompt']]), 1); self.assertTrue(self.stats())


class NoCheckAgain(unittest.TestCase):
    """The ways back into the check: 重試 and going on after a restart."""
    press = resume_test.TaskPickupTest.press

    def setUp(self):
        self.m = load(); self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = self.m.Store(Path(self.temp.name))
        self.store.data['bots'] = [dict(id='x', name='甲', provider='claude', messages=[])]
        self.store.data['jobs'] = [dict(id='j1', botId='x', groupId='g', messageId='m1', status='completed', content='', toolCalls=[], ranOn='claude')]

    def group(self, mode='none', files=(), need=None, status='running', state=None):
        task = dict(id='b', n=1, title='報價', assignee='x', status=state or status, failures=0, spec='做報價單', changes='files',
                    attempts=[dict(n=1, state='reported', outcome='succeeded', summary='做好了', files=list(files), jobId='j1', cli='claude')])
        if need is not None: task['verify'] = dict(state='waiting', need=need)
        run = dict(id='r', goal='報價', hostId='x', status='running', tasks=[task], gates=[], attempts=1)
        group = dict(id='g', name='小組', botIds=['x'], hostId='x', status='idle', checkMode=mode, messages=[dict(id='m1', role='assistant', botId='x', content='做好了', status='completed')], taskRun=run)
        self.store.data['groups'] = [group]
        return group, task

    def save(self, name):
        folder = self.m.group_files_dir(self.store, 'g'); folder.mkdir(parents=True, exist_ok=True); (folder / name).write_text('x')
        self.store.data['groups'][0].setdefault('fileInfo', {})[name] = dict(by='甲', byId='x')

    def pickup(self, group):
        self.m.task_recover(group, self.store); group['taskRun']['interrupted'] = self.m.NOW()
        app = type('App', (self.m.Resuming,), dict(task_resume=lambda self, g: None))(); app.store = self.store
        app.task_pickup(group)

    def test_a_retry_of_reported_work_finishes_it(self):
        group, task = self.group(state='cancelled')
        self.assertEqual(self.press(self.m, self.store, group, 'retry')[0], 202)
        self.assertEqual((task['status'], task['note'], task['failures']), ('done', NOTE, 0))
        group, task = self.group('auto', state='cancelled'); self.press(self.m, self.store, group, 'retry'); self.assertEqual(task['status'], 'verifying')

    def test_a_retry_with_a_missing_file_goes_back(self):
        for need in (None, {'報價單.xlsx': 'h'}):
            group, task = self.group(files=['報價單.xlsx'], need=need, state='cancelled'); self.press(self.m, self.store, group, 'retry')
            self.assertEqual((task['status'], task['failures'], task['missingFiles']), ('ready', 1, ['報價單.xlsx'])); self.assertIn('報價單.xlsx', task['feedback'])
            self.assertEqual(task['attempts'][-1]['state'], 'failed')  # it does the work again, not only this look
        self.save('報價單.xlsx')
        for need in (None, {'報價單.xlsx': 'h'}):
            group, task = self.group(files=['報價單.xlsx'], need=need, state='cancelled')
            group['fileInfo'] = {'報價單.xlsx': dict(by='甲', byId='x')}
            self.press(self.m, self.store, group, 'retry'); self.assertEqual(task['status'], 'done')

    def test_going_on_after_a_restart_finishes_it(self):
        group, task = self.group(); self.m.task_recover(group, self.store)
        self.assertNotIn('重新驗收', task['note'])
        group, task = self.group(); self.pickup(group); self.assertEqual((task['status'], task['note']), ('done', NOTE))
        group, task = self.group(status='verifying', need={}); self.pickup(group); self.assertEqual(task['status'], 'done')  # waiting for its check when this version came
        group, task = self.group('auto'); self.pickup(group); self.assertEqual(task['status'], 'verifying')

    def test_a_restart_never_repeats_an_outward_step_for_a_missing_file(self):
        self.store.data['jobs'][0]['toolCalls'] = [dict(name='gmail_send', category='external_write', status='completed')]
        group, task = self.group(files=['報價單.xlsx']); self.pickup(group)
        self.assertEqual(task['status'], 'stuck'); self.assertIn('對外', task['note'])

    def test_a_retry_of_a_reply_that_did_not_end_well_does_the_work_again(self):
        for ended in ('cancelled', 'failed'):
            self.store.data['jobs'][0].update(status=ended, toolCalls=[]); group, task = self.group(state='cancelled'); task['failures'] = 2
            self.assertEqual(self.press(self.m, self.store, group, 'retry')[0], 202)
            self.assertEqual((task['status'], task['failures'], task['attempts'][-1]['state']), ('ready', 1, 'failed'), ended); self.assertTrue(task['feedback'])
            self.store.data['jobs'][0]['toolCalls'] = [dict(name='gmail_send', category='external_write', status='completed')]
            group, task = self.group(state='cancelled'); self.press(self.m, self.store, group, 'retry')
            self.assertEqual(task['status'], 'stuck'); self.assertIn('對外', task['note'])  # not done twice by itself
            self.press(self.m, self.store, group, 'retry'); self.assertEqual(task['status'], 'ready')  # the user has seen why
            group, task = self.group('auto', state='cancelled'); self.press(self.m, self.store, group, 'retry'); self.assertEqual(task['status'], 'verifying')

    def test_a_restart_after_the_report_but_before_the_reply_ended_waits_for_the_user(self):
        for ended in ('cancelled', 'failed', 'running'):
            self.store.data['jobs'][0]['status'] = ended; group, task = self.group(); self.pickup(group)
            self.assertEqual((task['status'], task.get('cut'), task['note']), ('stuck', True, self.m.TASK_CUT_NOTE), ended)
            self.press(self.m, self.store, group, 'accept'); self.assertEqual(task['status'], 'done')
            group, task = self.group(); self.pickup(group); self.press(self.m, self.store, group, 'retry'); self.assertEqual(task['status'], 'ready')


@unittest.skipUnless(shutil.which('node'), 'node')
class NoCheckWords(unittest.TestCase):
    def test_the_form_says_what_happens(self):
        body = re.search(r'(?ms)^  function groupFormNote\(.*?^  }$', JS).group(0)
        code = "const state = {data: {settings: {}, bots: ['a', 'b'].map(id => ({id, provider: 'claude'}))}}, botFamily = b => b.provider, providerShort = String, splitNoHost = () => '', checkHint = () => '';\n" + body + """
class FormData { getAll() { return ['a', 'b']; } }
const say = check => { const parts = {}; groupFormNote({dataset: {}, elements: {mode: {value: 'auto'}, hostId: {value: 'a'}, checkMode: {value: check}}, querySelector: s => parts[s] = parts[s] || {hidden: true}}); return parts['[data-group-hint]'].textContent; };
console.log(JSON.stringify([say('none'), say('auto')]));"""
        none, auto = json.loads(subprocess.run(['node', '-e', code], capture_output=True, text=True, check=True).stdout)
        self.assertIn('不另外驗收', none); self.assertNotIn('跨家驗收', none)
        self.assertIn('別家成員驗收', auto); self.assertNotIn('不受「驗收方式」影響', auto)


if __name__ == '__main__': unittest.main()
