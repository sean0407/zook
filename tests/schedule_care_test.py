# -*- coding: utf-8 -*-
"""Schedules and triggers neither run twice nor miss one: editing while a run waits, a broken one among good ones, a clock that was
wrong, a restart, files still being written, many mails, a schedule that starts itself. Everything runs on a made-up clock."""
import datetime, importlib.util, io, json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
spec = importlib.util.spec_from_file_location('zook_server_for_schedule_care', SERVER); m = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(m)
NOON = datetime.datetime(2026, 12, 1, 12, 0, 30)


class Base(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1'}); env.start(); self.addCleanup(env.stop)
        for name in ('ZOOK_TRIGGER_EVERY', 'ZOOK_TRIGGER_MAIL_FILE'): os.environ.pop(name, None)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root = Path(self.temp.name).resolve()
        self.store = m.Store(self.root / 'data')
        self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'local-token'); self.addCleanup(self.app.server_close)
        self.app.resumed = True; self.sent = []; self.busy = False
        with self.store.lock:
            self.store.data['bots'] = [dict(id='b1', name='文案', messages=[], chats=[])]; self.store.data['jobs'] = []; self.store.data['schedules'] = []
        for target, name, new in ((m, 'inventory_for', lambda *a, **k: {}), (self.app, 'send_to_bot', self.send)):
            patch = mock.patch.object(target, name, side_effect=new); patch.start(); self.addCleanup(patch.stop)

    def send(self, bot, content, inventory, author=None, chat_id=None, origin='user', **more):
        if self.busy: raise m.Busy('忙')
        job = dict(id='j%d' % len(self.sent), botId=bot['id'], messageId=m.ID(), status='running', content='', toolCalls=[], approvals=[], origin=origin); self.sent.append(content)
        m.chat_messages(bot, chat_id).append(dict(id=m.ID(), role='user', content=content)); self.store.data['jobs'].append(job); return job

    def finish(self, content='好', status='completed', **more):
        with self.store.lock: self.store.data['jobs'][-1].update(status=status, content=content, **more); self.app.settle_schedule_runs()

    def schedule(self, **more):
        item = dict(dict(id='s%d' % len(self.store.data['schedules']), botId='b1', groupId='', content='早報', time='12:00', repeat='daily', on=True, catchUp=True, since='2026-12-01T00:00:00'), **more)
        self.store.data['schedules'].append(item); return item

    def told(self): return [n['body'] for n in self.app.notices if not n.get('phone')]


