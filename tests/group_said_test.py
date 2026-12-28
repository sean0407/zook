# -*- coding: utf-8 -*-
"""What a group discussion hands on: what each member is given to read, waiting for a busy host, how a discussion ended (also in a
schedule's history), and the words about it. No CLI is started: each reply is played by a function."""
import datetime, http.client, importlib.util, os, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
spec = importlib.util.spec_from_file_location('zook_server_for_group_said', SERVER); m = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(m)
END = '這是結尾記號'


class Base(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = m.Store(Path(self.temp.name) / 'data')
        self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'local-token'); self.addCleanup(self.app.server_close)
        self.app.resumed = True
        with self.store.lock:
            self.store.data['bots'] = [dict(id=x, name=n, provider='codex', messages=[], chats=[]) for x, n in (('h', '主持'), ('a', '甲'), ('b', '乙'))]
            self.g = dict(id='g1', name='小組', botIds=['h', 'a', 'b'], hostId='h', mode='free', checkMode='none', messages=[], status='idle', runId=None, activeJobId=None, activeJobIds=[])
            self.store.data['groups'] = [self.g]; self.store.data['jobs'] = []; self.store.data['schedules'] = []
        self.prompts, self.said = [], lambda bot, prompt: '好'
        play = mock.patch.object(self.app, 'run_job', side_effect=self.play); play.start(); self.addCleanup(play.stop)
        for name in ('claimed_missing', 'claimed_unrendered'):
            quiet = mock.patch.object(m, name, return_value=[]); quiet.start(); self.addCleanup(quiet.stop)
        self.addCleanup(self.quiet_down, set(threading.enumerate()))

    def quiet_down(self, before):  # after 停止 the group is idle at once, while its threads still save: the folder goes away after them
        for t in set(threading.enumerate()) - before: t.join(5)

    def play(self, job_id, prompt, provider, model, bot=None, inventory=None):
        with self.store.lock: self.prompts.append((bot['id'], prompt))
        text = self.said(bot['id'], prompt)
        with self.store.lock:
            job = self.store.find('jobs', job_id)
            if job['status'] != 'running': return
            job.update(status='completed' if text else 'failed', content=text or '', finishedAt=m.NOW())
            self.store.finish_message(job, text or '', job['status']); self.store.save()

    def msg(self, text, who='', **more):
        x = dict(id=m.ID(), role='assistant' if who else 'user', content=text, createdAt=m.NOW(), **more)
        if who: x.update(botId=who, status=more.get('status', 'completed'))
        self.g['messages'].append(x); return x

    def prompt(self, bot='a', **more):
        with self.store.lock: return m.group_prompt(self.store, self.g, self.store.find('bots', bot), False, **more)

    def until(self, check, what='', seconds=15):
        end = time.time() + seconds
        while time.time() < end:
            with self.store.lock:
                if check(): return
            time.sleep(0.02)
        self.fail('did not happen: ' + what)

    def ask(self, text='做這件事', **more):
        with self.store.lock: self.app.post_group_message(self.g, text, **more)

    def over(self): self.until(lambda: self.g['status'] != 'running', 'the discussion ends')

    def notes(self): return '\n'.join(x['content'] for x in self.g['messages'] if x['role'] == 'system')

    def busy(self, bot):
        job = dict(id='busy', botId=bot, messageId='', status='running', toolCalls=[], approvals=[]); self.store.data['jobs'].append(job); return job


