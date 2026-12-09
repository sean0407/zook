# -*- coding: utf-8 -*-
"""#414 (改手動接手): a Bot schedule travels with 多台 Mac 同步 and runs only on the Mac responsible for it; no other Mac ever runs it by
itself. A Mac silent for 15 minutes is shown as 離線 and the user gives the schedule to another Mac. 啟用 is 「暫停優先」, with no clock.
Each case is one of the release review's findings: nothing runs twice, and nothing stops without something shown.
Each Mac is its own copy of the backend (its own module), and the two share one temporary folder, as two Macs share iCloud Drive."""
import datetime, importlib.util, json, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
START = datetime.datetime(2030, 1, 7, 8, 0).timestamp()  # 08:00 on the Macs' clock, after anything the real clock stamps


class Mac:
    def __init__(self, root, name, folder, clock):
        spec = importlib.util.spec_from_file_location('zook_handover_' + name, ROOT / 'backend/server.py')
        self.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.m)
        self.store = self.m.Store(root / name)
        self.app = self.m.App(('127.0.0.1', 0), self.store, str(root), 'token-' + name)
        self.m.handover_clock = lambda: clock[0]
        self.m.inventory_for = lambda store, **k: None
        self.m.log_activity = lambda *a, **k: None
        self.runs = []
        self.app.run_schedule = lambda item, inventory, extra='': self.runs.append(item['id'])  # never a CLI: only who ran what
        with self.store.lock:
            state = self.m.sync_state(self.store); state['folder'] = str(folder); self.m.sync_marks(self.store, reset=True); self.store.save()
        self.id, self.clock = state['deviceId'], clock

    def sync(self): self.m.sync_pass(self.app)
    def tick(self): self.app.run_schedules(datetime.datetime.fromtimestamp(self.clock[0]))
    def schedule(self, sid): return self.store.find('schedules', sid)
    def view(self, sid):
        with self.store.lock: return self.m.handover_view(self.store).get(sid)
    def window(self, sid, on):  # the 啟用 switch in this Mac's window (handler.py PATCH)
        with self.store.lock:
            item = self.schedule(sid); was = item.get('on', True) is not False; item['on'] = on; self.m.handover_window_switch(self.store, item, was)
    def phone(self, sid, action, owner=None):
        with self.store.lock: self.m.mobile_schedule_action(self.store, sid, action, owner)
    def route(self, method, body=None):  # 設定 > 多台 Mac 同步, in this Mac's window
        handler = type('H', (), dict(device=None, command=method, server=self.app, body=lambda h: body or {}, respond=lambda h, code, data: data, error=lambda h, code, text: text))()
        return self.m.sync_route(handler, self.store, ['api', 'sync'], '/api/sync')


class HandoverTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1', 'ZOOK_SKIP_UPDATE_CHECK': '1', 'ZOOK_SHELL_ENV': '0'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); root = Path(self.temp.name).resolve()
        os.environ['ZOOK_SECRETS_DIR'] = str(root / 'secrets')
        self.folder = root / 'cloud'; self.folder.mkdir(); self.clock = [START]
        self.a, self.b = Mac(root, 'a', self.folder, self.clock), Mac(root, 'b', self.folder, self.clock)
        for mac in (self.a, self.b): self.addCleanup(mac.app.server_close)
        with self.a.store.lock:
            bot = next(b for b in self.a.store.data['bots'] if not b.get('isAdmin'))
            self.sid = 'sched1'
            self.a.store.data['schedules'].append(dict(id=self.sid, botId=bot['id'], content='整理今天的信', time='09:00', repeat='daily', on=True, catchUp=True,
                                                       createdAt=self.a.m.NOW(), since=datetime.datetime.fromtimestamp(START).isoformat()))
        self.rounds()

    def at(self, hour, minute=0, day=0):
        self.clock[0] = START + day * 86400 + (hour - 8) * 3600 + minute * 60

    def minutes(self, day, start, end, *macs):
        """Sync every minute from start to end ('HH:MM'), as a Mac that is open does twice a minute."""
        t = int(start[:2]) * 60 + int(start[3:])
        while t <= int(end[:2]) * 60 + int(end[3:]):
            self.at(t // 60, t % 60, day)
            for mac in macs: mac.sync()
            t += 1

    def rounds(self, *macs):
        for _ in range(2):
            for mac in macs or (self.a, self.b): mac.sync()

    def day(self, day, *macs, start='08:55', end='09:10'):
        """Every minute from start to end: each Mac in macs syncs, then every Mac that is open ticks."""
        t = int(start[:2]) * 60 + int(start[3:])
        while t <= int(end[:2]) * 60 + int(end[3:]):
            self.at(t // 60, t % 60, day)
            for mac in macs: mac.sync()
            for mac in macs: mac.tick()
            t += 1

    def test_only_the_responsible_mac_runs_it_and_a_silent_one_is_shown_never_taken_over(self):
        item = self.b.schedule(self.sid)
        self.assertEqual((item['owner'], item['on']), (self.a.id, True))  # made on in A's window: on at B too; A runs it
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))
        self.assertEqual(self.b.view(self.sid)['problem'], '')
        # A goes silent (asleep, or its folder broken: B cannot tell). B shows it after 15 minutes and still never runs it.
        self.day(1, self.b, start='08:30', end='08:44'); self.assertEqual(self.b.view(self.sid)['problem'], '')
        self.day(1, self.b, start='08:45', end='09:30'); self.assertEqual(self.b.view(self.sid)['problem'], '負責的 Mac 離線')
        self.assertEqual(self.b.runs, [])
        # A unreadable small file is the same: never a reason to run it here (finding 4).
        (self.folder / ('zook-alive-%s.json' % self.a.id)).write_text('{', encoding='utf-8')
        self.day(2, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid] * 3, []))  # A makes up the day it slept (錯過時補跑)

    def test_pause_wins_with_no_clock_and_turning_on_is_only_in_a_window(self):
        with self.b.store.lock: self.b.m.handover_clock = lambda: self.clock[0] - 300  # B's clock 5 minutes behind (finding 3)
        self.a.window(self.sid, True); self.b.phone(self.sid, 'pause'); self.rounds()  # paused on B's phone after A's window: off everywhere
        self.assertEqual((self.a.schedule(self.sid)['on'], self.b.schedule(self.sid)['on']), (False, False))
        with self.assertRaises(ValueError): self.b.phone(self.sid, 'resume')
        self.b.window(self.sid, True); self.rounds(); self.assertTrue(self.a.schedule(self.sid)['on'])
        # Turned on in A's window and paused on B's phone between two rounds: pause wins, on both.
        self.b.window(self.sid, False); self.rounds(); self.a.window(self.sid, True); self.b.window(self.sid, True); self.rounds()
        self.b.phone(self.sid, 'pause'); self.a.window(self.sid, False); self.a.window(self.sid, True); self.rounds()
        self.assertEqual((self.a.schedule(self.sid)['on'], self.b.schedule(self.sid)['on']), (False, False))
        # A pause from a Bot or a done one-time schedule, while the switch was already off once before, still travels (finding 8).
        self.a.window(self.sid, True); self.rounds(); self.assertTrue(self.b.schedule(self.sid)['on'])
        with self.a.store.lock: self.a.m.schedule_fields(self.a.store, dict(on=False), self.a.schedule(self.sid))  # zook_update_schedule
        self.rounds(); self.assertFalse(self.b.schedule(self.sid)['on'])
        # A Bot's tool turning it on stays on that Mac.
        with self.a.store.lock: self.a.m.schedule_fields(self.a.store, dict(on=True), self.a.schedule(self.sid))
        self.rounds(); self.assertEqual((self.a.schedule(self.sid)['on'], self.b.schedule(self.sid)['on']), (True, False))
        self.assertFalse(any(self.a.m.device_may(method, path) for method, path in (('PATCH', '/api/schedules/' + self.sid), ('POST', '/api/schedules'))))

    def test_given_to_another_mac_only_one_that_has_it_on_and_the_first_does_not_run_it_back(self):
        self.b.window(self.sid, False); self.rounds()  # B has it off: B cannot be chosen (finding 5)
        self.a.window(self.sid, True); self.rounds()
        with self.b.store.lock: self.b.schedule(self.sid).update(on=False, lastOn=False)  # off on B only (a restored copy, handover_join)
        self.rounds()
        self.assertEqual([c['id'] for c in self.a.view(self.sid)['choices']], [self.a.id])
        with self.assertRaises(ValueError): self.a.phone(self.sid, 'owner', self.b.id)
        self.b.window(self.sid, True); self.rounds()
        self.assertEqual(sorted(c['id'] for c in self.a.view(self.sid)['choices']), sorted([self.a.id, self.b.id]))
        # A falls asleep before 09:00. On B's phone the user sees 離線 and gives it to B; B runs it, and A, waking up, does not.
        self.day(0, self.b, start='08:01', end='08:20'); self.assertEqual(self.b.view(self.sid)['problem'], '負責的 Mac 離線')
        self.assertEqual([c['id'] for c in self.b.view(self.sid)['choices']], [self.b.id])
        self.b.phone(self.sid, 'owner', self.b.id)
        self.day(0, self.b, start='08:21', end='09:05'); self.assertEqual(self.b.runs, [self.sid])
        self.at(9, 6); self.a.tick(); self.a.sync(); self.a.tick(); self.day(0, self.a, self.b, start='09:07', end='09:20')
        self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid]))
        self.assertEqual(self.a.schedule(self.sid)['owner'], self.b.id)
        # Given away on both Macs at once: both end with the same one.
        with self.a.store.lock: self.a.m.handover_owner(self.a.store, self.a.schedule(self.sid), self.a.id, 5)
        with self.b.store.lock: self.b.m.handover_owner(self.b.store, self.b.schedule(self.sid), self.b.id, 5)
        self.rounds(); self.assertEqual(self.a.schedule(self.sid)['owner'], self.b.schedule(self.sid)['owner'])
        self.assertEqual(self.a.schedule(self.sid)['owner'], min(self.a.id, self.b.id))

    def test_a_folder_that_cannot_be_read_or_written_never_stops_the_responsible_mac(self):  # finding 1
        os.chmod(self.folder, 0o500); self.addCleanup(lambda: os.path.isdir(self.folder) and os.chmod(self.folder, 0o700))
        self.a.schedule(self.sid)['content'] = '整理今天的信和行事曆'  # something to write
        self.day(0, self.a); self.assertEqual(self.a.runs, [self.sid])
        self.assertEqual(self.a.store.data['sync']['lastError'], '寫不進同步資料夾。')
        os.chmod(self.folder, 0o700); os.rename(self.folder, str(self.folder) + '-moved')
        self.day(1, self.a); self.assertEqual(self.a.runs, [self.sid, self.sid])
        self.assertEqual(self.a.store.data['sync']['lastError'], '找不到同步資料夾。')
        self.assertEqual(self.b.runs, [])

    def test_a_mac_leaving_hands_its_schedules_over_first_and_runs_only_what_it_kept(self):
        self.b.route('DELETE'); self.day(0, self.a, self.b)  # B, not responsible, stops syncing: only A runs it (finding 2)
        self.assertEqual((self.a.runs, self.b.runs, self.b.schedule(self.sid)['on']), ([self.sid], [], False))
        self.b.route('POST', dict(folder=str(self.folder))); self.b.window(self.sid, True); self.rounds()
        self.assertEqual((self.a.schedule(self.sid)['on'], self.b.schedule(self.sid)['owner']), (True, self.a.id))
        self.a.route('DELETE'); self.rounds(self.b)  # A, responsible, stops syncing: B has it on and gets it (finding 7)
        self.day(1, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], [self.sid]))
        self.assertEqual((self.b.schedule(self.sid)['owner'], self.a.schedule(self.sid)['on']), (self.b.id, False))
        # B leaves with no other Mac that has it on: it keeps running it, and A, back in sync, is told so and cannot take it.
        self.a.route('POST', dict(folder=str(self.folder))); self.rounds()
        self.assertTrue(self.a.schedule(self.sid)['on'])  # back in sync: on again as the others have it
        with self.a.store.lock: self.a.schedule(self.sid).update(on=False, lastOn=False)  # off on A only
        self.rounds(); self.b.route('DELETE'); self.rounds(self.a)
        self.assertEqual(self.a.view(self.sid)['problem'], '負責的 Mac 已停止同步，只在那台執行')
        self.a.window(self.sid, True)
        with self.assertRaises(ValueError): self.a.phone(self.sid, 'owner', self.a.id)
        self.day(2, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], [self.sid, self.sid]))

    def test_a_restored_backup_changes_only_this_mac(self):  # finding 6
        with self.b.store.lock:
            self.b.m.sync_halt(self.b.store)  # backup_restore: syncing stops and every schedule in the copy is off
            self.b.schedule(self.sid).update(on=False)
        self.b.route('POST', dict(folder=str(self.folder))); self.rounds()
        self.assertEqual((self.a.schedule(self.sid)['on'], self.b.schedule(self.sid)['on']), (True, False))
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))
        self.assertEqual(self.a.view(self.sid)['problem'], '')

    def test_a_mac_waking_while_the_folder_still_lacks_a_file_waits_for_it(self):
        self.day(0, self.b, start='08:01', end='08:20'); self.b.phone(self.sid, 'owner', self.b.id); self.b.sync()  # A asleep: given to B
        big = self.folder / ('zook-sync-%s.json' % self.b.id); away = Path(str(big) + '.later'); os.rename(big, away)  # not downloaded yet
        self.day(0, self.a, start='09:00', end='09:10'); self.assertEqual(self.a.runs, [])
        os.rename(away, big); self.day(0, self.a, self.b, start='09:11', end='09:20')
        self.assertEqual((self.a.runs, self.b.runs, self.a.schedule(self.sid)['owner']), ([], [self.sid], self.b.id))
        # A Mac that was here all along does not wait for one: B's file gone a while, B's schedule still runs on time.
        mine = self.folder / ('zook-sync-%s.json' % self.a.id); self.a.sync = lambda: None  # A stops writing; its file is gone
        self.day(1, self.b, start='08:50', end='08:52'); os.rename(mine, Path(str(mine) + '.later')); self.day(1, self.b, start='08:53'); self.assertEqual(self.b.runs, [self.sid, self.sid])

    def test_a_file_cannot_start_a_new_schedule_here_or_hide_a_mac(self):
        item = dict(self.a.m.sync_items(self.a.store)['schedules:' + self.sid], owner=self.b.id, content='別的事')
        with self.b.store.lock:
            self.b.m.handover_put(self.b.store, 'sched2', item, ())
            self.assertFalse(self.b.schedule('sched2')['on'])  # new here, and said to be B's: off until the user turns it on in B's window
            on = item['switch']['on']; item = dict(item, switch=dict(item['switch'], on=dict(on, n=on['n'] + 1)))
            self.b.m.handover_put(self.b.store, 'sched2', item, ()); self.assertFalse(self.b.schedule('sched2')['on'])  # nor on the next round
        (self.folder / ('zook-alive-%s.json' % self.b.id)).write_text(json.dumps(dict(format=1, at=float('nan'), ready=[])), encoding='utf-8')
        self.assertNotIn(self.b.id, self.a.m.handover_read(str(self.folder), self.a.id))

    def test_a_broken_item_is_skipped(self):
        clean = self.a.m.handover_clean
        good = self.a.m.sync_items(self.a.store)['schedules:' + self.sid]
        self.assertEqual(clean(good), good)
        for bad in (dict(good, owner='x'), dict(good, ownerRev=-1), dict(good, switch=dict(paused={'zz': 1}, on=None)), dict(good, time='25:00'),
                    dict(good, switch=dict(paused={}, on=dict(by=self.a.id, n=1, seen={}, extra=1))), dict(good, catchUp='yes')):
            self.assertIsNone(clean(bad))


if __name__ == '__main__':
    unittest.main()