class Timing(Base):
    def test_a_new_name_leaves_the_waiting_run_alone(self):
        item = self.schedule(); self.busy = True; self.app.run_schedules(NOON); self.assertTrue(item['held'])
        with self.store.lock: m.schedule_fields(self.store, dict(name='新名字', content='早報二', time='12:00', repeat='daily', on=True), item)
        self.busy = False; self.app.run_schedules(NOON + datetime.timedelta(minutes=20)); self.assertEqual(self.sent, ['早報二'])
        self.app.run_schedules(NOON + datetime.timedelta(minutes=21)); self.assertEqual(len(self.sent), 1)

    def test_a_new_time_starts_over(self):
        for change in (dict(time='13:00'), dict(repeat='hourly'), dict(repeat='monthly', day=3), dict(repeat='once', date='2099-01-01')):
            item = self.schedule(held=True); m.schedule_fields(self.store, change, item)
            self.assertNotIn('held', item); self.assertGreater(item['since'], '2026-12-01T00:00:00')
        item = self.schedule(on=False); m.schedule_fields(self.store, dict(on=True), item); self.assertGreater(item['since'], '2026-12-01T00:00:00')

    def test_a_one_time_run_that_waits_can_be_renamed(self):
        item = self.schedule(repeat='once', date='2020-01-01', held=True); m.schedule_fields(self.store, dict(name='改名'), item); self.assertTrue(item['held'])
        with self.assertRaises(ValueError): m.schedule_fields(self.store, dict(time='12:01'), item)

    def test_a_broken_schedule_does_not_stop_the_others(self):
        broken = [self.schedule(), self.schedule(time=5), self.schedule(since=3), self.schedule()]; del broken[0]['time']; del broken[3]['content']; good = self.schedule(content='好的')
        self.app.run_schedules(NOON); self.app.run_schedules(NOON)
        self.assertEqual(self.sent, ['好的']); self.assertEqual(good['lastStatus'], 'sent')
        for item in broken: self.assertEqual((item['on'], item['lastStatus'], len(item['runs'])), (False, 'failed', 1))
        with self.assertRaises(ValueError): m.schedule_fields(self.store, dict(on=True), broken[1])

    def test_a_broken_schedule_in_a_backup_comes_back_turned_off(self):
        data = dict(bots=[], settings={}, schedules=[dict(id='a', content='x', time='99', repeat='daily', on=True), dict(id='b', content='x', time='09:00', repeat=['x'], on=True), dict(id='c', content='x', time='09:00', repeat='daily', on=True)])
        self.assertEqual([x['on'] for x in m.backup_check(data)['schedules']], [False, False, True])

    def test_a_last_run_in_the_future_does_not_hold_it_back(self):
        item = self.schedule(since='2027-03-01T12:00:00'); self.app.run_schedules(NOON); self.assertEqual(self.sent, [])
        self.app.run_schedules(NOON + datetime.timedelta(days=1)); self.assertEqual(self.sent, ['早報'])
        item['since'] = '2026-12-02T12:00:00'; self.app.run_schedules(datetime.datetime(2026, 12, 2, 11, 59, 58))  # the clock set back a moment: not twice
        self.app.run_schedules(NOON + datetime.timedelta(days=1)); self.assertEqual(len(self.sent), 1)

    def test_a_backup_from_the_future_does_not_stop_backups(self):
        day = lambda n: (datetime.datetime.now() + datetime.timedelta(days=n)).strftime('%Y%m%d-%H%M%S')
        listed = lambda *days: mock.patch.object(m, 'backup_list', return_value=[dict(name=day(n), kind='auto') for n in days])
        with mock.patch.object(m, 'backup_stamp', side_effect=lambda name: name), mock.patch.object(m, 'backup_settings', return_value=dict(auto=True, every='daily')):
            with listed(400): self.assertTrue(m.backup_due(self.store))
            with listed(400, -2): self.assertTrue(m.backup_due(self.store))
            with listed(400, 0): self.assertFalse(m.backup_due(self.store))

    def test_a_reply_carried_on_after_a_restart_is_followed(self):
        item = self.schedule(); self.app.run_schedules(NOON); self.app.resumed = False
        self.finish('', 'failed', interrupted=m.NOW(), error='服務重新啟動，工作已中斷。')
        self.assertEqual(item['runs'][-1]['status'], 'running')  # Zook has not looked at it yet
        with self.store.lock:
            old = self.store.data['jobs'][-1]; old['resumeSeen'] = True; bot = self.store.data['bots'][0]
            place = ([], dict(content='早報', author='排程'), {}, 0)
            with mock.patch.object(self.app, 'resume_place', return_value=place): self.app.continue_job(bot, dict(old, chatId=item['runs'][-1]['chatId']), {})
            self.app.settle_schedule_runs(); self.assertEqual(item['runs'][-1]['status'], 'running')
        self.finish('今天的早報'); self.assertEqual((item['runs'][-1]['status'], item['runs'][-1]['summary']), ('done', '今天的早報'))

    def test_a_cut_off_reply_that_is_not_carried_on_is_a_failure(self):
        item = self.schedule(); self.app.run_schedules(NOON); self.finish('', 'failed', interrupted=m.NOW(), resumeSeen=True, error='中斷')
        self.assertEqual(item['runs'][-1]['status'], 'failed')


