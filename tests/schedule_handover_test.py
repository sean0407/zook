# -*- coding: utf-8 -*-
"""#414: a Bot schedule travels with 多台 Mac 同步. One Mac is responsible for it; when that Mac has been silent too long the next Mac
that is here runs it, and the first Mac, back again, does not run the same time a second time. Pauses travel, turning on never does.
Each Mac is its own copy of the backend (its own module), and the two share one temporary folder, as two Macs share iCloud Drive."""
import datetime, importlib.util, os, shutil, sys, tempfile, unittest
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

    def turn_on_at_b(self):
        with self.b.store.lock: self.b.schedule(self.sid)['on'] = True  # the user, in B's window
        self.rounds()

    def test_turning_on_travels_only_from_a_window_and_off_wins_a_tie(self):
        item = self.b.schedule(self.sid)
        self.assertEqual((item['content'], item['owner'], item['on']), ('整理今天的信', self.a.id, True))  # made on in A's window: on at B too; A is responsible
        # Paused from A's phone: paused at B. The phone cannot turn it on again, and a Bot's tool turning it on stays on A.
        with self.a.store.lock: self.a.m.mobile_schedule_action(self.a.store, self.sid, 'pause')
        self.rounds(); self.assertFalse(self.b.schedule(self.sid)['on'])
        with self.assertRaises(ValueError):
            with self.a.store.lock: self.a.m.mobile_schedule_action(self.a.store, self.sid, 'resume')
        self.assertFalse(any(self.a.m.device_may(method, path) for method, path in (('PATCH', '/api/schedules/' + self.sid), ('POST', '/api/schedules'))))
        with self.a.store.lock: self.a.m.schedule_fields(self.a.store, dict(on=True), self.a.schedule(self.sid))  # as zook_update_schedule does
        self.rounds(); self.assertTrue(self.a.schedule(self.sid)['on']); self.assertFalse(self.b.schedule(self.sid)['on'])
        # Turned on in A's window: on at B too.
        window = lambda mac, on: mac.m.handover_window_switch(mac.schedule(self.sid), mac.schedule(self.sid).update(on=on) or not on)  # a switch in the window
        with self.a.store.lock: window(self.a, True)
        self.rounds(); self.assertTrue(self.b.schedule(self.sid)['on'])
        # The same moment: on in A's window, paused from B's phone. Off wins, on both.
        stamp = lambda minutes: (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=minutes)).isoformat()
        same = stamp(1)
        for mac in (self.a, self.b): mac.m.NOW = lambda: same
        with self.a.store.lock: window(self.a, False)
        self.rounds()
        with self.a.store.lock: window(self.a, True)
        with self.b.store.lock: window(self.b, True); self.b.m.mobile_schedule_action(self.b.store, self.sid, 'pause')
        self.rounds(); self.assertEqual((self.a.schedule(self.sid)['on'], self.b.schedule(self.sid)['on']), (False, False))
        # Later, on again in A's window: the newer one wins.
        later = stamp(2)
        for mac in (self.a, self.b): mac.m.NOW = lambda: later
        with self.a.store.lock: window(self.a, True)
        self.rounds(); self.assertEqual((self.a.schedule(self.sid)['on'], self.b.schedule(self.sid)['on']), (True, True))

    def test_b_takes_over_while_a_is_away_and_a_does_not_run_it_again(self):
        self.turn_on_at_b()
        # Day 1: both here. Only A runs it.
        self.minutes(0, '08:58', '09:00', self.a, self.b); self.a.tick(); self.b.tick()
        self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))
        # A closes its lid at 09:30 and stays away. On day 2 B opens at 08:45.
        self.minutes(0, '09:29', '09:30', self.a, self.b)
        self.minutes(1, '08:45', '08:59', self.b); self.b.tick()
        self.minutes(1, '09:00', '09:00', self.b); self.b.tick(); self.b.tick()
        self.assertEqual(self.b.runs, [self.sid])  # A silent for more than 10 minutes: B runs it, once
        # 09:20 A opens its lid. Its first look comes before it reads the folder: it waits. Then it sees B ran it.
        self.at(9, 20, 1); self.a.tick(); self.assertEqual(self.a.runs, [self.sid])
        self.a.sync(); self.a.tick(); self.minutes(1, '09:21', '09:25', self.a, self.b); self.a.tick()
        self.assertEqual((self.a.runs, self.b.runs), ([self.sid], [self.sid]))
        # Day 3: A is back and responsible again; B does not run it.
        self.minutes(2, '08:58', '09:00', self.a, self.b); self.b.tick(); self.a.tick()
        self.assertEqual((self.a.runs, self.b.runs), ([self.sid, self.sid], [self.sid]))

    def test_a_back_before_the_folder_catches_up_waits_instead_of_running_twice(self):
        self.turn_on_at_b()
        self.minutes(0, '09:29', '09:29', self.a, self.b); self.at(9, 30, 0); self.a.sync()
        alive = self.folder / ('zook-alive-%s.json' % self.b.id)
        old = alive.read_bytes()  # what A will still see when it wakes: the very file it last read, iCloud has not brought B's newer ones yet
        self.b.sync()
        self.minutes(1, '08:45', '08:59', self.b)
        self.minutes(1, '09:00', '09:00', self.b); self.b.tick(); self.assertEqual(self.b.runs, [self.sid])
        new = alive.read_bytes(); alive.write_bytes(old)
        self.minutes(1, '09:20', '09:24', self.a); self.a.tick()
        self.assertEqual(self.a.runs, [])  # B might have run it: A waits until B has seen it back
        alive.write_bytes(new); self.b.sync(); self.a.sync(); self.a.tick()
        self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid]))

    def test_a_back_when_b_is_gone_too_runs_it_late_but_runs_it(self):
        self.turn_on_at_b()
        self.minutes(0, '08:49', '08:50', self.a, self.b)
        # Both away over 09:00. A comes back at 09:30; B never does.
        for minute in range(30, 40):
            self.minutes(0, '09:%02d' % minute, '09:%02d' % minute, self.a); self.a.tick()
        self.assertEqual(self.a.runs, [])  # B could have run it and its file still be on its way
        self.minutes(0, '09:40', '09:41', self.a); self.a.tick(); self.a.tick()
        self.assertEqual(self.a.runs, [self.sid])  # 10 minutes later at most, and once

    def test_a_bots_schedule_is_off_elsewhere_and_with_a_here_b_never_takes_over(self):
        # A Bot made a second one on A (on A only, until a window turns it on): with A away, B does not run it.
        with self.a.store.lock: self.a.store.data['schedules'].append(dict(self.a.schedule(self.sid), id='sched2', createdBy='bot', switch=None))
        self.minutes(0, '09:29', '09:30', self.a, self.b); self.assertFalse(self.b.schedule('sched2')['on'])
        self.minutes(1, '08:45', '09:00', self.b); self.b.tick(); self.assertEqual(self.b.runs, [self.sid])
        # A comes back; with A here, B waits and A runs it.
        self.minutes(1, '09:05', '09:20', self.a, self.b); self.a.tick()
        self.minutes(2, '08:45', '09:00', self.a, self.b); self.b.tick(); self.a.tick()
        self.assertEqual((self.a.runs.count(self.sid), self.b.runs), (1, [self.sid]))

    def test_the_responsible_mac_can_be_chosen_and_a_stopped_mac_is_not_taken_over(self):
        self.turn_on_at_b()
        with self.a.store.lock: self.a.m.schedule_fields(self.a.store, dict(owner=self.b.id), self.a.schedule(self.sid))
        with self.assertRaises(ValueError):
            with self.a.store.lock: self.a.m.schedule_fields(self.a.store, dict(owner='../x'), self.a.schedule(self.sid))
        self.minutes(0, '08:58', '09:00', self.a, self.b); self.assertEqual(self.b.schedule(self.sid)['owner'], self.b.id)
        self.a.tick(); self.b.tick()
        self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid]))
        # B stops syncing: its files leave the folder. B goes on running it by itself, so A never runs it beside B.
        with self.b.store.lock: self.b.m.sync_state(self.b.store)['folder'] = ''
        for name in os.listdir(self.folder):
            if self.b.id in name: os.unlink(self.folder / name)
        self.minutes(1, '08:40', '09:00', self.a); self.a.tick(); self.assertEqual(self.a.runs, [])
        with self.a.store.lock: self.a.m.schedule_fields(self.a.store, dict(owner=self.b.id, name='改名'), self.a.schedule(self.sid))  # still B's: kept, not refused
    def test_a_broken_item_is_skipped_and_a_taken_time_is_kept_when_the_bot_was_busy(self):
        clean = lambda **k: self.b.m.sync_clean('schedules:s1', dict(dict(botId='x', content='y', time='09:00', repeat='daily', owner=self.b.id, catchUp=True, quiet=False, switch=dict(on=True, at='2026-01-01T00:00:00+00:00')), **k))
        self.assertIsNotNone(clean())
        for broken in (dict(repeat=['daily']), dict(repeat={'a': 1}), dict(repeat='once', date='2026-99-99'), dict(time=9), dict(owner='../a'), dict(botId=7), dict(repeat='once'), dict(catchUp='no'), dict(switch=dict(on=True, at='2999-01-01T00:00:00+00:00')), dict(switch=dict(on='yes', at='2026-01-01T00:00:00+00:00')), dict(switch=dict(on=True, at='2026-01-01T08:00:00+08:00')), dict(content='\ud800'), dict(quiet=None)):
            self.assertIsNone(clean(**broken))
        self.turn_on_at_b()
        self.minutes(0, '09:29', '09:30', self.a, self.b); self.minutes(1, '08:45', '09:00', self.b)
        busy = [True]
        def run(item, inventory, extra=''):
            if busy.pop() if busy else False: raise self.b.m.Busy('busy')
            self.b.runs.append(item['id'])
        self.b.app.run_schedule = run
        self.b.tick(); self.assertEqual(self.b.runs, [])  # taken, but the Bot is busy
        self.minutes(1, '09:01', '09:03', self.a, self.b); self.a.tick(); self.b.tick()  # A is back meanwhile: B still runs the time it took
        self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid]))

    def test_a_waking_with_no_other_mac_known_looks_at_the_folder_first(self):
        with self.a.store.lock: self.a.m.sync_state(self.a.store)['others'] = []  # B joined while A slept
        self.at(9, 5, 0); self.a.tick(); self.assertEqual(self.a.runs, [])
        self.a.sync(); self.a.tick(); self.assertEqual(self.a.runs, [])  # B is there now: A waits for B to see it back
        self.b.sync(); self.a.sync(); self.a.tick(); self.assertEqual(self.a.runs, [self.sid])

    def test_turned_on_again_elsewhere_runs_no_time_missed_while_off(self):
        self.minutes(0, '08:58', '09:00', self.a, self.b); self.a.tick(); self.assertEqual(self.a.runs, [self.sid])
        with self.a.store.lock: self.a.m.mobile_schedule_action(self.a.store, self.sid, 'pause')
        self.minutes(0, '09:01', '09:02', self.a, self.b)
        self.minutes(1, '08:58', '10:00', self.a, self.b); self.a.tick()  # paused over day 2's 09:00
        with self.b.store.lock: self.b.m.handover_window_switch(self.b.schedule(self.sid), self.b.schedule(self.sid).update(on=True) or False)  # on in B's window at 10:00
        self.minutes(1, '10:01', '10:03', self.a, self.b); self.a.tick(); self.b.tick()
        self.assertTrue(self.a.schedule(self.sid)['on']); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))  # 09:00 is not made up


if __name__ == '__main__':
    unittest.main()
