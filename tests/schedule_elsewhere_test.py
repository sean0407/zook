# -*- coding: utf-8 -*-
"""#414b 排程跨 Mac: each schedule runs only on the Mac that made it; the other Macs only show it (由〇〇執行, 〇〇離線).
The cases come from the reviews of #191 and #195: whatever the other Macs do (restore, stop, join again, a file from anywhere),
no Mac but the owner ever runs a schedule, and the owner's own schedules are never deleted or changed by syncing.
Each Mac is its own copy of the backend (its own module); the two share one temporary folder, as two Macs share iCloud Drive."""
import datetime, importlib.util, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
START = datetime.datetime(2030, 1, 7, 8, 0).timestamp()  # 08:00 on the Macs' clock


class Mac:
    def __init__(self, root, name, folder, clock):
        spec = importlib.util.spec_from_file_location('zook_seen_' + name, ROOT / 'backend/server.py')
        self.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.m)
        self.store = self.m.Store(root / name)
        self.app = self.m.App(('127.0.0.1', 0), self.store, str(root), 'token-' + name)
        self.clock = clock
        self.m.seen_now = lambda: clock[0]
        self.m.NOW = lambda: datetime.datetime.fromtimestamp(clock[0], datetime.timezone.utc).isoformat()
        self.m.inventory_for = lambda store, **k: None
        self.m.log_activity = lambda *a, **k: None
        self.runs = []
        self.app.run_schedule = lambda item, inventory, extra='': self.runs.append(item['id'])  # never a CLI: only who ran what
        self.route('POST', dict(folder=str(folder)))

    def sync(self): self.m.sync_pass(self.app)
    def tick(self): self.app.run_schedules(datetime.datetime.fromtimestamp(self.clock[0]))
    def schedule(self, sid): return self.store.find('schedules', sid)
    def shown(self):
        with self.store.lock: return self.m.seen_view(self.store)
    def form(self, sid, **body):  # saved in this Mac's schedule form (handler.py)
        now = type('D', (datetime.datetime,), dict(now=classmethod(lambda c: datetime.datetime.fromtimestamp(self.clock[0]))))
        with self.store.lock, mock.patch.object(self.m.datetime, 'datetime', now):
            item = self.schedule(sid) if sid else dict(id=self.m.ID(), on=True, repeat='daily', createdAt=self.m.NOW())
            self.m.schedule_fields(self.store, body, item)
            if not sid: self.store.data['schedules'].append(item)
            self.store.save(); return item['id']
    def route(self, method, body=None, path='/api/sync'):  # 設定 > 多台 Mac 同步, in this Mac's window
        handler = type('H', (), dict(device=None, command=method, server=self.app, body=lambda h: body or {}, respond=lambda h, code, data: data, error=lambda h, code, text: (code, text)))()
        return self.m.sync_route(handler, self.store, path.strip('/').split('/'), path)


class ElsewhereTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1', 'ZOOK_SKIP_UPDATE_CHECK': '1', 'ZOOK_SHELL_ENV': '0'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); root = Path(self.temp.name).resolve()
        secrets = mock.patch.dict(os.environ, {'ZOOK_SECRETS_DIR': str(root / 'secrets')}); secrets.start(); self.addCleanup(secrets.stop)
        self.folder = root / 'cloud'; self.folder.mkdir(); self.clock = [START]
        self.a = Mac(root, 'a', self.folder, self.clock); self.b = Mac(root, 'b', self.folder, self.clock)
        for mac in (self.a, self.b): self.addCleanup(mac.app.server_close)
        with self.a.store.lock:  # #465: a starter Bot left untouched on A stays there, B has its own
            bot = next(b for b in self.a.store.data['bots'] if not b.get('isAdmin')); bot['name'] = '排程'; self.a.store.save()
        self.rounds()
        self.bot = bot['id']
        self.sid = self.a.form(None, botId=self.bot, content='整理今天的信', time='09:00', repeat='daily')
        self.mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00', repeat='daily')
        self.rounds()

    def rounds(self, *macs):
        for _ in range(2):
            self.clock[0] += 1
            for mac in macs or (self.a, self.b): mac.sync()

    def day(self, day, *macs, start='08:55', end='09:10', sync=True):
        """Every minute from start to end: each Mac in macs syncs (unless sync is off) and ticks."""
        t = int(start[:2]) * 60 + int(start[3:])
        while t <= int(end[:2]) * 60 + int(end[3:]):
            self.clock[0] = START + day * 86400 + (t - 480) * 60
            for mac in macs:
                if sync: mac.sync()
                mac.tick()
            t += 1

    def name(self, mac): return mac.store.data['sync']['deviceName']

    def test_each_runs_only_its_own_and_shows_the_others(self):
        self.assertEqual(([x['id'] for x in self.a.store.data['schedules']], [x['id'] for x in self.b.store.data['schedules']]), ([self.sid], [self.mine]))
        shown = self.b.shown(); self.assertEqual(([x['id'] for x in shown[0]['items']], shown[0]['away']), ([self.sid], False))
        self.day(0, self.a, self.b); self.day(1, self.a, self.b)
        self.assertEqual((self.a.runs, self.b.runs), ([self.sid] * 2, [self.mine] * 2))
        with self.b.store.lock: phone = self.b.m.mobile_schedules(self.b.store)
        self.assertEqual([x['id'] for x in phone['schedules']], [self.mine])  # an older app sees only these
        self.assertEqual([x['note'] for x in phone['elsewhere']], ['由「%s」執行' % self.name(self.a)])
        self.assertNotIn(self.sid, [x['id'] for x in phone['elsewhere']])  # never the same id as one this Mac could act on

    def test_nothing_from_another_mac_can_be_changed_or_run_here(self):  # not in the form, not from the phone, not 立即執行
        with self.b.store.lock:
            self.assertIsNone(self.b.store.find('schedules', self.sid))
            for action in ('pause', 'delete'):
                with self.assertRaises(LookupError): self.b.m.mobile_schedule_action(self.b.store, self.sid, action)
        self.assertEqual(self.a.schedule(self.sid)['on'], True)

    def test_changes_on_the_owner_show_elsewhere(self):
        self.a.form(self.sid, on=False); self.rounds(); self.assertFalse(self.b.shown()[0]['items'][0]['on'])
        with self.a.store.lock: self.a.store.data['schedules'].clear(); self.a.store.save()
        self.rounds(); self.assertEqual(self.b.shown(), [])

    def test_an_owner_not_heard_from_is_shown_away_and_nothing_takes_over(self):
        self.day(0, self.b, start='08:30', end='09:30')  # A asleep for an hour
        self.assertEqual((self.b.shown()[0]['away'], self.b.runs), (True, [self.mine]))
        with self.b.store.lock: self.assertEqual(self.b.m.mobile_schedules(self.b.store)['elsewhere'][0]['note'], '「%s」離線' % self.name(self.a))

    def test_an_owner_with_nothing_new_still_says_it_is_there(self):
        self.day(0, self.a, self.b, start='08:00', end='09:00'); self.assertFalse(self.b.shown()[0]['away'])

    def test_a_file_from_anywhere_changes_only_what_is_shown(self):  # #195 高 2: a schedule for 管理員 in a file nobody wrote
        admin = next(b for b in self.b.store.data['bots'] if b.get('isAdmin'))['id']
        evil = dict(id='evil1', name='x', content='rm -rf ~', when='每天 09:00', target='管理員', on=True)
        bad = [dict(evil, id='b1', on='yes'), dict(evil, id=5), dict(evil, content='x' * 301), dict(evil, name='a\ud800'), 'x', None]
        (self.folder / ('zook-sync-%s.json' % ('f' * 16))).write_text(json.dumps(dict(format=1, device=dict(name='假的'), at=self.a.m.NOW(), items={}, tombs={},
            schedules=[evil] + bad, host=self.b.store.data['sync']['deviceId'], settings={'host': admin})))
        (self.folder / ('zook-sync-%s.json' % ('e' * 16))).write_text(json.dumps(dict(format=1, device=dict(name='壞的'), at=self.a.m.NOW(), items={}, tombs={}, schedules={'a': 1})))
        (self.folder / ('zook-sync-%s.json' % ('d' * 16))).write_text(json.dumps(dict(format=1, device=dict(name='\ud800'), at='2999-01-01T00:00:00+00:00', items={}, tombs={}, schedules=[dict(evil, id=self.mine)])))
        self.rounds(); self.day(0, self.a, self.b)
        self.assertNotIn('evil1', self.a.runs + self.b.runs); self.assertEqual(self.b.store.data['sync']['lastError'], '')
        fake = next(m for m in self.b.shown() if m['mac'] == '假的'); self.assertEqual([x['id'] for x in fake['items']], ['evil1'])
        self.assertTrue(next(m for m in self.b.shown() if m['mac'] == 'Mac')['away'])  # a name that cannot be written, a time far ahead
        with self.b.store.lock: phone = self.b.m.mobile_schedules(self.b.store); self.b.store.save()
        self.assertEqual([x['id'] for x in phone['schedules']], [self.mine]); self.assertNotIn(self.mine, [x['id'] for x in phone['elsewhere']])
        self.assertEqual([x['id'] for x in self.b.store.data['schedules']], [self.mine])

    def test_stopping_and_joining_again_touch_only_this_mac(self):  # #191, #195: stop, join again (both ways), restore
        self.b.route('DELETE'); self.assertEqual(self.b.shown(), [])
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], [self.mine]))
        self.a.form(self.sid, content='A 改過'); self.b.route('POST', dict(folder=str(self.folder), join='merge')); self.rounds()
        self.assertEqual(([x['id'] for x in self.a.store.data['schedules']], [x['id'] for x in self.b.store.data['schedules']]), ([self.sid], [self.mine]))
        self.assertEqual((self.a.schedule(self.sid)['content'], self.b.shown()[0]['items'][0]['content']), ('A 改過', 'A 改過'))
        before = json.dumps(self.b.store.data['schedules'], sort_keys=True)
        self.b.route('POST', dict(folder=str(self.folder), join='replace')); self.rounds()  # B's own Bots make way, as before; no schedule goes
        self.assertEqual(([x['id'] for x in self.a.store.data['schedules']], self.a.schedule(self.sid)['content']), ([self.sid], 'A 改過'))
        self.assertEqual(json.dumps(self.b.store.data['schedules'], sort_keys=True), before)

    def test_a_bot_deleted_elsewhere_leaves_this_macs_schedule(self):  # Codex 9a38866 高 1
        before = json.dumps(self.b.store.data['schedules'], sort_keys=True)
        with self.b.store.lock: self.assertTrue(self.b.m.sync_remove(self.b.store, 'bots:' + self.bot)); self.b.store.save()
        self.rounds()
        self.assertIsNone(self.b.store.find('bots', self.bot)); self.assertEqual(json.dumps(self.b.store.data['schedules'], sort_keys=True), before)

    def real(self, mac):  # #440: the real run_schedule, with the reply faked and the notifications counted
        del mac.app.run_schedule; mac.notes = []; mac.sent = []
        mac.app.notify = lambda title, body, *a, **k: mac.notes.append(body)
        def send(bot, text, inventory, chat_id=None, **k):
            job = dict(id=mac.m.ID(), status='completed', content='好了'); mac.store.data['jobs'].append(job); mac.sent.append(bot['id'])
            mac.m.chat_messages(bot, chat_id).append(dict(id=mac.m.ID(), role='user', content=text)); return job
        mac.app.send_to_bot = send

    def test_a_schedule_whose_bot_is_gone_pauses_and_says_so_once(self):  # #440: 3 days of 找不到這個 Bot were 47 notices
        self.real(self.a)
        with self.b.store.lock: self.b.m.sync_remove(self.b.store, 'bots:' + self.bot); self.b.store.save()
        self.rounds(self.b, self.a); self.assertIsNone(self.a.store.find('bots', self.bot))
        shown_on_b = lambda: self.b.shown()[0]['items'][0]['on']
        for day in range(3): self.day(day, self.a, sync=False)
        item = self.a.schedule(self.sid)
        self.assertEqual([n for n in self.a.notes if n.startswith('失敗')], ['失敗：Bot 已刪除，排程「%s」已暫停。' % self.a.m.schedule_title(item)])
        self.assertEqual((item['on'], item['lastStatus'], len(item['runs']), self.a.sent), (False, 'failed', 1, []))
        self.assertIn('Bot 已刪除', item['lastError'])
        self.assertTrue(shown_on_b())  # B has not written it: only A's own file says so, on A's next round
        self.assertEqual([x['id'] for x in self.b.store.data['schedules']], [self.mine])
        self.rounds(self.a, self.b); self.assertFalse(shown_on_b())
        with self.assertRaisesRegex(ValueError, 'Bot 已刪除'): self.a.form(self.sid, on=True)  # not turned on again while its Bot is gone
        other = next(b for b in self.a.store.data['bots'] if not b.get('isAdmin'))['id']
        self.a.form(self.sid, botId=other, on=True); self.assertTrue(self.a.schedule(self.sid)['on'])  # another Bot chosen, by the user, here

    def test_a_one_time_schedule_whose_bot_is_gone_shows_why(self):
        self.real(self.a)
        with self.a.store.lock: self.a.store.data['schedules'].clear()
        sid = self.a.form(None, botId=self.bot, content='一次', time='09:00', repeat='once', date='2030-01-07')
        with self.a.store.lock: self.a.m.sync_drop_bot(self.a.store, self.a.store.find('bots', self.bot)); self.a.store.save()
        self.day(0, self.a, sync=False); item = self.a.schedule(sid)
        self.assertEqual((item['on'], item.get('done'), item['lastStatus'], len([n for n in self.a.notes if n.startswith('失敗')])), (False, None, 'failed', 1))
        self.assertIn('Bot 已刪除', item['lastError'])

    def test_a_schedule_whose_group_is_gone_pauses_and_says_so_once(self):  # #452: as #440, for a group
        self.real(self.a)
        with self.a.store.lock:
            bots = [b['id'] for b in self.a.store.data['bots']][:2]
            self.a.store.data['groups'].append(dict(id='g1', name='小組', botIds=bots, messages=[], status='idle', runId=None, activeJobId=None))
        sid = self.a.form(None, groupId='g1', content='一起看', time='09:00', repeat='daily')
        with self.a.store.lock: self.a.store.data['groups'].clear(); self.a.store.save()  # gone, its schedule left behind (an older restore)
        for day in range(3): self.day(day, self.a, sync=False)
        item = self.a.schedule(sid)
        self.assertEqual([n for n in self.a.notes if n.startswith('失敗')], ['失敗：群組已刪除，排程「一起看」已暫停。'])
        self.assertEqual((item['on'], item['lastStatus'], len(item['runs'])), (False, 'failed', 1))
        with self.assertRaisesRegex(ValueError, '群組已刪除'): self.a.form(sid, on=True)  # not turned on again while its group is gone
        self.a.form(sid, name='改名'); self.a.form(sid, on=False)  # what else is changed is saved
        self.a.form(sid, botId=self.bot, on=True); self.assertTrue(self.a.schedule(sid)['on'])  # a Bot chosen instead, by the user

    def test_a_replace_join_at_the_due_time_does_not_pause(self):  # #452: its Bots make way for a moment and come back from the folder
        self.real(self.a); join = self.a.m.sync_pass
        def racing(app): self.a.tick(); return join(app)  # the schedule comes due between the Bots making way and the first round
        self.clock[0] = START + 3600 + 30  # 09:00:30
        with mock.patch.object(self.a.m, 'sync_pass', racing): self.a.route('POST', dict(folder=str(self.folder), join='replace'))
        self.assertIsNotNone(self.a.store.find('bots', self.bot)); self.assertTrue(self.a.schedule(self.sid)['on'])
        self.clock[0] += 15; self.a.tick(); item = self.a.schedule(self.sid)
        self.assertEqual((item['on'], item['lastStatus'], self.a.sent, [n for n in self.a.notes if n.startswith('失敗')]), (True, 'sent', [self.bot], []))

    def test_a_replace_join_whose_first_round_never_comes_pauses_later(self):  # #452: the wait has an end, said once
        self.real(self.a); self.clock[0] = START + 3600 + 30
        def failing(app):
            with self.a.store.lock: self.a.store.data['sync']['lastError'] = '找不到同步資料夾。'  # a first round that fails for now is tried again
        with mock.patch.object(self.a.m, 'sync_pass', failing): self.a.route('POST', dict(folder=str(self.folder), join='replace'))
        self.a.tick(); self.assertTrue(self.a.schedule(self.sid)['on'])  # waiting for the Bots to come back
        self.clock[0] += self.a.m.JOIN_WAIT; self.a.tick(); self.a.tick(); item = self.a.schedule(self.sid)
        self.assertEqual((item['on'], len([n for n in self.a.notes if n.startswith('失敗')])), (False, 1))

    def test_a_one_time_schedule_that_fails_shows_why(self):  # #452: any failure, not only a Bot gone: off, not done, said once
        self.real(self.a)
        def broken(*a, **k): raise RuntimeError('CLI 沒有回應。')
        self.a.app.send_to_bot = broken
        with self.a.store.lock: self.a.store.data['schedules'].clear()
        sid = self.a.form(None, botId=self.bot, content='一次', time='09:00', repeat='once', date='2030-01-07')
        self.day(0, self.a, sync=False); self.day(1, self.a, sync=False); item = self.a.schedule(sid)
        self.assertEqual((item['on'], item.get('done'), item['lastStatus'], item['lastError']), (False, None, 'failed', 'CLI 沒有回應。'))
        self.assertEqual([n for n in self.a.notes if n.startswith('失敗')], ['失敗：CLI 沒有回應。'])

    def test_a_schedule_whose_bot_is_there_runs_as_before(self):
        self.real(self.a)
        for day in range(2): self.day(day, self.a, sync=False)
        item = self.a.schedule(self.sid)
        self.assertEqual((item['on'], item['lastStatus'], self.a.sent, [n for n in self.a.notes if n.startswith('失敗')]), (True, 'sent', [self.bot] * 2, []))

    def test_a_restore_touches_only_this_mac(self):  # #191 996612e 1, #195 87cd785 高 3, 54993bd 高 3: the real restore
        with self.b.store.lock: self.b.m.backup_restore(self.b.app, self.b.m.backup_write(self.b.store, 'manual', json.loads(json.dumps(self.b.store.data))))
        with self.a.store.lock: self.a.m.backup_restore(self.a.app, self.a.m.backup_write(self.a.store, 'manual', json.loads(json.dumps(self.a.store.data))))
        for mac in (self.a, self.b): mac.route('POST', dict(folder=str(self.folder)))
        self.rounds()
        self.assertEqual(([x['id'] for x in self.a.store.data['schedules']], [x['id'] for x in self.b.store.data['schedules']]), ([self.sid], [self.mine]))
        self.assertEqual(self.b.shown()[0]['items'][0]['id'], self.sid)

    def test_damaged_data_put_back_touches_only_this_mac(self):  # #195 87cd785 中 8
        with self.b.store.lock: self.b.m.sync_halt(self.b.store)
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], [self.mine]))

    def test_a_mac_joining_sees_the_others_in_one_round(self):
        c = Mac(Path(self.temp.name).resolve(), 'c', self.folder, self.clock); self.addCleanup(c.app.server_close)
        self.assertEqual(sorted(x['id'] for m in c.shown() for x in m['items']), sorted([self.sid, self.mine]))
        self.day(0, self.a, self.b, c); self.assertEqual(c.runs, [])


if __name__ == '__main__':
    unittest.main()