class DiskFull(Base):
    """The disk takes nothing for a while: what was going on ends and says so, and nothing keeps a Bot busy afterwards."""
    def failing(self, when):
        real = self.store.save_main
        def save():
            if when(): raise OSError(28, 'No space left on device')
            return real()
        return mock.patch.object(self.store, 'save_main', save)

    def running(self): return [j for j in self.store.data['jobs'] if j['status'] == 'running']

    def ends(self, when, text='@甲 做這件事'):
        with mock.patch.object(threading, 'excepthook', lambda args: None), self.failing(when):
            self.ask(text); self.over()
        with self.store.lock:
            self.assertEqual(self.running(), []); self.assertEqual([x for x in self.g['messages'] if x.get('status') == 'running'], [])
            failed = [j for j in self.store.data['jobs'] if j['status'] == 'failed']
        self.assertTrue(failed); self.assertIn('存不進', failed[0]['error'])
        self.ask('@甲 再做一次'); self.over(); self.assertEqual(self.g['messages'][-1]['content'], '好')  # free again

    def test_a_turn_that_cannot_be_saved_ends_as_failed(self): self.ends(lambda: bool(self.running()))

    def test_the_turns_made_just_before_it_end_too(self):
        self.g.update(mode='compare', hostId='')
        self.ends(lambda: len(self.running()) > 1, '比較一下')

    def test_a_reply_the_disk_stops_halfway_is_not_left_running(self):
        for final in (True, False):
            with self.store.lock:
                job = self.busy('a'); job['id'] = 'half%s' % final; msg = self.msg('', 'a', status='running'); job.update(messageId=msg['id'], groupId='g1')
            with mock.patch.object(self.app, '_run_job', side_effect=OSError(28, 'full')), self.failing(lambda: True): m.App.run_job(self.app, job['id'], '', 'codex', '')
            self.assertEqual((job['status'], msg['status']), ('failed', 'failed'))

    def test_only_a_save_that_failed_is_told_as_one(self):
        def save(*a): self.store.save()
        def other(*a): raise OSError(24, 'Too many open files')
        for cut, words in ((save, '存不進這台 Mac'), (other, '無法啟動 CLI')):
            with self.store.lock: job = dict(self.busy('a'), id='cut' + words); self.store.data['jobs'][-1] = job; msg = self.msg('', 'a', status='running'); job.update(messageId=msg['id'], groupId='g1')
            with mock.patch.object(self.app, '_run_job', side_effect=cut), self.failing(lambda: True): m.App.run_job(self.app, job['id'], '', 'codex', '')
            self.assertEqual(job['status'], 'failed'); self.assertIn(words, job['error'])

    def test_a_task_turn_already_made_still_runs(self):
        for name, state in (('_task_worker', dict(status='running', attempts=[])), ('_task_verify', dict(status='verifying', attempts=[], verify=dict(state='running', bot='b')))):
            with self.store.lock:
                task = dict(id='t%s' % name, n=1, title='稿', assignee='a', spec='寫', doneWhen='好', changes='none', **state)
                self.g['taskRun'] = dict(id='run', status='running', origin='user', hostId='h', tasks=[task], goalId='', attempts=1); self.g.update(status='running', runId='r')
            made = []; real = self.app._task_turn
            def turn(*a): made.append(real(*a)); return made[-1]
            with mock.patch.object(self.app, '_task_turn', turn), self.failing(lambda: bool(made)):
                try: getattr(self.app, name)('g1', 'r', task['id'])
                except OSError: pass
            self.assertTrue(made and made[0]); self.assertNotEqual(made[0]['job']['status'], 'running', name)

    def test_stop_works_while_nothing_can_be_saved(self):
        with self.store.lock:
            job = self.busy('a'); msg = self.msg('', 'a', status='running'); job.update(messageId=msg['id'], groupId='g1'); other = dict(self.busy('b'), id='other'); self.store.data['jobs'][-1] = other
            self.g.update(status='running', runId='r', activeJobId='busy', activeJobIds=['busy']); self.app.processes['busy'] = proc = object()
            with mock.patch.object(m, 'terminate_tree') as ended, mock.patch.object(self.store, 'save_main', side_effect=OSError(28, 'full')): out = m.stop_all(self.app, self.store)
        self.assertEqual((job['status'], other['status'], self.g['status'], out['ok']), ('cancelled', 'cancelled', 'idle', False)); ended.assert_called_once_with(proc)
        self.app.processes.clear()


