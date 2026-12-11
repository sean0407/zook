# -*- coding: utf-8 -*-
"""#414b 排程主機: with 多台 Mac 同步 and a host picked, the Bots' timed schedules travel to every Mac and run only on the host.
The cases come from the reviews of #191 (the manual handover this replaces): pausing, deleting, new times, waking, restoring, upgrading.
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
        self.b.route('PATCH', dict(host=self.a.id), '/api/sync/host')  # picked in B's window
        self.rounds()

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
        self.day(1, self.a, self.b, start='11:00', end='11:01'); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))  # 錯過時補跑
        self.a.form(self.sid, catchUp=False); self.rounds()
        self.day(2, self.a, start='11:00', end='11:01'); self.assertEqual((self.a.runs, self.a.schedule(self.sid)['lastStatus']), ([self.sid], 'missed'))

    def test_a_new_host_starts_from_then_and_the_old_one_stops(self):
        self.day(0, self.a, self.b, start='08:00', end='08:10'); self.at(12, 0)
        self.b.route('PATCH', dict(host=self.b.id), '/api/sync/host'); self.rounds()
        self.day(0, self.a, self.b, start='12:01', end='12:10'); self.assertEqual((self.a.runs, self.b.runs), ([], []))  # 09:00 is not made up
        self.day(1, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid]))
        self.assertEqual(self.a.view()['scheduleLines'][self.sid], '由「%s」執行' % self.b.store.data['sync']['deviceName'])
        # Only a Mac's window picks it: not the phone, not a file with something that is not a Mac's id.
        self.assertEqual(self.b.route('PATCH', dict(host=self.a.id), '/api/sync/host', device=dict(id='p'))[0], 403)
        with self.assertRaises(ValueError): self.b.route('PATCH', dict(host='0123456789abcdef'), '/api/sync/host')
        self.assertIsNone(self.a.m.sync_clean('settings:host', dict(host='x')))

    def test_with_no_host_each_mac_runs_only_its_own(self):
        mine = self.b.form(None, botId=self.bot, content='B 的', time='09:00'); self.rounds()
        self.a.route('PATCH', dict(host=''), '/api/sync/host'); self.rounds()
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], [mine]))
        self.assertEqual(self.b.view()['scheduleLines'][self.sid], '在建立它的 Mac 執行；這裡的修改不會同步')
        self.a.phone(self.sid, 'pause'); self.rounds()  # no longer synced: nothing is deleted or changed elsewhere
        self.assertTrue(self.b.schedule(self.sid)['on']); self.assertIsNotNone(self.a.schedule(mine))

    def test_deleted_here_while_no_host_never_deletes_it_elsewhere(self):  # Sonnet 1
        self.a.route('PATCH', dict(host=''), '/api/sync/host'); self.rounds()
        self.b.phone(self.sid, 'delete'); self.rounds()
        self.a.route('PATCH', dict(host=self.a.id), '/api/sync/host'); self.rounds()
        self.assertIsNotNone(self.a.schedule(self.sid))

    def test_an_old_host_back_from_sleep_reads_the_folder_first(self):  # Sonnet 3
        self.day(0, self.a, self.b, start='08:00', end='08:05'); self.at(20, 0)
        self.b.route('PATCH', dict(host=self.b.id), '/api/sync/host'); self.b.sync()  # A asleep
        self.day(1, self.b); self.at(9, 20, 1); self.a.tick(); self.a.sync(); self.a.tick()
        self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid]))

    def test_a_host_that_cannot_read_the_folder_runs_nothing(self):  # Codex 1: as the others see it, 離線
        os.rename(self.folder, str(self.folder) + '-gone')
        self.day(0, self.a); self.assertEqual(self.a.runs, [])
        self.assertEqual(self.a.view()['scheduleLines'][self.sid], '這台讀不到同步資料夾，排程不會執行')
        os.rename(str(self.folder) + '-gone', self.folder); self.a.route('DELETE'); self.day(1, self.a); self.assertEqual(self.a.runs, [])  # stopped syncing: the same

    def test_a_file_cannot_break_a_round_or_pick_a_mac_that_is_not_there(self):  # Codex 2, 4, 5
        good = self.a.m.sync_items(self.a.store)['schedules:' + self.sid]
        self.assertIsNone(self.a.m.sync_clean('schedules:' + self.sid, dict(good, repeat=[])))
        with self.b.store.lock: self.assertFalse(self.b.m.sync_put(self.b.store, 'settings:host', dict(host='0123456789abcdef')))
        self.assertEqual(self.b.view()['host'], self.a.id)
        with self.b.store.lock: next(o for o in self.b.store.data['sync']['others'] if o['id'] == self.a.id)['at'] = '2099-01-01T00:00:00+00:00'
        self.assertTrue(self.b.view()['hostAway'])  # a time ahead says nothing

    def test_a_mac_joining_takes_the_host_and_the_schedules_in_one_round(self):  # Codex 3
        c = Mac(Path(self.temp.name).resolve(), 'c', self.folder, self.clock); self.addCleanup(c.app.server_close)
        self.assertEqual((c.view()['host'], c.schedule(self.sid) is not None), (self.a.id, True))

    def test_a_restored_backup_changes_only_this_mac(self):  # #191 996612e 1: the real restore
        with self.b.store.lock:
            copy_ = json.loads(json.dumps(self.b.store.data)); next(x for x in copy_['schedules'] if x['id'] == self.sid)['on'] = False
            name = self.b.m.backup_write(self.b.store, 'manual', copy_)
            self.b.m.backup_restore(self.b.app, name)
        self.assertEqual(self.b.view()['host'], self.a.id)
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
        for bad in (dict(good, time='25:00'), dict(good, on='yes'), dict(good, madeOn='x'), dict(good, repeat='once', date='2030-02-30'), dict(good, editedAt='later')):
            self.assertIsNone(self.a.m.sync_clean('schedules:' + self.sid, bad))


if __name__ == '__main__':
    unittest.main()
