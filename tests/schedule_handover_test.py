# -*- coding: utf-8 -*-
"""#414 (改手動接手): a Bot schedule travels with 多台 Mac 同步 and runs only on the Mac responsible for it; no other Mac ever runs it by
itself. A Mac silent for 15 minutes is shown as 離線 and the user gives the schedule to another Mac. 啟用 is 「暫停優先」, with no clock,
and a schedule from another Mac runs on a Mac only once turned on in that Mac's window. Stopping sync hands nothing over.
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
    def window(self, sid, on, **body):  # saved in this Mac's window (handler.py PATCH)
        with self.store.lock:
            item = self.schedule(sid); was = item.get('on', True) is not False
            with mock.patch.object(self.m.datetime, 'datetime', type('D', (datetime.datetime,), dict(now=classmethod(lambda c: datetime.datetime.fromtimestamp(self.clock[0]))))):
                self.m.schedule_fields(self.store, dict(body, on=on), item)
            self.m.handover_window_switch(self.store, item, was)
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
        self.assertEqual((self.b.schedule(self.sid)['on'], self.b.schedule(self.sid).get('armed')), (True, None))  # on everywhere; it runs at B only once turned on there
        self.b.window(self.sid, True); self.rounds()

    def hide(self, mac):  # iCloud has not brought this Mac's newest files yet
        for kind in ('sync', 'alive'): os.rename(self.folder / ('zook-%s-%s.json' % (kind, mac.id)), self.folder / ('later-%s-%s' % (kind, mac.id)))

    def show(self, mac):
        for kind in ('sync', 'alive'): os.rename(self.folder / ('later-%s-%s' % (kind, mac.id)), self.folder / ('zook-%s-%s.json' % (kind, mac.id)))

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
            self.clock[0] += 1  # each round writes a new small file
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
        # Turned on other than in a window (a script): turned back off, on every Mac.
        with self.a.store.lock: self.a.m.schedule_fields(self.a.store, dict(on=True), self.a.schedule(self.sid))
        self.rounds(); self.assertEqual((self.a.schedule(self.sid)['on'], self.b.schedule(self.sid)['on']), (False, False))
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
        self.day(0, self.a, end='09:15'); self.assertEqual(self.a.runs, [self.sid])  # just back: up to 15 minutes for B's news first
        self.assertEqual(self.a.store.data['sync']['lastError'], '寫不進同步資料夾。')
        os.chmod(self.folder, 0o700); os.rename(self.folder, str(self.folder) + '-moved')
        self.day(1, self.a, end='09:05'); self.assertEqual(self.a.runs, [self.sid])  # just back and cannot read: 15 minutes first (Codex v4, 1)
        self.day(1, self.a, start='09:06', end='09:15'); self.assertEqual(self.a.runs, [self.sid, self.sid])
        self.assertEqual(self.a.store.data['sync']['lastError'], '找不到同步資料夾。')
        self.assertEqual(self.b.runs, [])

    def test_a_mac_that_stops_syncing_hands_nothing_over(self):
        self.b.route('DELETE'); self.rounds(self.a); self.day(0, self.a, self.b)  # B, not responsible, stops syncing: only A runs it (finding 2)
        self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))
        self.assertEqual(self.b.view(self.sid)['problem'], '這台已停止同步，由另一台 Mac 執行')
        self.b.route('POST', dict(folder=str(self.folder))); self.rounds()
        self.assertEqual((self.b.schedule(self.sid)['owner'], self.b.schedule(self.sid)['on']), (self.a.id, True))
        # A, responsible, stops syncing: it goes on running it alone; B says A is 離線 and runs nothing until the user chooses (finding 7).
        self.a.route('DELETE'); self.rounds(self.b); self.day(1, self.a, self.b)
        self.assertEqual((self.a.runs, self.b.runs, self.b.view(self.sid)['problem']), ([self.sid] * 2, [], '負責的 Mac 離線'))
        self.assertEqual([c['id'] for c in self.b.view(self.sid)['choices']], [self.b.id])

    def test_a_schedule_from_another_mac_runs_only_once_turned_on_in_this_window(self):
        with self.b.store.lock: self.b.schedule(self.sid).pop('armed')  # as if B had never turned it on
        self.rounds(); self.assertEqual([c['id'] for c in self.a.view(self.sid)['choices']], [self.a.id])
        with self.assertRaises(ValueError): self.a.phone(self.sid, 'owner', self.b.id)
        with self.b.store.lock: self.b.m.handover_owner(self.b.store, self.b.schedule(self.sid), self.b.id, 7)  # ...and a file saying so runs nothing
        self.day(0, self.a, self.b); self.assertEqual(self.b.runs, [])
        self.assertEqual(self.b.view(self.sid)['problem'], '負責的 Mac 還沒開啟這個排程')
        with self.assertRaises(ValueError): self.b.phone(self.sid, 'resume')  # the phone cannot turn it on
        with self.b.store.lock: self.assertTrue(self.b.m.mobile_schedules(self.b.store)['schedules'][0]['on'])  # on at A: B's phone shows it so
        with self.b.store.lock: self.b.m.schedule_fields(self.b.store, dict(on=True), self.b.schedule(self.sid))  # nor a Bot's tool
        self.day(1, self.b); self.assertEqual(self.b.runs, [])
        self.b.window(self.sid, True); self.day(2, self.b); self.assertEqual(self.b.runs, [self.sid])
    def test_a_mac_that_never_turned_it_on_shows_who_runs_it_and_can_pause_it(self):  # release review c63d0b2, 1
        with self.a.store.lock: self.a.m.handover_owner(self.a.store, self.a.schedule(self.sid), self.a.id, 3)
        with self.b.store.lock: self.b.schedule(self.sid).pop('armed')
        self.rounds(); view = self.b.view(self.sid)
        self.assertEqual((self.b.schedule(self.sid)['on'], view['here'], view['ownerName'], view['problem']), (True, False, self.a.store.data['sync']['deviceName'], ''))  # 由「A」執行
        with self.b.store.lock: self.assertTrue(self.b.m.mobile_schedules(self.b.store)['schedules'][0]['on'])
        self.b.window(self.sid, False); self.rounds(); self.assertFalse(self.a.schedule(self.sid)['on'])  # saved off in B's window
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([], []))
        self.a.window(self.sid, True); self.rounds(); self.assertTrue(self.b.schedule(self.sid)['on'])
        self.b.phone(self.sid, 'pause'); self.rounds(); self.assertFalse(self.a.schedule(self.sid)['on'])  # B's phone
        self.a.window(self.sid, True); self.rounds()
        bot = self.b.store.find('bots', self.b.schedule(self.sid)['botId'])
        runtime = type('R', (), dict(_schema=staticmethod(lambda name, *a: name)))()
        change = next(t[1] for t in self.b.app.schedule_tools(bot, runtime, '') if t[0] == 'zook_update_schedule')
        change(dict(schedule_id=self.sid, enabled='off')); self.rounds(); self.assertFalse(self.a.schedule(self.sid)['on'])  # a Bot on B
        with self.assertRaises(RuntimeError): change(dict(schedule_id=self.sid, enabled='on'))  # only a window turns it on
        with self.b.store.lock: self.b.store.data['schedules'].append(dict(id='sched5', botId=bot['id'], content='x', time='07:00', repeat='daily', on=False))
        with self.assertRaises(RuntimeError): change(dict(schedule_id='sched5', enabled='on'))  # not shared yet, while syncing (Codex v4, 2)
        # A Bot's schedule made on A: on at B too, and pausable there.
        change_a = next(t[1] for t in self.a.app.schedule_tools(self.a.store.find('bots', bot['id']), runtime, '') if t[0] == 'zook_create_schedule')
        made = change_a(dict(content='看新聞', time='10:00', repeat='daily'))['id']; self.rounds()
        self.assertEqual((self.a.schedule(made)['on'], self.b.schedule(made)['on']), (True, True))
        self.b.phone(made, 'pause'); self.rounds(); self.assertFalse(self.a.schedule(made)['on'])

    def test_a_schedule_made_a_group_one_and_back_runs_on_one_mac(self):  # release review d3e3557, 6
        with self.b.store.lock:
            self.b.schedule(self.sid).update(trigger='folder')  # in B's form: another trigger
        self.rounds(); self.assertIsNone(self.a.schedule(self.sid))
        with self.b.store.lock: self.b.schedule(self.sid).update(trigger='time')
        self.b.window(self.sid, True); self.rounds()
        self.assertEqual((self.a.schedule(self.sid)['owner'], self.b.schedule(self.sid)['owner']), (self.b.id, self.b.id))
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid]))

    def test_a_restored_backup_changes_only_this_mac(self):  # finding 6
        with self.b.store.lock:
            self.b.m.sync_halt(self.b.store)  # backup_restore: syncing stops and every schedule in the copy is off
            self.b.schedule(self.sid).update(on=False); self.b.m.handover_rewind(self.b.store.data['schedules'])
        self.b.route('POST', dict(folder=str(self.folder))); self.rounds()
        self.assertEqual((self.a.schedule(self.sid)['on'], self.b.schedule(self.sid)['on']), (True, False))
        self.day(0, self.a, self.b); self.assertEqual((self.a.runs, self.b.runs), ([self.sid], []))
        self.assertEqual(self.a.view(self.sid)['problem'], '')
        # Paused and turned on again at A: on at B too, but B's restored copy runs nothing until turned on there (c63d0b2, 7).
        self.a.window(self.sid, False); self.rounds(); self.a.window(self.sid, True); self.rounds()
        self.assertEqual((self.b.schedule(self.sid)['on'], self.b.m.handover_ready(self.b.schedule(self.sid))), (True, False))

    def test_given_away_the_new_mac_goes_on_from_the_last_run(self):  # release review c63d0b2, 2
        self.day(0, self.a, self.b)  # A runs 09:00
        self.minutes(1, '08:50', '08:58', self.a, self.b)
        self.at(8, 59, 1); self.a.phone(self.sid, 'owner', self.b.id); self.a.sync()  # given at 08:59; B hears at 09:01
        self.at(9, 0, 1); self.a.tick(); self.b.tick(); self.day(1, self.a, self.b, start='09:01', end='09:05')
        self.assertEqual((self.a.runs, self.b.runs), ([self.sid], [self.sid]))
        # Given to B while B has just fallen asleep; B wakes at 11:00: made up (錯過時補跑), or marked 錯過 with it off.
        for catch, runs in ((True, 1), (False, 0)):
            with self.subTest(catch=catch):
                day = 2 if catch else 3
                self.a.window(self.sid, True, catchUp=catch); self.minutes(day - 1, '20:00', '20:01', self.a, self.b)
                self.b.phone(self.sid, 'owner', self.a.id); self.minutes(day - 1, '20:02', '20:04', self.a, self.b)
                self.minutes(day, '08:20', '08:25', self.a, self.b); self.at(8, 30, day); self.a.phone(self.sid, 'owner', self.b.id); self.a.sync()
                before = list(self.b.runs); self.day(day, self.a, start='08:31', end='10:59'); self.day(day, self.a, self.b, start='11:00', end='11:20')
                self.assertEqual((len(self.b.runs) - len(before), self.a.runs.count(self.sid)), (runs, 1))
                self.assertEqual(self.b.schedule(self.sid)['lastStatus'], 'sent' if catch else 'missed')

    def test_given_in_a_window_or_edited_elsewhere_nothing_is_skipped(self):  # Sonnet v4, 1 and 2
        self.day(0, self.a, self.b); self.minutes(1, '08:00', '08:10', self.a, self.b)  # A runs day 0, then sleeps
        with self.b.store.lock: self.b.m.handover_clock = lambda: self.clock[0] + 1800  # B's clock 30 minutes ahead
        self.at(8, 50, 1); self.b.window(self.sid, True, name='早上整理信')  # edited on B: A's 09:00 is still A's
        self.at(8, 51, 1); self.b.sync(); self.day(1, self.a, start='08:52', end='09:10')
        self.assertEqual(self.a.runs, [self.sid] * 2)
        with self.b.store.lock: self.b.m.handover_clock = lambda: self.clock[0]
        self.day(2, self.a, self.b, start='08:00', end='08:10'); self.at(9, 30, 2); self.b.window(self.sid, True, owner=self.b.id)  # A asleep at 09:00
        self.day(2, self.b, start='09:31', end='09:50'); self.assertEqual((self.b.runs, self.b.schedule(self.sid)['lastStatus']), ([self.sid], 'sent'))
        # New times saved on B: A, given it back, counts only the new times from then on.
        self.at(12, 0, 2); self.b.window(self.sid, True, time='11:00'); self.rounds(); self.at(12, 5, 2); self.b.window(self.sid, True, owner=self.a.id); self.rounds()
        self.day(2, self.a, start='12:10', end='12:30'); self.assertEqual(self.a.runs.count(self.sid), 2)

    def test_a_file_cannot_use_up_the_numbers(self):  # Sonnet v4, 3
        with self.a.store.lock: self.a.m.handover_seen(self.a.store, {self.b.id: dict(at=1.0, ready=set(), owners={self.sid: [self.b.id, 10 ** 9 - 1]}, ran={})})
        self.assertEqual(self.a.schedule(self.sid)['owner'], self.a.id)

    def test_paused_or_turned_on_while_not_syncing_is_sent_when_back(self):  # Sonnet v4, 4
        self.a.route('DELETE'); self.a.window(self.sid, False)
        self.a.route('POST', dict(folder=str(self.folder))); self.rounds(); self.assertFalse(self.b.schedule(self.sid)['on'])
        self.a.route('DELETE'); self.a.window(self.sid, True)
        self.a.route('POST', dict(folder=str(self.folder))); self.rounds(); self.assertTrue(self.b.schedule(self.sid)['on'])

    # Release review 12d7706: each case as reproduced there.
    def test_turned_on_again_at_another_mac_makes_nothing_up(self):  # 1
        self.minutes(0, '08:00', '08:05', self.a, self.b); self.at(8, 6); self.b.window(self.sid, False); self.rounds(); self.assertFalse(self.a.schedule(self.sid)['on'])
        for catch in (True, False):
            self.at(12, 0); self.b.window(self.sid, True, catchUp=catch); self.rounds()
            self.day(0, self.a, self.b, start='12:01', end='12:05'); self.assertEqual(self.a.runs, [])
            self.assertNotEqual(self.a.schedule(self.sid).get('lastStatus'), 'missed')
            self.b.window(self.sid, False); self.rounds()

    def test_with_its_mac_offline_this_window_can_take_it(self):  # 2
        with self.b.store.lock: self.b.schedule(self.sid).pop('armed')  # synced here, never saved here
        self.day(0, self.b, start='08:30', end='08:50')  # A silent
        self.assertEqual((self.b.view(self.sid)['problem'], [c['id'] for c in self.b.view(self.sid)['choices']]), ('負責的 Mac 離線', [self.b.id]))
        with self.b.store.lock: self.assertEqual(self.b.m.mobile_schedules(self.b.store)['schedules'][0]['choices'], [])  # the phone cannot turn it on here
        self.b.window(self.sid, True, owner=self.b.id); self.day(0, self.b, start='08:51', end='09:05'); self.assertEqual(self.b.runs, [self.sid])

    def test_a_run_never_brings_back_a_deleted_or_changed_schedule(self):  # 3
        self.minutes(0, '08:40', '08:58', self.a, self.b)
        self.at(8, 59); self.b.window(self.sid, True, content='改過的內容'); self.b.sync()
        self.at(9, 0); self.a.tick(); self.assertEqual(self.a.runs, [self.sid]); self.rounds()
        self.assertEqual((self.a.schedule(self.sid)['content'], self.b.schedule(self.sid)['content']), ('改過的內容', '改過的內容'))
        self.at(8, 59, 1); self.b.phone(self.sid, 'delete'); self.b.sync()
        self.at(9, 0, 1); self.a.tick(); self.rounds()
        self.assertEqual((self.a.schedule(self.sid), self.b.schedule(self.sid)), (None, None))

    def test_new_times_from_another_mac_run_when_heard_late(self):  # 4
        self.day(0, self.a, self.b); self.at(20, 0); self.b.window(self.sid, True, time='10:00'); self.b.sync()  # A asleep
        self.day(1, self.a, self.b, start='10:30', end='10:50'); self.assertEqual(self.a.runs, [self.sid] * 2)  # made up (錯過時補跑)

    def test_asleep_again_while_waiting_waits_again(self):  # 5
        self.minutes(1, '08:20', '08:29', self.a, self.b)
        self.at(8, 30, 1); self.b.phone(self.sid, 'pause'); self.b.sync(); self.hide(self.b)  # A has not got it yet
        self.day(1, self.a, start='09:00', end='09:05'); self.day(1, self.a, start='09:30', end='09:40'); self.assertEqual(self.a.runs, [])
        self.show(self.b); self.day(1, self.a, self.b, start='09:41', end='10:00'); self.assertEqual(self.a.runs, [])

    def test_due_while_waiting_runs_after_even_with_catch_up_off(self):  # 6
        self.a.window(self.sid, True, catchUp=False); self.rounds()
        self.day(1, self.a, start='08:58', end='09:20'); self.assertEqual((self.a.runs, self.a.schedule(self.sid)['lastStatus']), ([self.sid], 'sent'))
        self.day(3, self.a, start='08:59', end='09:01'); self.assertEqual(self.a.runs, [self.sid] * 2)  # B silent for days: not waited for

    def test_restored_while_not_syncing_pauses_nothing_elsewhere(self):  # 7
        self.b.route('DELETE')
        with self.b.store.lock: self.b.m.sync_halt(self.b.store); self.b.schedule(self.sid).update(on=False); self.b.m.handover_rewind(self.b.store.data['schedules'])  # backup_restore
        self.b.route('POST', dict(folder=str(self.folder))); self.rounds(); self.assertTrue(self.a.schedule(self.sid)['on'])

    def test_given_away_just_after_a_run_the_small_file_is_enough(self):  # 9
        self.day(0, self.a, self.b, start='08:50', end='09:00'); self.assertEqual(self.a.runs, [self.sid])
        self.at(9, 1); self.a.phone(self.sid, 'owner', self.b.id); self.a.sync()
        os.rename(self.folder / ('zook-sync-%s.json' % self.a.id), self.folder / 'later')  # the big file comes later
        self.day(0, self.b, start='09:02', end='09:10'); self.assertEqual((self.b.schedule(self.sid)['owner'], self.b.runs), (self.b.id, []))

    # Sonnet v5.
    def test_a_clock_ahead_elsewhere_never_skips_a_run_here(self):  # 1
        with self.b.store.lock: self.b.m.handover_clock = lambda: self.clock[0] + 1800
        self.minutes(0, '08:30', '08:39', self.a, self.b)
        self.at(8, 40); self.b.window(self.sid, True, time='09:05'); self.b.sync()
        self.day(0, self.a, self.b, start='08:41', end='09:10'); self.assertEqual(self.a.runs, [self.sid])

    def test_restored_then_paused_before_joining_is_a_pause(self):  # 2
        self.b.route('DELETE')
        with self.b.store.lock: self.b.m.sync_halt(self.b.store); self.b.m.handover_rewind(self.b.store.data['schedules'])  # on in the copy
        self.b.window(self.sid, False); self.b.route('POST', dict(folder=str(self.folder))); self.rounds()
        self.assertFalse(self.a.schedule(self.sid)['on'])

    def test_a_mac_gone_before_small_files_is_not_waited_for(self):  # 3
        old = json.loads((self.folder / ('zook-sync-%s.json' % self.b.id)).read_text(encoding='utf-8'))
        old.update(device=dict(id='0123456789abcdef', name='舊 Mac'), at='2029-12-01T00:00:00+00:00')
        (self.folder / 'zook-sync-0123456789abcdef.json').write_text(json.dumps(old), encoding='utf-8')
        self.rounds(); self.day(1, self.a, self.b, start='08:58', end='09:01'); self.assertEqual(self.a.runs, [self.sid] * 2)  # day 0 made up, day 1 on time

    def test_a_restored_copy_never_runs_what_it_was_responsible_for(self):  # 4
        self.b.route('DELETE')
        with self.b.store.lock: self.b.m.handover_owner(self.b.store, self.b.schedule(self.sid), self.b.id, 5); self.b.m.handover_rewind(self.b.store.data['schedules'])
        self.day(0, self.b); self.assertEqual(self.b.runs, [])
        self.assertEqual(self.b.view(self.sid)['problem'], '在這台開啟後才會執行')
        self.b.window(self.sid, True); self.day(1, self.b); self.assertEqual(self.b.runs, [self.sid])

    def test_given_away_while_waiting_leaves_nothing_held(self):  # 6
        with self.a.store.lock:
            item = self.a.schedule(self.sid); item['held'] = True; self.a.m.handover_owner(self.a.store, item, self.b.id, 9)
            self.assertNotIn('held', item)

    def test_a_mac_not_syncing_can_take_a_schedule(self):  # release review c63d0b2, 3
        self.b.route('DELETE'); self.assertEqual([c['id'] for c in self.b.view(self.sid)['choices']], [self.b.id])
        with self.b.store.lock: self.assertEqual(self.b.m.mobile_schedules(self.b.store)['schedules'][0]['choices'], [])  # 12d7706, 10: not the phone
        self.b.window(self.sid, True, owner=self.b.id); self.day(0, self.b); self.assertEqual(self.b.runs, [self.sid])
        self.b.route('POST', dict(folder=str(self.folder))); self.rounds()  # back: B's choice is the later one
        self.assertEqual(self.a.schedule(self.sid)['owner'], self.b.id)
        self.day(1, self.a, self.b, start='08:40'); self.assertEqual((self.a.runs, self.b.runs), ([], [self.sid] * 2))

    def test_upgrading_turns_nothing_on(self):  # release review c63d0b2, 5
        with self.a.store.lock:
            bot = self.a.schedule(self.sid)['botId']
            for sid, on in (('sched3', False), ('sched4', False)):
                self.a.store.data['schedules'].append(dict(id=sid, botId=bot, content='週報', time='09:30', repeat='daily', on=on, catchUp=True, since=datetime.datetime.fromtimestamp(START).isoformat()))
        with self.b.store.lock:
            self.b.store.data['schedules'].append(dict(id='sched4', botId=bot, content='週報', time='09:30', repeat='daily', on=True, catchUp=True, since=datetime.datetime.fromtimestamp(START).isoformat()))
        self.rounds(); self.day(0, self.a, self.b, start='09:25', end='09:35')
        self.assertEqual((self.a.schedule('sched3')['on'], self.b.schedule('sched3')['on']), (False, False))
        self.assertEqual((self.a.schedule('sched4')['owner'], 'sched4' in self.a.runs, self.b.runs), (self.b.id, False, ['sched4']))  # on at B: B's
        self.assertFalse(self.a.m.handover_ready(self.a.schedule('sched4')))

    def test_the_form_shows_the_mac_it_is_given_to(self):  # release review c63d0b2, 6
        forms = (ROOT / 'frontend/js/50-forms.js').read_text(encoding='utf-8')
        self.assertIn("await refresh(); loadUpkeep('schedules');", forms)

    def test_a_mac_waking_with_old_files_waits_for_new_ones(self):  # release review c63d0b2, 4
        self.day(0, self.b, start='08:01', end='08:20'); self.b.phone(self.sid, 'owner', self.b.id); self.b.sync()  # A asleep: given to B
        self.hide(self.b)  # A sees B's old files when it wakes
        with self.a.store.lock: self.a.m.handover_owner(self.a.store, self.a.schedule(self.sid), self.a.id, 0)
        self.day(0, self.a, start='09:00', end='09:10'); self.assertEqual(self.a.runs, [])
        self.assertEqual(self.a.view(self.sid)['problem'], '等同步資料夾更新後執行（最多 15 分鐘）')
        self.show(self.b); self.day(0, self.a, self.b, start='09:11', end='09:20')
        self.assertEqual((self.a.runs, self.b.runs, self.a.schedule(self.sid)['owner']), ([], [self.sid], self.b.id))
        # B's old files there all along (B wrote at 08:20, then 10:59 not yet brought): A, back at 11:00, waits until B's file changes.
        self.day(1, self.b, start='08:01', end='08:20'); self.hide(self.b); stale = self.folder / ('later-alive-%s' % self.b.id)
        with self.a.store.lock: self.a.m.handover_owner(self.a.store, self.a.schedule(self.sid), self.a.id, 99)  # as it was: A's
        with self.b.store.lock: self.b.m.handover_owner(self.b.store, self.b.schedule(self.sid), self.b.id, 100)
        (self.folder / ('zook-alive-%s.json' % self.b.id)).write_text(json.dumps(dict(format=1, at=self.clock[0], ready=[self.sid], owners={self.sid: [self.a.id, 99]}, ran={})), encoding='utf-8')
        self.day(1, self.a, start='11:00', end='11:05'); self.assertEqual(self.a.runs, [])
        stale.unlink(); os.rename(self.folder / ('later-sync-%s' % self.b.id), self.folder / ('zook-sync-%s.json' % self.b.id))
        self.minutes(1, '11:06', '11:08', self.b); self.day(1, self.a, self.b, start='11:09', end='11:20')
        self.assertEqual((self.a.runs, self.b.runs, self.a.schedule(self.sid)['owner']), ([], [self.sid, self.sid], self.b.id))
        # Zook started again on A: A waits all the same.
        with self.a.store.lock: self.a.m.handover_memory(self.a.store, reset=True)
        self.at(9, 0, 2); self.a.sync(); self.assertTrue(self.a.m.handover_away(self.a.store))
        # A gone: B, back at 08:30, waits 15 minutes for A's news, then runs its schedule on time.
        self.day(2, self.b, start='08:30', end='09:10'); self.assertEqual(self.b.runs, [self.sid] * 3)

    def test_a_file_cannot_start_a_new_schedule_here_or_hide_a_mac(self):  # release review d3e3557, 4
        item = dict(self.a.m.sync_items(self.a.store)['schedules:' + self.sid], owner='0123456789abcdef', content='別的事')
        with self.b.store.lock:
            self.b.m.handover_put(self.b.store, 'sched2', item, ()); self.assertFalse(self.b.m.handover_ready(self.b.schedule('sched2')))
            on = item['switch']['on']; item = dict(item, owner=self.b.id, ownerRev=1, switch=dict(item['switch'], on=dict(on, n=on['n'] + 1)))
            self.b.m.handover_put(self.b.store, 'sched2', item, ()); self.assertFalse(self.b.m.handover_ready(self.b.schedule('sched2')))  # given to B by the file: not run here
            for since in ('2030-01-07T08:00:00+08:00', 'x', 5): self.assertEqual(self.b.m.handover_clean(dict(item, timed=since))['timed'], '')  # never a reason to skip it
        (self.folder / ('zook-alive-%s.json' % self.b.id)).write_text(json.dumps(dict(format=1, at=float('nan'), ready=[])), encoding='utf-8')
        self.assertNotIn(self.b.id, self.a.m.handover_read(str(self.folder), self.a.id))
        (self.folder / ('zook-alive-%s.json' % self.b.id)).write_text(json.dumps(dict(format=1, at=5.0, ready=[], owners='x', ran={})), encoding='utf-8')
        self.assertNotIn(self.b.id, self.a.m.handover_read(str(self.folder), self.a.id))  # Codex v5: not news without whose each one is
        self.day(0, self.b); self.assertEqual(self.b.runs, [])

    def test_after_being_away_a_mac_offers_only_macs_it_has_seen_writing(self):  # Codex r1, 4
        self.at(12); self.a.sync()  # A back after hours: B's small file says nothing yet about now
        self.assertEqual([c['id'] for c in self.a.view(self.sid)['choices']], [self.a.id])
        self.at(12, 1); self.b.sync(); self.at(12, 2); self.a.sync()
        self.assertEqual(sorted(c['id'] for c in self.a.view(self.sid)['choices']), sorted([self.a.id, self.b.id]))

    def test_a_broken_item_is_skipped(self):
        clean = self.a.m.handover_clean
        good = self.a.m.sync_items(self.a.store)['schedules:' + self.sid]
        self.assertEqual(clean(good), good)
        for bad in (dict(good, owner='x'), dict(good, ownerRev=-1), dict(good, switch=dict(paused={'zz': 1}, on=None)), dict(good, time='25:00'),
                    dict(good, switch=dict(paused={}, on=dict(by=self.a.id, n=1, seen={}, extra=1))), dict(good, catchUp='yes'),
                    dict(good, switch=dict(paused={}, on=dict(by=self.a.id, n=1, seen={self.a.id: 999})))):  # a pause it cannot have seen
            self.assertIsNone(clean(bad))
        # Many Macs' pauses never make this Mac's own copy one it would not take from a file, and a backup's broken copy starts over.
        many = dict(good, switch=dict(paused={'%016x' % i: 1 for i in range(50)}, on=None))
        with self.a.store.lock:
            self.a.m.handover_put(self.a.store, self.sid, many, ()); self.a.m.handover_put(self.a.store, self.sid, dict(many, switch=dict(paused={'%016x' % (i + 50): 1 for i in range(50)}, on=None)), ())
            self.assertIsNotNone(clean(self.a.m.sync_items(self.a.store)['schedules:' + self.sid]))
            self.a.schedule(self.sid)['switch'] = {}
            self.assertIsNotNone(clean(self.a.m.sync_items(self.a.store)['schedules:' + self.sid]))


if __name__ == '__main__':
    unittest.main()