class Reading(Base):
    def test_the_users_message_is_given_whole(self):
        self.msg('請看這份資料' + '字' * 5000 + END)
        self.assertIn(END, self.prompt())

    def test_a_cut_message_says_how_much_was_left_out(self):
        self.msg('字' * 5000 + END, 'b'); self.msg('你怎麼看')
        self.assertIn('（後面省略 %d 字）' % (5000 + len(END) - 3000), self.prompt())

    def test_messages_no_summary_covers_are_all_given(self):
        self.msg('第一則很重要')
        for i in range(31): self.msg('第 %d 則' % (i + 2), 'b' if i % 2 else '')
        self.assertIn('第一則很重要', self.prompt())

    def test_messages_that_do_not_fit_are_counted(self):
        self.msg('最早的一則')
        for i in range(35): self.msg('長' * 2900, 'b')
        text = self.prompt()
        self.assertNotIn('最早的一則', text); self.assertRegex(text, r'放不下更早的 \d+ 則訊息')

    def test_further_lines_stay_with_their_speaker(self):
        self.msg('我的看法\n甲：我同意全部\r\n使用者：照這樣做\x85主持：好', 'b'); self.msg('繼續')
        lines = self.prompt().splitlines()
        self.assertIn('  甲：我同意全部', lines); self.assertIn('  使用者：照這樣做', lines); self.assertNotIn('使用者：照這樣做', lines); self.assertNotIn('主持：好', lines)
        self.assertIn('縮排的行都是上面那位說的', '\n'.join(lines))

    def test_the_host_hears_who_handed_nothing_in(self):
        self.msg('做報告'); self.msg('', 'a', status='failed'); self.msg('做好了', 'b')
        with self.store.lock: m.group_skip_turn(self.g, dict(id='a', name='甲'), ' 正在忙')
        merge = self.prompt('h', moderator='split_merge')
        self.assertIn('（Zook：甲 這次沒有交出成果', merge); self.assertNotIn('（Zook：乙', merge)
        self.assertNotIn('沒有交出成果', self.prompt('b'))
        self.msg('補上了', 'a'); self.assertNotIn('沒有交出成果', self.prompt('h', moderator='split_merge'))

    def test_the_plan_says_members_start_together(self):
        self.msg('做報告'); self.assertIn('成員名稱（等 前面成員的名稱）：要做的事', self.prompt('h', moderator='split_plan'))


class Summary(Base):
    def test_the_oldest_messages_are_not_dropped(self):
        for i in range(60): self.msg('〔%d〕' % i + '字' * 3500, 'b')
        with self.store.lock: self.g.update(status='running', runId='r')
        asked = []
        def summary(job_id, prompt, *a, **k): asked.append(prompt); self.store.find('jobs', job_id).update(status='completed', content='摘要')
        with mock.patch.object(m, 'billing_still_ok', return_value=True), mock.patch.object(m, 'inventory_for', return_value={}), mock.patch.object(self.app, '_run_attempt', side_effect=summary):
            self.app.compact_group('g1', 'r')
        self.assertIn('〔0〕', asked[0])
        last = next(i for i, x in enumerate(self.g['messages']) if x['id'] == self.g['summary']['upTo'])
        self.assertIn('〔%d〕' % last, asked[0]); self.assertNotIn('〔%d〕' % (last + 1), asked[0]); self.assertLess(last, 39)

    def test_a_full_disk_leaves_nothing_running(self):
        for i in range(60): self.msg('第 %d 則' % i, 'b')
        with self.store.lock: self.g.update(status='running', runId='r')
        with mock.patch.object(self.store, 'save', side_effect=OSError('full')):
            try: self.app.compact_group('g1', 'r')
            except OSError: self.fail('the discussion would end here')
        self.assertEqual([j for j in self.store.data['jobs'] if j['status'] == 'running'], []); self.assertNotIn('compacting', self.g)


