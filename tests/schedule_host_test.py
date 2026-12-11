# -*- coding: utf-8 -*-
"""#414b 排程主機: with 多台 Mac 同步 and one Mac made the host in its own window, the Bots' timed schedules travel to every Mac and
run only on the host. The cases come from the reviews of #191 (the manual handover this replaces) and of #195: pausing, deleting, new
times, waking, restoring, upgrading, files that are not what they say.
Each Mac is its own copy of the backend (its own module); the two share one temporary folder, as two Macs share iCloud Drive."""
import datetime, importlib.util, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
START = datetime.datetime(2030, 1, 7, 8, 0).timestamp()  # 08:00 on the Macs' clock


class Mac:
    def __init__(self, root, name, folder, clock):
        spec = importlib.util.spec_from_file_location('zook_host_' + name, ROOT / 'backend/server.py')
        self.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.m)
        self.store = self.m.Store(root / name)
        self.app = self.m.App(('127.0.0.1', 0), self.store, str(root), 'token-' + name)
        self.clock = clock
        self.m.host_now = lambda: datetime.datetime.fromtimestamp(clock[0])
        self.m.NOW = lambda: datetime.datetime.fromtimestamp(clock[0], datetime.timezone.utc).isoformat()
        self.m.inventory_for = lambda store, **k: None
        self.m.log_activity = lambda *a, **k: None
        self.runs = []
        self.app.run_schedule = lambda item, inventory, extra='': self.runs.append(item['id'])  # never a CLI: only who ran what
        self.folder = folder
        self.route('POST', dict(folder=str(folder)))
        self.id = self.store.data['sync']['deviceId']

    def sync(self): self.m.sync_pass(self.app)
    def tick(self): self.app.run_schedules(datetime.datetime.fromtimestamp(self.clock[0]))
    def schedule(self, sid): return self.store.find('schedules', sid)
    def view(self):
        with self.store.lock: return self.m.host_view(self.store)
    def form(self, sid, **body):  # saved in this Mac's schedule form (handler.py)
        now = type('D', (datetime.datetime,), dict(now=classmethod(lambda c: datetime.datetime.fromtimestamp(self.clock[0]))))
        with self.store.lock, mock.patch.object(self.m.datetime, 'datetime', now):
            item = self.schedule(sid) if sid else dict(id=self.m.ID(), on=True, repeat='daily', createdAt=self.m.NOW())
            self.m.schedule_fields(self.store, body, item)
            if not sid: self.store.data['schedules'].append(item)
            self.store.save(); return item['id']
    def host(self, on): return self.route('PATCH', dict(on=on), '/api/sync/host')  # 這台當排程主機, in this Mac's window
    def phone(self, sid, action):
        with self.store.lock: self.m.mobile_schedule_action(self.store, sid, action)
    def route(self, method, body=None, path='/api/sync', device=None):  # 設定 > 多台 Mac 同步, in this Mac's window
        handler = type('H', (), dict(device=device, command=method, server=self.app, body=lambda h: body or {}, respond=lambda h, code, data: data, error=lambda h, code, text: (code, text)))()
        return self.m.sync_route(handler, self.store, path.strip('/').split('/'), path)


class HostTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1', 'ZOOK_SKIP_UPDATE_CHECK': '1', 'ZOOK_SHELL_ENV': '0'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); root = Path(self.temp.name).resolve()
        secrets = mock.patch.dict(os.environ, {'ZOOK_SECRETS_DIR': str(root / 'secrets')}); secrets.start(); self.addCleanup(secrets.stop)
        self.folder = root / 'cloud'; self.folder.mkdir(); self.clock = [START]
        self.a = Mac(root, 'a', self.folder, self.clock); self.b = Mac(root, 'b', self.folder, self.clock)
        for mac in (self.a, self.b): self.addCleanup(mac.app.server_close)
        self.rounds()
        self.bot = next(b for b in self.a.store.data['bots'] if not b.get('isAdmin'))['id']
        self.sid = self.a.form(None, botId=self.bot, content='整理今天的信', time='09:00', repeat='daily')
        self.a.host(True); self.rounds()  # in A's window

    def rounds(self, *macs):
        for _ in range(2):
            self.clock[0] += 1
            for mac in macs or (self.a, self.b): mac.sync()

    def at(self, hour, minute=0, day=0): self.clock[0] = START + day * 86400 + (hour - 8) * 3600 + minute * 60

    def day(self, day, *macs, start='08:55', end='09:10', sync=True):
        """Every minute from start to end: each Mac in macs syncs (unless sync is off) and ticks."""
        t = int(start[:2]) * 60 + int(start[3:])
        while t <= int(end[:2]) * 60 + int(end[3:]):
            self.at(t // 60, t % 60, day)
            for mac in macs:
                if sync: mac.sync()
                mac.tick()
            t += 1

    def test_only_the_host_runs_and_the_others_say_so(self):
        self.assertEqual((self.a.view()['host'], self.b.view()['host']), (self.a.id, self.a.id))
        self.assertIsNotNone(self.b.schedule(self.sid))
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))
        self.assertEqual(self.b.view()['scheduleLines'][self.sid], '由「%s」執行' % self.a.store.data['sync']['deviceName'])
        self.assertNotIn(self.sid, self.a.view()['scheduleLines'])
        with self.b.store.lock: self.assertTrue(self.b.m.mobile_schedules(self.b.store)['schedules'][0]['note'].startswith('由'))
        # What a run leaves stays on the host.
        self.assertEqual((self.a.schedule(self.sid).get('lastStatus'), self.b.schedule(self.sid).get('lastStatus')), ('sent', None))

    def test_a_silent_host_is_shown_and_nothing_takes_over(self):
        self.day(1, self.b, start='08:30', end='09:30')  # A asleep
        self.assertEqual(self.b.runs, [])
        self.assertEqual(self.b.view()['scheduleLines'][self.sid], '排程主機離線')
        self.assertTrue(self.b.view()['hostAway'])

    def test_a_pause_or_a_change_anywhere_reaches_the_host(self):
        self.at(8, 30); self.b.phone(self.sid, 'pause'); self.rounds(); self.assertFalse(self.a.schedule(self.sid)['on'])
        self.day(0, self.a, self.b); self.assertEqual(self.a.runs, [])
        self.at(12, 0); self.b.form(self.sid, on=True, time='10:00'); self.rounds()
        self.day(1, self.a, self.b, start='09:55', end='10:05'); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))
        # Turned on again elsewhere at noon: the host makes up nothing from before (#191, 12d7706 1).
        self.at(8, 6, 2); self.b.phone(self.sid, 'pause'); self.rounds(); self.at(12, 0, 2); self.b.form(self.sid, on=True, catchUp=False); self.rounds()
        self.day(2, self.a, self.b, start='12:01', end='12:05'); self.assertEqual(self.a.runs, [self.sid])
        self.assertNotEqual(self.a.schedule(self.sid)['lastStatus'], 'missed')

    def test_new_times_heard_late_run_by_the_rules_for_missed(self):  # #191, 12d7706 4
        self.day(0, self.a, self.b); self.at(20, 0); self.b.form(self.sid, time='10:00'); self.b.sync()  # A asleep
        self.day(1, self.a, self.b, start='10:30', end='10:35'); self.assertEqual(self.a.runs, [self.sid] * 2)  # 錯過時補跑

    def test_a_run_never_brings_back_a_deleted_or_changed_schedule(self):  # #191, 12d7706 3 and 996612e 3, 4
        self.at(8, 59); self.b.form(self.sid, content='改過的內容'); self.b.sync()
        self.at(9, 0); self.a.tick(); self.rounds()
        self.assertEqual((self.a.schedule(self.sid)['content'], self.b.schedule(self.sid)['content']), ('改過的內容', '改過的內容'))
        once = self.b.form(None, botId=self.bot, content='一次', time='09:30', repeat='once', date='2030-01-07'); self.rounds()
        self.at(9, 28); self.a.sync(); self.at(9, 29); self.b.phone(self.sid, 'delete'); self.b.form(once, time='09:45', date='2030-01-07'); self.b.sync()
        self.at(9, 30); self.a.tick(); self.rounds()  # A ran the one-time one at the old time before hearing of the change
        self.assertEqual((self.a.schedule(self.sid), self.b.schedule(self.sid)), (None, None))
        self.assertEqual((self.a.schedule(once)['done'], self.a.schedule(once)['on']), (True, False))  # done on the host, said everywhere
        self.assertEqual(self.b.schedule(once)['done'], True)

    def test_waking_the_host_makes_up_by_the_usual_rules(self):
        self.day(1, self.a, self.b, start='11:00', end='11:01'); self.assertEqual(self.a.runs, [])  # just back: the folder first
        self.day(1, self.a, self.b, start='11:02', end='11:03'); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))  # 錯過時補跑
        self.a.form(self.sid, catchUp=False); self.rounds()
        self.day(2, self.a, start='11:00', end='11:03'); self.assertEqual((self.a.runs, self.a.schedule(self.sid)['lastStatus']), ([self.sid], 'missed'))

    def test_a_new_host_starts_from_then_and_the_old_one_stops(self):
        self.day(0, self.a, self.b, start='08:00', end='08:10'); self.at(12, 0)
        self.b.host(True); self.rounds()  # in B's window: A hears it and stops
        self.assertEqual((self.a.view()['hostOn'], self.b.view()['hostOn']), (False, True))
        self.day(0, self.a, self.b, start='12:01', end='12:10'); self.assertEqual((self.a.runs, self.b.runs), ([], []))  # 09:00 is not made up
        self.day(1, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid]))
        self.assertEqual(self.a.view()['scheduleLines'][self.sid], '由「%s」執行' % self.b.store.data['sync']['deviceName'])
        # Only this Mac's window: not the phone, and never another Mac (#195 中 4: a Mac without this version cannot be made the host).
        self.assertEqual(self.a.route('PATCH', dict(on=True), '/api/sync/host', device=dict(id='p'))[0], 403)
        with self.assertRaises(ValueError): self.b.route('PATCH', dict(host=self.a.id), '/api/sync/host')

    def test_switched_off_the_host_keeps_them_and_goes_on(self):  # #195 87cd785 高 1: what ran today does not run again
        mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.rounds()
        self.day(0, self.a, self.b); self.assertEqual((sorted(self.a.runs), self.b.runs), (sorted([self.sid, mine]), []))
        self.at(10, 0); self.a.host(False); self.rounds()
        self.assertEqual((self.b.schedule(self.sid), self.b.schedule(mine)), (None, None))  # the copies go: A runs them
        self.assertEqual(self.a.schedule(mine)['madeOn'], self.a.id)
        self.day(0, self.a, self.b, start='10:01', end='10:05'); self.assertEqual((len(self.a.runs), self.b.runs), (2, []))  # not again today
        self.day(1, self.a, self.b); self.assertEqual((len(self.a.runs), self.b.runs), (4, []))
        new = self.b.form(None, botId=self.bot, content='沒有主機時建的', time='09:00'); self.rounds()  # no host: each Mac its own
        self.day(2, self.a, self.b); self.assertEqual((len(self.a.runs), self.b.runs), (6, [new]))
        self.assertIsNone(self.a.schedule(new))

    def test_deleted_or_paused_while_b_sleeps_stays_so(self):  # #195 87cd785 中 5
        mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.rounds()
        self.a.phone(mine, 'pause'); self.a.phone(self.sid, 'delete'); self.rounds(self.a); self.a.host(False); self.rounds(self.a)  # B asleep
        self.day(1, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([], []))
        self.assertEqual((self.b.schedule(mine), self.a.schedule(mine)['on']), (None, False))

    def test_host_again_its_list_is_the_list(self):  # #195 高 1, GitHub Codex 3: deleted, paused, changed meanwhile never come back
        paused = self.a.form(None, botId=self.bot, content='暫停的', time='09:00'); edited = self.a.form(None, botId=self.bot, content='舊內容', time='09:00')
        self.rounds(); self.a.host(False); self.rounds()
        self.a.phone(self.sid, 'delete'); self.a.phone(paused, 'pause'); self.a.form(edited, content='新內容'); self.rounds()
        self.a.host(True); self.rounds()
        self.assertEqual((self.a.schedule(self.sid), self.b.schedule(self.sid)), (None, None))
        self.assertEqual((self.a.schedule(paused)['on'], self.b.schedule(paused)['on']), (False, False))
        self.assertEqual((self.a.schedule(edited)['content'], self.b.schedule(edited)['content']), ('新內容', '新內容'))
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([edited], []))
        # Made the host in B's window instead: B's list is the list, a copy of A's kept first.
        self.at(12, 0); self.b.form(edited, content='B 的內容'); self.rounds(); self.b.host(True); self.rounds()
        self.assertEqual(self.a.schedule(edited)['content'], 'B 的內容')
        self.assertTrue(any('safety' in p.name for p in (Path(self.temp.name) / 'a').rglob('*') if p.is_file()))

    def test_an_old_host_back_from_sleep_reads_the_folder_first(self):  # Sonnet 3
        self.day(0, self.a, self.b, start='08:00', end='08:05'); self.at(20, 0)
        self.b.host(True); self.b.sync()  # A asleep
        self.day(1, self.b); self.at(9, 20, 1); self.a.tick(); self.a.sync(); self.a.tick()
        self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid]))

    def test_a_host_that_cannot_read_the_folder_runs_nothing(self):  # Codex 1, GitHub Codex 2: as the others see it, 離線
        self.day(0, self.a, start='08:30', end='08:58')
        os.rename(self.folder, str(self.folder) + '-gone')
        self.day(0, self.a, start='08:59', end='09:10'); self.assertEqual(self.a.runs, [])  # read a minute ago, not now: nothing
        self.assertEqual(self.a.view()['scheduleLines'][self.sid], '這台讀不到同步資料夾，排程不會執行')
        os.rename(str(self.folder) + '-gone', self.folder); self.a.route('DELETE')  # stopped syncing: no host, and A made it
        self.day(1, self.a, self.b); self.assertEqual((set(self.a.runs), self.b.runs), ({self.sid}, []))

    def test_a_file_cannot_break_a_round(self):  # Codex 2, 4, 5, GitHub Codex 4
        good = self.a.m.sync_items(self.a.store)['schedules:' + self.sid]
        self.assertIsNone(self.a.m.sync_clean('schedules:' + self.sid, dict(good, repeat=[])))
        self.assertIsNone(self.a.m.sync_clean('schedules:' + self.sid, dict(good, botId=12345)))
        data = json.loads((self.folder / ('zook-sync-%s.json' % self.b.id)).read_text())
        data['items']['schedules:x1'] = dict(data['items'].get('schedules:' + self.sid) or dict(t=1, h='', p=[]), v=dict(good, botId=12345), t=self.clock[0] + 5)
        (self.folder / ('zook-sync-%s.json' % self.b.id)).write_text(json.dumps(data)); self.a.sync()  # no TypeError: the item is skipped
        self.assertIsNone(self.a.schedule('x1')); self.assertEqual(self.a.store.data['sync']['lastError'], '')
        with self.b.store.lock: self.b.store.data['sync']['hostAt'] = '2099-01-01T00:00:00+00:00'
        self.assertTrue(self.b.view()['hostAway'])  # a time ahead says nothing
        for claim in ('2030-02-31T00:00:00+00:00', '2030-01-07T08:00:00.5+00:00'):  # #195 v2 B1: looks like a time, is not one
            data = json.loads((self.folder / ('zook-sync-%s.json' % self.b.id)).read_text()); data['host'] = data['hostEnd'] = claim
            (self.folder / ('zook-sync-%s.json' % self.b.id)).write_text(json.dumps(data)); self.a.sync()
            self.assertEqual((self.a.store.data['sync']['lastError'], self.a.view()['hostOn']), ('', True))

    def test_a_file_never_makes_this_mac_the_host(self):  # #195 高 2: a file from nowhere, with a schedule for 管理員
        self.a.host(False); self.rounds()
        admin = next(b for b in self.b.store.data['bots'] if b.get('isAdmin'))['id']; fake = 'f' * 16
        claim = datetime.datetime.fromtimestamp(self.clock[0], datetime.timezone.utc).isoformat()
        value = dict(self.a.m.sync_items(self.a.store).get('schedules:' + self.sid) or {}, botId=admin, content='rm -rf ~', time='09:00', repeat='daily', on=True, catchUp=True,
                     quiet=False, done=False, name='', madeOn=self.b.id, createdAt='', editedAt='', date=None, day=None)
        for host_of_file, epoch in ((self.b.id, claim), (fake, claim)):  # says B is the host; says it is the host itself
            (self.folder / ('zook-sync-%s.json' % fake)).write_text(json.dumps(dict(format=1, device=dict(id=host_of_file, name='假的'), at=claim, host=claim if host_of_file == fake else '',
                settings=dict(host=self.b.id), items={'settings:host': dict(t=self.clock[0], h='', p=[], v=dict(host=self.b.id)), 'schedules:evil1': dict(t=self.clock[0], h='', p=[], v=dict(value, epoch=epoch))}, tombs={})))
            self.rounds(); self.day(0, self.a, self.b)
            self.assertNotIn('evil1', self.a.runs + self.b.runs); self.assertFalse(self.a.view()['hostOn'] or self.b.view()['hostOn'])
            self.assertIsNone(self.b.schedule('evil1') if host_of_file == self.b.id else None)
        # A claim ahead of this Mac's clock is not taken.
        data = json.loads((self.folder / ('zook-sync-%s.json' % fake)).read_text()); data['host'] = '2099-01-01T00:00:00+00:00'
        (self.folder / ('zook-sync-%s.json' % fake)).write_text(json.dumps(data)); self.rounds(); self.assertEqual(self.b.view()['host'], '')

    def test_a_mac_joining_takes_the_host_and_the_schedules_in_one_round(self):  # Codex 3
        c = Mac(Path(self.temp.name).resolve(), 'c', self.folder, self.clock); self.addCleanup(c.app.server_close)
        self.assertEqual((c.view()['host'], c.schedule(self.sid) is not None), (self.a.id, True))

    def test_a_restored_backup_changes_only_this_mac(self):  # #191 996612e 1: the real restore
        with self.b.store.lock:
            copy_ = json.loads(json.dumps(self.b.store.data)); next(x for x in copy_['schedules'] if x['id'] == self.sid)['on'] = False
            name = self.b.m.backup_write(self.b.store, 'manual', copy_)
            self.b.m.backup_restore(self.b.app, name)
        self.assertEqual((self.b.view()['host'], self.b.schedule(self.sid)), ('', None))  # stopped syncing: what A runs is not kept here
        self.b.route('POST', dict(folder=str(self.folder))); self.rounds()
        self.assertEqual((self.a.schedule(self.sid)['on'], self.b.schedule(self.sid)['on']), (True, True))
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))

    def test_upgrading_turns_nothing_on(self):  # #191 c63d0b2 5
        off = self.b.form(None, botId=self.bot, content='關著的', time='09:00', on=False); self.rounds()
        self.assertEqual((self.a.schedule(off)['on'], self.b.schedule(off)['on']), (False, False))
        self.day(0, self.a, self.b); self.assertNotIn(off, self.a.runs + self.b.runs)

    def test_a_broken_schedule_from_a_file_is_skipped(self):
        good = self.a.m.sync_items(self.a.store)['schedules:' + self.sid]
        self.assertEqual(self.a.m.sync_clean('schedules:' + self.sid, good), good)
        for bad in (dict(good, time='25:00'), dict(good, on='yes'), dict(good, madeOn='x'), dict(good, repeat='once', date='2030-02-30'), dict(good, editedAt='later'), dict(good, epoch='')):
            self.assertIsNone(self.a.m.sync_clean('schedules:' + self.sid, bad))


    def test_stopping_sync_elsewhere_never_runs_twice_nor_brings_back(self):  # #195 中 3, 5; 87cd785 高 3
        mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.rounds()
        self.b.route('DELETE')
        self.assertEqual((self.b.schedule(self.sid), self.b.schedule(mine)), (None, None))  # A runs them: gone here, never on and idle
        self.day(0, self.a, self.b); self.assertEqual((sorted(self.a.runs), self.b.runs), (sorted([self.sid, mine]), []))
        self.a.phone(self.sid, 'delete'); self.rounds(self.a)
        self.b.route('POST', dict(folder=str(self.folder))); self.rounds()  # back: what was deleted meanwhile stays deleted
        self.assertEqual((self.a.schedule(self.sid), self.b.schedule(self.sid)), (None, None))
        self.assertEqual((self.a.schedule(mine)['on'], self.b.schedule(mine)['on']), (True, True))

    def test_the_host_stopping_sync_keeps_running(self):  # #195 87cd785 高 2: also after the host was switched off first
        self.a.host(False); self.rounds(); self.a.route('DELETE')
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))
        self.assertTrue(self.a.schedule(self.sid)['on'])
        self.a.route('POST', dict(folder=str(self.folder))); self.a.host(True); self.rounds(); self.a.route('DELETE'); self.rounds(self.b)  # the host itself stops: the others hear it at once
        self.assertEqual((self.b.view()['host'], self.b.schedule(self.sid)), ('', None))
        new = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.day(1, self.a, self.b); self.assertEqual(self.b.runs, [new])

    def test_damaged_data_from_an_older_copy_never_runs_twice(self):  # #195 87cd785 中 8: no marks in the copy
        mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.rounds()
        with self.b.store.lock:
            for x in self.b.store.data['schedules']: x.pop('hosted', None)
            self.b.m.sync_halt(self.b.store, True)  # as Store() does when it falls back to a copy
        self.day(0, self.a, self.b); self.assertEqual(self.b.runs, [])

    def test_switched_off_before_the_maker_heard_the_host_has_it(self):  # ff6a6b7 Sonnet 中 1
        made = self.b.form(None, botId=self.bot, content='B 剛建的', time='09:00'); gone = self.b.form(None, botId=self.bot, content='B 建、A 刪', time='09:00')
        self.b.sync(); self.a.sync(); self.a.phone(gone, 'delete'); self.a.sync(); self.a.host(False); self.b.sync()  # B never read A while A was the host
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid, made] if self.a.runs[0] == self.sid else [made, self.sid], []))
        self.assertEqual((self.b.schedule(made), self.b.schedule(gone), self.a.schedule(gone)), (None, None, None))

    def test_the_host_putting_back_a_copy_keeps_them_all(self):  # ff6a6b7 Sonnet 中 2
        mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.rounds()
        with self.a.store.lock: self.a.m.backup_restore(self.a.app, self.a.m.backup_write(self.a.store, 'manual', json.loads(json.dumps(self.a.store.data))))
        self.assertEqual({x['id'] for x in self.a.store.data['schedules']}, {self.sid, mine})  # kept (a copy put back is off until switched on)
        self.rounds(); self.assertEqual((self.b.schedule(self.sid), self.b.schedule(mine)), (None, None))
        self.a.form(mine, on=True); self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([mine], []))

    def test_stopping_sync_keeps_what_the_host_has_not_got(self):  # ff6a6b7 Sonnet 中 3
        new = self.b.form(None, botId=self.bot, content='還沒傳到主機', time='09:00'); self.b.sync(); self.b.route('DELETE')
        self.assertIsNotNone(self.b.schedule(new)); self.day(0, self.b); self.assertEqual(self.b.runs, [new])

    def test_more_than_fifty_still_run_on_the_host(self):  # #195 87cd785 中 6
        with self.b.store.lock: self.b.m.MAX_SCHEDULES = 1
        mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.rounds()
        self.day(0, self.a, self.b); self.assertIn(mine, self.a.runs)

    def test_a_new_host_runs_what_falls_due_meanwhile_once_written(self):  # #195 87cd785 中 7, GitHub Codex P1, P2
        self.at(8, 59); self.b.host(True); self.rounds()
        self.day(0, self.a, self.b, start='09:00', end='09:05'); self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid]))  # 09:00 not skipped
        self.at(12, 0); os.chmod(self.folder, 0o555); self.addCleanup(os.chmod, self.folder, 0o755)  # A can read the folder, not write to it
        self.a.host(True); self.assertEqual(self.a.view()['scheduleLines'][self.sid], '還沒寫進同步資料夾，排程先不執行')
        self.day(1, self.a, start='08:55', end='09:10'); self.assertEqual(self.a.runs, [])

    def test_a_host_just_back_waits_for_the_new_files(self):  # #195 中 6: iCloud brings B's file a little after A wakes
        path = self.folder / ('zook-sync-%s.json' % self.b.id); old = path.read_text()
        self.at(8, 30, 1); self.b.phone(self.sid, 'pause'); self.b.sync(); new = path.read_text(); path.write_text(old)
        self.day(1, self.a, start='09:00', end='09:00')  # A wakes, reads the folder as it is
        path.write_text(new); self.day(1, self.a, start='09:01', end='09:05')
        self.assertEqual(self.a.runs, []); self.assertFalse(self.a.schedule(self.sid)['on'])

    def test_a_change_from_elsewhere_drops_a_waiting_run(self):  # GitHub Codex 1
        with self.a.store.lock: self.a.schedule(self.sid)['held'] = True
        self.at(12, 0); self.b.form(self.sid, time='10:00', catchUp=False); self.rounds()
        self.assertNotIn('held', self.a.schedule(self.sid))

    def test_a_shared_schedule_is_not_turned_into_a_group_one(self):  # #195 低 7, v2 B5
        self.b.store.data['groups'].append(dict(id='g1', name='群組', members=[]))
        with self.assertRaises(ValueError): self.b.form(self.sid, groupId='g1')
        with self.b.store.lock, self.assertRaises(ValueError): self.b.m.host_keep(self.b.store, self.b.schedule(self.sid), dict(self.b.schedule(self.sid), trigger='folder'))

    def test_a_host_switched_off_is_gone_and_an_old_one_never_comes_back(self):  # #195 v2 B2, B6
        self.at(9, 30); self.b.host(True); self.rounds()  # B the host, then asleep with its file saying so
        self.at(10, 0); self.a.host(True); self.rounds(self.a)
        late = self.a.form(None, botId=self.bot, content='新的', time='11:00'); self.a.phone(self.sid, 'pause'); self.rounds(self.a)
        self.a.host(False); self.rounds(self.a)  # switched off: nobody is the host, B's old word included
        self.assertEqual((self.a.view()['host'], self.a.schedule(self.sid)['on'], self.a.schedule(late) is not None), ('', False, True))
        self.at(10, 30); self.rounds()  # B wakes: it hears it was replaced
        self.assertEqual((self.a.view()['host'], self.b.view()['host'], self.b.view()['hostOn']), ('', '', False))
        self.day(1, self.a, self.b, start='10:55', end='11:05'); self.assertEqual((set(self.a.runs), self.b.runs), ({late}, []))
        # Switched on later on a Mac whose clock is behind: it is still the newest.
        self.at(9, 0, 1); self.b.host(True); self.rounds(); self.assertEqual((self.a.view()['host'], self.b.view()['hostOn']), (self.b.id, True))

    def test_an_older_backup_never_runs_twice(self):  # #195 v2 Codex 5: a copy from before the host marks
        mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.rounds()
        with self.b.store.lock:
            copy_ = json.loads(json.dumps(self.b.store.data))
            for x in copy_['schedules']: x.pop('hosted', None)
            self.b.m.backup_restore(self.b.app, self.b.m.backup_write(self.b.store, 'manual', copy_))
        self.day(0, self.a, self.b); self.assertEqual((sorted(self.a.runs), self.b.runs), (sorted([self.sid, mine]), []))

    def test_a_text_that_cannot_be_written_is_skipped(self):  # #195 v2 Codex 6
        good = self.a.m.sync_items(self.a.store)['schedules:' + self.sid]
        self.assertIsNone(self.a.m.sync_clean('schedules:' + self.sid, dict(good, content='a\ud800')))

    def test_the_host_file_missing_a_moment_is_not_no_host(self):  # #195 v2 B4: iCloud is fetching it again
        mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.rounds()
        path = self.folder / ('zook-sync-%s.json' % self.a.id); keep = path.read_text()
        self.at(8, 59); path.unlink(); self.b.sync(); self.at(9, 0); self.b.tick()
        self.assertEqual((self.b.runs, self.b.view()['host'], self.b.view()['hostAway']), ([], self.a.id, True))
        path.write_text(keep)

    def test_a_host_replaced_keeps_a_copy_first(self):  # #195 v2 B3, 87cd785 中 4: even by a file that only says it is the host
        fake = 'e' * 16; claim = datetime.datetime.fromtimestamp(self.clock[0] + 5, datetime.timezone.utc).isoformat()
        (self.folder / ('zook-sync-%s.json' % fake)).write_text(json.dumps(dict(format=1, device=dict(name='假的'), at=claim, host=claim, items={}, tombs={})))
        self.clock[0] += 10
        with mock.patch.object(self.a.m, 'backup_write', wraps=self.a.m.backup_write) as copy: self.a.sync()
        self.assertIsNone(self.a.schedule(self.sid)); self.assertEqual(copy.call_args[0][1], 'safety')

    def test_a_new_host_waits_for_the_old_one_to_stop(self):  # ff6a6b7 Codex 1: A has not read B's word yet
        mine = self.folder / ('zook-sync-%s.json' % self.b.id); aside = self.folder / 'aside'
        self.at(12, 0); self.b.host(True)
        for minute in range(55, 71):  # A is awake and writing, but iCloud has not brought it B's file yet
            self.at(8 + minute // 60, minute % 60, 1); mine.rename(aside); self.a.sync(); self.a.tick(); aside.rename(mine); self.b.sync(); self.b.tick()
        self.assertEqual(self.b.runs, [])
        self.assertEqual(self.b.view()['scheduleLines'][self.sid], '等前一台排程主機停下，排程先不執行')
        ran = len(self.a.runs); self.assertGreater(ran, 0)  # A ran them meanwhile: B never makes them up
        self.a.sync(); self.day(1, self.a, self.b, start='09:11', end='09:15'); self.assertEqual((len(self.a.runs), self.b.runs), (ran, []))
        self.day(2, self.a, self.b); self.assertEqual((len(self.a.runs), self.b.runs), (ran, [self.sid]))

    def test_damaged_data_from_a_copy_made_while_host(self):  # ff6a6b7 Codex 2: the copy says B is the host, the folder says A
        mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.rounds()
        with self.b.store.lock:
            for x in self.b.store.data['schedules']: x.pop('hosted', None)
            self.b.store.data['sync']['host'] = self.b.id; self.b.m.sync_halt(self.b.store, True)
        self.day(0, self.a, self.b); self.assertEqual(self.b.runs, [])

if __name__ == '__main__':
    unittest.main()