class Folder(Base):
    def setUp(self):
        super().setUp(); self.box = self.root / 'inbox'; self.box.mkdir(); self.clock = time.time(); self.item = None

    def watch(self, **more):
        self.item = self.schedule(trigger='folder', watchFolder=str(self.box), watchSeen=[], **more); return self.item

    def put(self, name, text='x', age=10):
        path = self.box / name; path.write_text(text); os.utime(path, (time.time() - age,) * 2)

    def look(self, times=1):
        for _ in range(times): self.clock += 60; self.app.run_triggers(self.clock)

    def test_a_seen_file_written_over_is_not_new(self):
        self.put('舊檔.txt'); item = self.watch(); item['watchSeen'] = ['舊檔.txt']; self.look()
        self.put('舊檔.txt', 'xx', age=0); self.look(); self.put('舊檔.txt', 'xx'); self.look(3)
        self.assertEqual(self.sent, []); self.assertEqual(item['watchSeen'], ['舊檔.txt'])
        (self.box / '舊檔.txt').unlink(); self.look(); self.put('舊檔.txt'); self.look(2); self.assertEqual(len(self.sent), 1)  # taken away and back: new

    def test_a_download_counts_when_it_has_its_real_name(self):
        self.watch(); self.put('報表.xlsx.crdownload'); self.put('a.part'); self.put('b.download'); self.put('c.tmp'); self.look(3); self.assertEqual(self.sent, [])
        (self.box / '報表.xlsx.crdownload').rename(self.box / '報表.xlsx'); self.look(2); self.assertEqual(len(self.sent), 1); self.assertNotIn('a.part', self.sent[0])

    def test_a_file_still_growing_waits(self):
        self.watch(); self.put('大檔.zip', 'x'); self.look(); self.put('大檔.zip', 'xx'); self.look(); self.assertEqual(self.sent, [])
        self.look(); self.assertEqual(len(self.sent), 1)

    def test_what_the_run_saved_there_itself_does_not_start_it_again(self):
        item = self.watch(); self.put('來信.txt'); self.look(2); self.assertEqual(len(self.sent), 1)
        self.put('整理結果.md'); self.put('使用者又放的.txt'); self.look(2); self.assertEqual(len(self.sent), 1)  # not before it is over
        self.finish('已存成 整理結果.md'); self.look(2)
        self.assertEqual(len(self.sent), 2); self.assertIn('使用者又放的.txt', self.sent[1]); self.assertNotIn('整理結果.md', self.sent[1].split('新檔案：')[1]); self.assertIn('整理結果.md', item['watchSeen'])

    def test_only_the_whole_name_of_a_file_is_the_runs_own(self):
        run = dict(jobId='j', at='2026-01-01T00:00:00+00:00', finishedAt='2026-01-01T01:00:00+00:00'); at = m.datetime.datetime.fromisoformat(run['at']).timestamp() + 60
        def own(names, content='', calls=(), wrote=()):
            self.store.data['jobs'] = [dict(id='j', content=content, toolCalls=[dict(arguments=x) for x in calls], wrote=list(wrote))]
            return m.trigger_own_files(self.store, run, str(self.box), names, {n: (1, 1, at) for n in names})
        for name, text in (('1.png', '做好 image1.png'), ('1.png', '做好 a-1.png'), ('報告.md', '已更新新版報告.md'), ('a.md', '另存 a.md.bak'), ('a.md', '寫好 a.mdx'), ('報告', '報告已完成')):
            self.assertEqual(own([name], text), [], text)
        for name, text in (('1.png', '做好 1.png。'), ('報告.md', '已存成報告.md，請看'), ('報告.md', '「報告.md」'), ('報告.md', '- `out/報告.md`'), ('A b.txt', '存好 A b.txt')):
            self.assertEqual(own([name], text), [name], text)
        self.assertEqual(own(['成果1.png', '1.png'], '存成成果1.png'), ['成果1.png'])  # the longer name is the one meant
        self.assertEqual(own(['a.md'], calls=[dict(command='cd out\na.md')]), ['a.md'])
        self.assertEqual(own(['a.md', 'b.md'], wrote=[str(self.box / 'a.md')]), ['a.md'])

    def test_one_that_keeps_starting_itself_is_turned_off(self):
        item = self.watch(); self.put('0.txt')
        for n in range(1, 30):
            self.look(2)
            if not item['on']: break
            self.put('%d.txt' % n); self.finish()
        self.assertFalse(item['on']); self.assertLessEqual(len(self.sent), m.TRIGGER_LOOP + 1); self.assertIn('已先關閉', item['lastError']); self.assertIn('已先關閉', self.told()[-1])

    def test_files_that_come_between_runs_never_turn_it_off(self):
        item = self.watch()
        for n in range(m.TRIGGER_LOOP + 5):
            if item.get('runs'): item['runs'][-1].update(at='2026-01-01T00:00:00+00:00', finishedAt='2026-01-01T00:00:01+00:00')
            self.put('%d.txt' % n); self.look(2); self.finish()
        self.assertTrue(item['on']); self.assertEqual(len(self.sent), m.TRIGGER_LOOP + 5)

    def test_a_folder_gone_is_said_once_and_taken_back(self):
        item = self.watch(lastStatus='sent', lastError=''); self.box.rename(self.root / 'away'); self.look(3)
        self.assertEqual(item['lastStatus'], 'failed'); self.assertEqual(len([x for x in self.told() if '找不到要看的資料夾' in x]), 1)
        (self.root / 'away').rename(self.box); self.look(); self.assertEqual((item['lastStatus'], item['lastError']), ('sent', ''))

    def test_a_broken_one_does_not_stop_the_others(self):
        bad = self.watch(); del bad['content']; self.watch(content='好的'); self.put('a.txt'); self.look(2)
        self.assertEqual(len(self.sent), 1); self.assertTrue(self.sent[0].startswith('好的')); self.assertFalse(bad['on'])