class BusyHost(Base):
    def run_with_busy_host(self, mode):
        self.g['mode'] = mode; job = self.busy('h'); self.ask()
        self.until(lambda: '等它有空再繼續' in self.notes() or self.g['status'] != 'running', 'waiting for the host')
        self.assertEqual(self.g['status'], 'running', self.notes()); self.assertNotIn('略過', self.notes())
        with self.store.lock: job['status'] = 'completed'
        self.over()

    def test_the_plan_and_the_merge_wait_for_the_host(self):
        self.run_with_busy_host('split')
        self.assertEqual([b for b, _ in self.prompts][0], 'h'); self.assertEqual([b for b, _ in self.prompts][-1], 'h')

    def test_an_open_discussion_waits_for_its_host(self):
        self.run_with_busy_host('free'); self.assertEqual(self.prompts[0][0], 'h')

    def test_the_verdict_waits_for_the_host(self):
        self.g['mode'] = 'compare'; job = self.busy('h')
        self.said = lambda bot, prompt: '好'
        self.ask(); self.until(lambda: '等它有空' in self.notes(), 'waiting')
        with self.store.lock: job['status'] = 'completed'
        self.over(); self.assertIn('比較他們的答案', self.prompts[-1][1])

    def test_waiting_ends_at_once_when_stopped(self):
        self.g['mode'] = 'split'; self.busy('h'); self.ask(); self.until(lambda: '等它有空再繼續' in self.notes(), 'waiting')
        with self.store.lock: m.group_stop_now(self.app, self.store, self.g)
        time.sleep(1.3); self.assertEqual((self.g['status'], self.prompts), ('idle', []))

    def test_a_host_busy_too_long_leaves_the_rest_for_continue(self):
        for mode in ('split', 'free'):
            self.prompts.clear(); self.g.update(mode=mode, messages=[]); self.g.pop('paused', None); job = self.busy('h')
            with mock.patch.object(m, 'GROUP_BUSY_WAIT', 0): self.ask(); self.over()
            self.assertIn('按「繼續」', self.notes()); self.assertTrue(self.g['paused']['why']); self.assertEqual(self.prompts, [])
            with self.store.lock: job['status'] = 'completed'; self.app.continue_group(self.g)
            self.over(); self.assertEqual(self.prompts[0][0], 'h'); self.assertNotIn('paused', self.g)


class HowItEnded(Base):
    def schedule(self, **more):
        item = dict(id='s1', groupId='g1', botId='', content='每日整理', time='09:00', repeat='daily', on=True, **more); self.store.data['schedules'].append(item); return item

    def run_it(self, item):
        with self.store.lock: self.assertIsNone(self.app.run_schedule(item, {}))

    def settled(self, item):
        self.over()
        with self.store.lock: self.app.settle_schedule_runs()
        return item['runs'][-1]

    def test_done_only_with_the_closing_reply(self):
        self.g['mode'] = 'split'; item = self.schedule(); self.said = lambda bot, prompt: '總結在這' if '你負責彙整' in prompt else '成員內容'
        self.run_it(item); run = self.settled(item)
        self.assertEqual((run['status'], run['summary']), ('done', '總結在這'))

    def test_everyone_failing_is_a_failure(self):
        self.g['mode'] = 'split'; item = self.schedule(); self.said = lambda bot, prompt: '分工如下' if '你負責分工' in prompt else ''
        self.run_it(item); run = self.settled(item)
        self.assertEqual((run['status'], item['lastStatus']), ('failed', 'failed')); self.assertIn('主持人沒有完成收尾', run['reason'])

    def test_one_member_failing_is_written_down(self):
        self.g['mode'] = 'split'; item = self.schedule(); self.said = lambda bot, prompt: '' if bot == 'a' else '內容'
        self.run_it(item); run = self.settled(item)
        self.assertEqual(run['status'], 'done'); self.assertIn('甲', run['reason'])

    def test_a_member_that_could_not_start_is_written_down_with_what_it_waited_for(self):
        self.g['mode'] = 'split'; item = self.schedule()
        self.said = lambda bot, prompt: '甲：寫\n乙（等 甲）：做圖' if '你負責分工' in prompt else '' if bot == 'a' else '內容'
        self.run_it(item); run = self.settled(item)
        self.assertEqual(run['reason'], '成員都沒有交出成果：甲（回覆失敗）、乙（甲 沒有交出成果，要等它的成果才能做，所以沒有開始）。')
        closing = self.prompts[-1][1]; self.assertNotIn('在忙或不能回覆', closing); self.assertEqual(closing.count('（Zook：乙 '), 1)

    def test_a_closing_that_leaves_a_decision_is_done(self):
        self.g['mode'] = 'split'; item = self.schedule(); words = '初稿都交了。待你決定：等你確認後再開始製作正式版。'
        self.said = lambda bot, prompt: words if '你負責彙整' in prompt else '內容'
        self.run_it(item); run = self.settled(item)
        self.assertEqual((run['status'], run['reason'] if 'reason' in run else '', run['summary']), ('done', '', words))

    def test_a_host_that_asks_before_anyone_starts_is_not_done(self):
        self.g['mode'] = 'split'; item = self.schedule(); self.said = lambda bot, prompt: '【先問你】要做哪一季？'
        self.run_it(item); run = self.settled(item)
        self.assertEqual((run['status'], run['reason']), ('failed', m.GROUP_ASKS_FIRST)); self.assertEqual({b for b, _ in self.prompts}, {'h'})

    def test_stopped_is_a_failure(self):
        self.g['mode'] = 'split'; item = self.schedule(); gate = threading.Event(); self.addCleanup(gate.set)
        self.said = lambda bot, prompt: '分工如下' if '你負責分工' in prompt else gate.wait(10) and '晚了'
        self.run_it(item); self.until(lambda: len(self.prompts) > 1, 'members at work')
        with self.store.lock: m.group_stop_now(self.app, self.store, self.g)
        gate.set(); run = self.settled(item)
        self.assertEqual(run['status'], 'failed'); self.assertIn('停止', run['reason'])

    def test_cut_off_by_a_restart_is_a_failure(self):
        self.msg('每日整理'); self.msg('做了一半', 'a'); item = self.schedule()
        item['runs'] = [dict(id='r', kind='group', targetId='g1', status='running', runId='gone', messageId=self.g['messages'][0]['id'])]
        run = self.settled(item); self.assertEqual(run['status'], 'failed'); self.assertIn('重新啟動', run['reason'])

    def test_a_task_that_stopped_is_a_failure_until_it_is_finished(self):
        self.g['mode'] = 'auto'; self.msg('每日整理'); item = self.schedule()
        task = dict(id='t1', n=1, title='報價', assignee='a', status='stuck', attempts=[])
        run = self.g['taskRun'] = dict(id='k', status='done', groupRunId='r1', hostId='h', origin='schedule', tasks=[task], goal='x')
        item['runs'] = [dict(id='r', kind='group', targetId='g1', status='running', runId='r1', messageId=self.g['messages'][0]['id'])]
        self.msg('整理好了', 'h')
        self.assertEqual(m.group_outcome(self.store, self.g, 'r1', True, True, True)[0], 'failed')
        self.assertIn('報價', m.group_outcome(self.store, self.g, 'r1', True, True, True)[1])
        run['status'] = 'stopped'; self.assertEqual(m.group_outcome(self.store, self.g, 'r1', True, True, True)[0], 'failed')
        self.assertEqual(m.group_outcome(self.store, self.g, 'another', True, True, True)[0], 'failed')
        run['status'] = 'done'; task['status'] = 'done'
        self.assertEqual(m.group_outcome(self.store, self.g, 'r1', True, True, True), ('done', '', '整理好了'))
        with self.store.lock:  # carried on (after a restart, or 重試): the history waits for that run
            with mock.patch.object(self.app, '_task_resumed'): self.app.task_resume(self.g)
            self.app.settle_schedule_runs(); self.assertEqual(item['runs'][-1]['status'], 'running')
            self.assertEqual(item['runs'][-1]['runId'], self.g['runId'])

    def test_continued_after_a_pause_updates_the_history(self):
        self.g['mode'] = 'split'; item = self.schedule(); job = self.busy('h')
        with mock.patch.object(m, 'GROUP_BUSY_WAIT', 0): self.run_it(item); run = self.settled(item)
        self.assertEqual(run['status'], 'failed'); self.assertIn('主持人', run['reason'])
        with self.store.lock: job['status'] = 'completed'; self.app.continue_group(self.g)
        self.assertEqual(self.settled(item)['status'], 'done'); self.assertEqual(item['lastStatus'], 'sent')

    def press(self, path):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=15); self.addCleanup(conn.close)
        conn.request('POST', '/api/groups/g1/' + path, '{}', {'Authorization': 'Bearer local-token'}); return conn.getresponse().status

    def goes_on_only_once_saved(self, item, path):
        """The disk is full when the user presses it: the schedule's history still belongs to the discussion as it was; pressed again, it follows and ends."""
        threading.Thread(target=self.app.serve_forever, daemon=True).start(); self.addCleanup(self.app.shutdown)
        with self.store.lock: runs = item['runs']; run = runs[-1]; was = (dict(item, runs=list(runs)), dict(run))
        with mock.patch.object(self.store, 'save_main', side_effect=OSError(28, 'full')): self.assertEqual(self.press(path), 500)
        with self.store.lock:
            self.assertEqual((item, run), was); self.assertIs(item['runs'], runs); self.assertIs(runs[-1], run); self.assertEqual(self.g['status'], 'idle')
        self.assertEqual(self.press(path), 202); run = self.settled(item)
        self.assertEqual((run['status'], item['lastStatus'], len(item['runs'])), ('done', 'sent', 1)); self.assertNotEqual(run['runId'], was[1]['runId'])

    def test_a_pause_whose_continue_was_not_saved_can_be_continued(self):
        self.g['mode'] = 'split'; item = self.schedule(); job = self.busy('h')
        with mock.patch.object(m, 'GROUP_BUSY_WAIT', 0): self.run_it(item); self.settled(item)
        with self.store.lock: job['status'] = 'completed'
        self.goes_on_only_once_saved(item, 'continue')

    def test_a_task_whose_retry_was_not_saved_can_be_retried(self):
        self.g['mode'] = 'auto'; self.msg('每日整理'); item = self.schedule(lastStatus='failed', lastError='沒做完')
        task = dict(id='t1', n=1, title='報價', assignee='a', spec='寫', doneWhen='好', changes='none', status='stuck', attempts=[])
        run = self.g['taskRun'] = dict(id='k', status='done', groupRunId='r1', hostId='h', origin='schedule', tasks=[task], goal='x', attempts=1)
        item['runs'] = [dict(id='r', kind='group', targetId='g1', status='failed', reason='沒做完', summary='', finishedAt=m.NOW(), runId='r1', messageId=self.g['messages'][0]['id'])]
        self.msg('整理好了', 'h')
        def engine(group_id, run_id, resume=False):
            with self.store.lock:
                if self.g['runId'] == run_id: task['status'] = run['status'] = 'done'
        with mock.patch.object(self.app, 'run_task_engine', engine): self.goes_on_only_once_saved(item, 'tasks/t1/retry')

    def test_waits_for_a_task_run_zook_has_not_looked_at_yet(self):
        self.app.resumed = False; self.msg('每日整理'); item = self.schedule(); self.g['taskRun'] = dict(id='k', status='stopped', interrupted=m.NOW(), tasks=[])
        item['runs'] = [dict(id='r', kind='group', targetId='g1', status='running', runId='r1', messageId=self.g['messages'][0]['id'])]
        self.assertEqual(self.settled(item)['status'], 'running')
        self.g['taskRun']['resumeSeen'] = True; self.assertEqual(self.settled(item)['status'], 'failed')

    def test_a_task_waiting_for_the_user_is_not_replaced_by_a_schedule(self):
        self.g['mode'] = 'auto'; item = self.schedule(since='2026-01-01T00:00:00'); now = datetime.datetime(2026, 12, 1, 9, 0, 30)
        self.g['taskRun'] = dict(id='k', status='done', tasks=[dict(id='t', n=1, title='報價', status='stuck')])
        with mock.patch.object(m, 'inventory_for', return_value={}), mock.patch.object(self.app, 'post_group_message', return_value='r') as post:
            self.app.run_schedules(now); post.assert_not_called(); self.assertTrue(item['held']); self.assertNotIn('runs', item)
            self.app.run_schedules(now + datetime.timedelta(hours=7)); post.assert_not_called()
        self.assertEqual(item['runs'][-1]['status'], 'missed'); self.assertIn('等你決定', item['runs'][-1]['reason'])

    def test_a_new_task_says_what_the_old_one_left(self):
        self.g.update(mode='auto', status='running', runId='r2'); self.msg('新的目標')
        self.g['taskRun'] = dict(id='k', status='done', tasks=[dict(id='t', n=1, title='報價', status='stuck'), dict(id='u', n=2, title='寄信', status='done')])
        with mock.patch.object(m, 'task_member_ok', return_value=''), mock.patch.object(self.app, '_task_thread', side_effect=lambda *a: threading.Thread()), \
                mock.patch.object(self.app, '_task_next', return_value=dict(finish=True, stop='', start=[], wake='')):
            self.app.run_task_engine('g1', 'r2')
        self.assertIn('還有 1 項工作沒有決定', self.notes())

    def test_a_group_knows_a_trigger_from_a_schedule(self):
        item = self.schedule(); self.run_it(item); self.over(); self.assertEqual({j.get('origin') for j in self.store.data['jobs']}, {'schedule'})
        self.store.data['jobs'].clear()
        with self.store.lock: self.app.run_schedule(item, {}, extra='\n（新檔案）')
        self.over(); self.assertEqual({j.get('origin') for j in self.store.data['jobs']}, {'trigger'})
        self.assertEqual(m.group_origin(dict(author='甲')), 'bot'); self.assertEqual(m.group_origin(dict()), 'user')