class Mail(Base):
    def setUp(self):
        super().setUp(); self.clock = time.time(); self.item = self.schedule(trigger='mail', mailFrom='', mailSubject='', mailState={'count': 0})

    def drain(self, rounds=80):
        for _ in range(rounds): self.clock += 200; self.app.run_triggers(self.clock); (self.store.data['jobs'] and self.store.data['jobs'][-1]['status'] == 'running') and self.finish()
        return '\n'.join(self.sent)

    def test_every_one_of_many_mails_is_handed_over(self):
        path = self.root / 'mail.json'; path.write_text(json.dumps([{'from': 'x', 'subject': '〔%d〕' % i} for i in range(300)]))
        with mock.patch.dict(os.environ, {'ZOOK_TRIGGER_MAIL_FILE': str(path)}): text = self.drain()
        self.assertEqual([i for i in range(300) if text.count('〔%d〕' % i) != 1], []); self.assertEqual(self.item['mailWaiting'], [])

    def test_the_mailbox_is_not_looked_past_while_mails_wait(self):
        self.busy = True
        with mock.patch.object(m, 'mail_look', return_value=(dict(count=150), [{'from': 'x', 'subject': str(i)} for i in range(150)])) as look:
            for _ in range(5): self.clock += 200; self.app.run_triggers(self.clock)
        look.assert_called_once(); self.assertEqual(len(self.item['mailWaiting']), 150)

    def google(self, count):
        idents = ['%x' % (0x1000 + i) for i in range(count)][::-1]  # newest first, as Gmail lists them
        def answer(request, timeout=0):
            from urllib.parse import parse_qs, urlsplit
            url = urlsplit(request.full_url); ident = url.path.rsplit('/', 1)[-1]
            if ident == 'messages':
                at = int((parse_qs(url.query).get('pageToken') or ['0'])[0]); body = dict(messages=[dict(id=x) for x in idents[at:at + 100]], **({'nextPageToken': str(at + 100)} if at + 100 < count else {}))
            else: body = dict(payload=dict(headers=[dict(name='Subject', value=ident)]))
            return io.BytesIO(json.dumps(body).encode())
        return idents, mock.patch.object(m.urllib.request, 'urlopen', side_effect=answer)

    def test_google_mail_past_five_pages_is_read_over_several_looks(self):
        idents, box = self.google(1230); got, state = [], dict(after=1000, ids=[])
        with box:
            while state['after'] == 1000: state, found = m.mail_look_google('t', state); got += [x['subject'] for x in found]; self.assertLessEqual(len(found), 500)
        self.assertEqual(got, idents[::-1]); self.assertGreater(state['after'], 1000)

    def test_mail_really_left_out_is_said(self):
        idents, box = self.google(350)
        with box, mock.patch.object(m, 'MAIL_PAGES', 2): state, found = m.mail_look_google('t', dict(after=1000, ids=[]))
        self.assertEqual((len(found), state['skipped']), (200, 200))
        with mock.patch.object(m, 'mail_look', return_value=(state, found[:3])): self.clock += 200; self.app.run_triggers(self.clock)
        self.assertIn('已略過', self.item['lastError']); self.assertTrue(any('已略過' in x for x in self.told())); self.assertNotIn('skipped', self.item['mailState']); self.assertEqual(len(self.sent), 1)


if __name__ == '__main__': unittest.main()