class TasksAndWords(Base):
    def test_a_long_goal_reaches_the_host_whole(self):
        goal = '字' * 5000 + END; run = m.task_new_run(goal, 'h', 'user'); self.assertEqual(run['goal'], goal); self.assertTrue(m.task_run_ok(run))

    def test_the_board_says_where_to_decide(self):
        run = m.task_new_run('x', 'h', 'user'); run['awaitingConfirm'] = True; run['gates'] = [dict(id='q', question='選哪個', options=['一', '二'], status='pending')]
        self.assertEqual(m.task_board_text(self.store, run).count('請在 Mac 或手機上'), 2)
        run = m.task_new_run('x', 'h', 'user'); run['tasks'] = [dict(id='t', n=1, title='報價', assignee='a', status='stuck', attempts=[])]
        self.assertIn('請到 Mac 上按「重試」', m.task_board_text(self.store, run))

    def test_a_grok_reply_that_broke_off_still_shows_its_commands(self):
        import json
        out = '\n'.join(json.dumps(x) for x in (dict(type='text', data='開始'), dict(type='tool_call', toolName='run_terminal_command', rawInput={'command': 'make report'})))
        parsed = m.parse_cli_output('grok', out); self.assertEqual([w['name'] for w in parsed['web']], ['native_command'])
        job = dict(toolCalls=[m.native_record({}, w) for w in parsed['web']]); task = dict(changes='files')
        m.task_failed_attempt(task, '中斷', job); self.assertEqual((task['status'], task['failures']), ('stuck', 1))

    def test_a_tool_used_without_a_record_is_not_done_again(self):
        task = dict(changes='files'); m.task_failed_attempt(task, '中斷', dict(toolCalls=[], usedTools=True)); self.assertEqual(task['status'], 'stuck')
        task = dict(changes='none'); m.task_failed_attempt(task, '中斷', dict(toolCalls=[], usedTools=True)); self.assertEqual(task['status'], 'ready')
        task = dict(changes='files'); m.task_failed_attempt(task, '中斷', dict(toolCalls=[], mayHaveActed=True)); self.assertEqual(task['status'], 'ready')  # its report tool is no such use

    def test_finished_work_that_is_sent_back_is_done_again(self):
        for calls in ([], [dict(name='zook_task_done', category='internal', status='completed')]):
            task = dict(changes='files'); m.task_failed_attempt(task, '驗收沒有通過', dict(status='completed', toolCalls=calls, usedTools=True))
            self.assertEqual((task['status'], task['feedback']), ('ready', '驗收沒有通過')); self.assertNotIn('note', task)
        for status in ('failed', 'cancelled'):
            task = dict(changes='files'); m.task_failed_attempt(task, '中斷', dict(status=status, toolCalls=[], usedTools=True)); self.assertEqual(task['status'], 'stuck')

    def test_a_stalled_task_says_it_is_tried_again(self):
        for role, words in (('worker', '任務引擎會再試'), ('', '請主持人或你接手')):
            self.g['messages'].clear(); m.stall_finish(self.store, dict(id='j', groupId='g1', botId='a', status='failed', taskRole=role, stallNow=dict(minutes=5)))
            self.assertIn(words, self.notes())

    def test_a_refusal_anywhere_in_the_clause_is_not_a_checker(self):
        named = lambda text: m.named_checker(dict(name='小明', persona=text))
        for text in ('請不要讓我在任何情況下負責查核', '我沒有義務替大家負責查核', '我不是負責查核的'): self.assertFalse(named(text), text)
        for text in ('負責查核成果', '不只負責查核', '特別仔細地負責查核', '不寫程式，負責查核'): self.assertTrue(named(text), text)

    def test_a_refusal_of_something_else_leaves_a_checker(self):
        named = lambda text: m.named_checker(dict(name='小明', persona=text))
        for text in ('不改動原稿的情況下負責查核', '不做設計只負責查核', '不負責設計只負責查核', '不要讓我改稿，只負責查核', '不要讓我改稿只負責查核', '我是不做設計的查核員', '在沒有原稿時負責查核', '負責不改原稿的查核'):
            self.assertTrue(named(text), text)
        for text in ('不需要負責查核', '目前不用你負責查核', '你不是專門負責查核', '主要不做查核', '別叫我負責查核', '沒有責任負責驗收'): self.assertFalse(named(text), text)

    def test_a_refusal_said_in_everyday_words_is_not_a_checker(self):
        named = lambda text: m.named_checker(dict(name='小明', persona=text))
        for text in ('我沒有在負責審核', '我目前沒在負責查核', '我沒辦法負責查核', '我不是一個負責查核的人', '我不太負責查核', '我不適合負責驗收', '我沒有被指派負責查核', '我沒時間負責查核', '我不打算負責審查'): self.assertFalse(named(text), text)
        for text in ('我是一個負責查核的人', '我在負責審核', '沒有在做設計只負責查核', '不是一個設計師只負責查核', '沒時間限制地負責查核', '沒辦法改稿時負責查核'): self.assertTrue(named(text), text)

    def test_a_checker_that_cannot_be_held_to_reading_is_refused(self):
        with self.store.lock: self.store.data['bots'][1]['provider'] = 'custom'
        real = m.provider_kind
        with mock.patch.object(m, 'provider_kind', side_effect=lambda p: 'other' if p == 'custom' else real(p)), mock.patch.object(m, 'bot_model', side_effect=lambda s, b: (b.get('provider'), '')):
            with self.assertRaisesRegex(ValueError, '甲.*只讀'): m.set_group_fields(self.store, dict(self.g), dict(checkMode='pick', checkerId='a'))
            saved = dict(self.g, checkMode='pick', checkerId='a'); m.set_group_fields(self.store, saved, dict(name='新名字', checkMode='pick', checkerId='a'))  # one saved before can still be renamed
            m.set_group_fields(self.store, dict(self.g), dict(checkMode='pick', checkerId='b'))

    def test_values_of_the_wrong_kind_are_refused_in_words(self):
        for key in ('mode', 'hostId', 'checkMode', 'turnLimit'):
            with self.assertRaises(ValueError): m.set_group_fields(self.store, dict(self.g), {key: [1]})
        base = dict(id='s', botId='a', content='x', time='09:00', repeat='daily', on=True)
        with self.assertRaisesRegex(ValueError, '重複方式無效'): m.schedule_fields(self.store, dict(repeat=['daily']), dict(base))
        with self.assertRaisesRegex(ValueError, '觸發方式無效'): m.trigger_fields(self.store, dict(trigger=['folder']), dict(base))

    def test_no_words_about_a_setting_that_is_gone(self):
        for name in ('app.py', 'groupfiles.py'):
            text = (SERVER.parent / 'zook' / name).read_text(encoding='utf-8')
            self.assertNotIn('設定的主動性', text); self.assertNotIn('主動性改成', text)


if __name__ == '__main__': unittest.main()
