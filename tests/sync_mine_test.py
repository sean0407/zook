# -*- coding: utf-8 -*-
"""以這台為準: after a backup was put back, switching syncing on again can keep what was put back instead of the folder's newer versions.
What only another Mac has stays, a conversation that differs is kept as a copy, and it is offered only after a restore."""
import errno, json, os, re, shutil, subprocess, tempfile, time, unittest
from pathlib import Path
from unittest import mock

from sync_keep_test import Mac

JS = (Path(__file__).resolve().parents[1] / 'frontend/js/39-upkeep.js').read_text(encoding='utf-8')
NODE = shutil.which('node')


class MineTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup); self.root = Path(temp.name).resolve()
        self.folder = self.root / 'cloud'; self.folder.mkdir()
        self.a, self.b = Mac(self.root, 'a', self.folder), Mac(self.root, 'b', self.folder)
        self.addCleanup(lambda: [mac.app.server_close() for mac in (self.a, self.b)])
        self.a.new_bot('x'); self.a.new_bot('kept')
        self.a.save(lambda d: (d['knowledge'].append(dict(id='k', title='筆記', content='好的', botId='', tags=[], createdAt='', updatedAt='')),
                               d['memories'].append(dict(id='m', content='好的記憶', botId='x', createdBy='user', createdAt='')),
                               d['settings'].update(rules='好的規則', sections=['團隊'])))
        self.assertTrue(self.a.join()['on']); self.assertTrue(self.b.join('replace')['on']); self.rounds()
        self.assertNotEqual(self.a.store.data['sync']['deviceId'], self.b.store.data['sync']['deviceId'])
        self.backup = self.a.m.backup_write(self.a.store, 'manual', self.a.store.data)

    def rounds(self, n=3):
        for _ in range(n): self.a.sync(); self.b.sync()

    def spoil(self):
        """On B, after the backup: everything A will put back is changed, and there is something new."""
        def bad(d):
            d['knowledge'][0].update(content='壞的'); d['memories'][0].update(content='壞的記憶'); d['settings'].update(rules='壞的規則', sections=['團隊', 'B 的分組'])
            self.b.bot('x').update(instructions='壞的指示')
            d['knowledge'].append(dict(id='only-b', title='只有 B', content='B 的', botId='', tags=[], createdAt='', updatedAt=''))
        self.b.save(bad); self.b.add('x', '之後說的'); self.b.new_bot('only'); self.rounds()
        self.assertEqual(self.a.item('knowledge', 'k')['content'], '壞的')

    def restore(self):
        with self.a.store.lock: self.a.m.backup_restore(self.a.app, self.backup)
        self.assertFalse(self.a.m.sync_view(self.a.store)['on'])

    def safeties(self, mac): return len([x for x in mac.m.backup_list(mac.store) if x['kind'] == 'safety'])

    def is_a(self, *macs):
        for mac in macs or (self.a, self.b):
            self.assertEqual(mac.item('knowledge', 'k')['content'], '好的', mac.name)
            self.assertEqual(mac.item('memories', 'm')['content'], '好的記憶')
            self.assertEqual(mac.store.data['settings']['rules'], '好的規則')
            self.assertEqual(mac.bot('x')['instructions'], '')
            self.assertEqual(mac.item('knowledge', 'only-b')['content'], 'B 的')
            self.assertIsNotNone(mac.bot('only')); self.assertIn('B 的分組', mac.store.data['settings']['sections'])
            said = mac.said('x')
            self.assertEqual(sorted(said, key=len), [['一', '二'], ['一', '二', '之後說的']], mac.name)
            chats = mac.bot('x')['chats']
            self.assertEqual(said[[c['id'] for c in chats].index('x-c')], ['一', '二'])  # the conversation itself is as it was put back

    def test_both_macs_end_with_what_was_put_back(self):
        self.spoil(); self.restore()
        self.assertTrue(self.a.m.sync_view(self.a.store)['restored'])
        before = self.safeties(self.a), self.safeties(self.b)
        self.assertTrue(self.a.join('mine')['on']); self.is_a(self.a)
        self.rounds(4); self.is_a()
        self.assertEqual((self.safeties(self.a), self.safeties(self.b)), (before[0] + 1, before[1] + 1))  # each what it had itself, once
        self.assertEqual([len(self.theirs(m)) for m in (self.a, self.b)], [1, 0])  # and A also what B had
        self.assertFalse(self.a.m.sync_view(self.a.store)['restored']); self.assertNotIn('mine', self.a.store.data['sync'])
        self.assertFalse(any(self.a.sync()[k] or self.b.sync()[k] for k in ('took', 'conflicts')))  # settled
        self.b.save(lambda d: d['knowledge'][0].update(content='更晚的')); self.rounds()
        self.assertEqual(self.a.item('knowledge', 'k')['content'], '更晚的')  # from now on newer wins again

    def test_only_offered_after_a_restore(self):
        self.a.leave()
        with self.assertRaises(ValueError): self.a.join('mine')
        self.assertFalse(self.a.m.sync_view(self.a.store)['on'])
        self.restore(); self.a.join('merge')
        self.assertFalse(self.a.m.sync_view(self.a.store)['restored']); self.a.leave()
        with self.assertRaises(ValueError): self.a.join('mine')

    def test_joining_as_before_after_a_restore_takes_the_folder(self):
        self.spoil(); self.restore(); self.a.join('merge'); self.rounds()
        self.assertEqual(self.a.item('knowledge', 'k')['content'], '壞的'); self.assertEqual(self.b.item('knowledge', 'k')['content'], '壞的')

    def test_offered_after_a_damaged_data_file(self):
        self.spoil(); self.a.leave()
        (self.root / 'a' / 'backups').mkdir(exist_ok=True); self.a.store.path.write_text('{broken', encoding='utf-8'); self.a.open()
        self.assertTrue(self.a.store.data['settings'].get('recovered'))
        self.assertTrue(self.a.m.sync_view(self.a.store)['restored'])

    def test_a_restore_that_did_not_happen_offers_nothing(self):
        with mock.patch.object(self.a.m, '_write_whole', side_effect=OSError(errno.ENOSPC, 'full')), self.assertRaises(ValueError), self.a.store.lock:
            self.a.m.backup_restore(self.a.app, self.backup)
        self.assertFalse(self.a.m.sync_view(self.a.store)['restored'])

    def test_deleted_elsewhere(self):
        self.b.save(lambda d: d['knowledge'].append(dict(id='new', title='新', content='新', botId='', tags=[], createdAt='', updatedAt=''))); self.rounds()
        c = Mac(self.root, 'c', self.folder); self.addCleanup(lambda: c.app.server_close()); c.join('replace')  # off from here on: its file still has everything
        self.b.drop('x'); self.b.save(lambda d: (d.update(memories=[]), d.update(knowledge=[]))); self.rounds()
        self.assertIsNone(self.a.bot('x')); self.restore(); self.a.join('mine')
        for _ in range(3): self.a.sync(); self.b.sync(); c.sync()
        for mac in (self.a, self.b, c):
            self.assertEqual(mac.said('x'), [['一', '二']], mac.name); self.assertEqual(mac.item('knowledge', 'k')['content'], '好的')
            self.assertEqual(mac.item('memories', 'm')['content'], '好的記憶'); self.assertIsNone(mac.item('knowledge', 'new'))

    def test_cut_short_and_done_again_ends_the_same(self):
        for at in ('data', 'marks'):
            with self.subTest(at):
                if at == 'marks': self.setUp()
                self.spoil(); self.restore()
                real, calls = (self.a.store.save if at == 'data' else self.a.m.sync_marks_save), []
                class Crash(BaseException): pass
                def cut(*args, **more):
                    calls.append(1)
                    if at == 'data' or len(calls) == 2: raise Crash()
                    return real(*args, **more)
                with self.a.store.lock: self.assertIsNone(self.a.m.sync_join(self.a.store, str(self.folder), False, True))
                with mock.patch.object(*((self.a.store, 'save') if at == 'data' else (self.a.m, 'sync_marks_save')), side_effect=cut), self.assertRaises(Crash): self.a.sync()
                self.a.open()  # only what is on disk
                self.assertEqual('mine' in self.a.store.data['sync'], at == 'data')
                self.rounds(4); self.is_a()

    def test_a_full_disk_does_not_forget_it(self):
        self.spoil(); self.restore()
        with self.a.store.lock: self.a.m.sync_join(self.a.store, str(self.folder), False, True)
        with mock.patch.object(self.a.store, 'save', side_effect=OSError(errno.ENOSPC, 'full')): self.assertTrue(self.a.sync()['error'])
        self.assertTrue(self.a.store.data['sync']['mine']); self.b.sync(); self.assertEqual(self.b.item('knowledge', 'k')['content'], '壞的')
        self.rounds(4); self.is_a()

    def test_the_other_mac_takes_nothing_before_it_kept_its_own(self):
        self.spoil(); self.restore(); self.a.join('mine')
        with mock.patch.object(self.b.m, 'backup_write', side_effect=OSError(errno.ENOSPC, 'full')): self.assertIn('還原前', self.b.sync()['error'])
        self.assertEqual(self.b.item('knowledge', 'k')['content'], '壞的')
        self.rounds(4); self.is_a()

    def test_a_schedule_conversation_that_was_still_empty_keeps_the_others_words(self):
        self.a.save(lambda d: self.a.bot('x')['chats'].append(dict(id='s', kind='schedule', title='排程', createdAt='', updatedAt='', messages=[])))
        self.backup = self.a.m.backup_write(self.a.store, 'manual', self.a.store.data); self.rounds()
        self.b.save(lambda d: next(c for c in self.b.bot('x')['chats'] if c['id'] == 's').update(messages=[dict(id='s1', role='user', content='排程說的')])); self.rounds()
        self.restore(); self.a.join('mine'); self.rounds()
        for mac in (self.a, self.b): self.assertIn(['排程說的'], mac.said('x'))

    def test_what_a_mac_allows_is_never_widened(self):
        self.b.save(lambda d: (self.b.bot('x').update(permission='ask', localLimit=True, gateFull=False, syncedModel=True), d['memories'][0].update(origin='bot'))); self.rounds()
        limits = {k: self.b.bot('x').get(k) for k in self.b.m.LOCAL_GRANTS}
        self.restore(); self.a.join('mine'); self.rounds(4)
        self.assertEqual({k: self.b.bot('x').get(k) for k in self.b.m.LOCAL_GRANTS}, limits)
        for mac in (self.a, self.b): self.assertTrue(mac.bot('x').get('syncedModel')); self.assertEqual(mac.item('memories', 'm')['origin'], 'bot')

    def test_a_fast_clock_that_only_deletes_is_told(self):
        self.b.clock.ahead = 3 * 86400; self.b.drop('x'); self.b.sync(); self.a.sync()
        self.assertIsNotNone(self.a.bot('x')); self.assertIn('時鐘', self.a.error())
        self.b.clock.ahead = 0

    def third(self):
        c = Mac(self.root, 'c', self.folder); self.addCleanup(lambda: c.app.server_close()); c.join('replace'); self.rounds(1); return c

    def theirs(self, mac): return [x['name'] for x in mac.m.backup_list(mac.store) if x['kind'] == 'sync']
    def file(self, mac): return self.folder / ('zook-sync-%s.json' % mac.store.data['sync']['deviceId'])
    def note(self, mac, text): mac.save(lambda d: mac.item('knowledge', 'k').update(content=text))
    def words(self, mac): return sum(mac.said('x'), [])

    def test_a_copy_that_was_not_written_is_made_again(self):
        self.spoil(); self.restore(); real = self.a.store._chat_write
        def write(key, rel, messages):
            if any(m['content'] == '之後說的' for m in messages): raise OSError(errno.ENOSPC, 'full')
            return real(key, rel, messages)
        with mock.patch.object(self.a.store, '_chat_write', side_effect=write): self.a.join('mine')
        self.assertTrue(self.a.error()); self.a.open(); self.rounds(4); self.is_a()

    def test_words_deleted_elsewhere_do_not_come_back_as_a_copy(self):
        c = self.third(); self.b.add('x', '刪掉的話'); self.b.sync(); c.sync(); self.a.sync()  # C is away from here on
        self.b.save(lambda d: self.b.m.sync_remove(self.b.store, 'chats:x:x-c')); self.rounds(); self.assertNotIn('刪掉的話', self.words(self.a))
        self.restore(); self.a.join('mine'); self.rounds()
        for _ in range(3): c.sync(); self.a.sync(); self.b.sync()
        for mac in (self.a, self.b, c): self.assertEqual([t for t in mac.said('x') if t], [['一', '二']], mac.name)

    def test_two_macs_put_back_are_each_kept_from(self):
        c = self.third(); self.note(self.b, '乙的舊筆記'); self.rounds(); c.sync(); old = self.b.m.backup_write(self.b.store, 'manual', self.b.store.data)
        self.note(self.b, '新筆記'); self.rounds(); c.sync(); self.backup = self.a.m.backup_write(self.a.store, 'manual', self.a.store.data)
        self.a.clock.ahead = 3600; self.restore(); self.a.join('mine')
        before, stale = self.safeties(c), self.file(c).read_bytes(); c.sync(); self.assertEqual(self.safeties(c), before + 1)
        self.note(c, '丙剛改的'); c.sync()
        now, ahead = self.file(c).read_bytes(), self.file(self.a).read_bytes()  # B is put back before either file reached it
        self.file(c).write_bytes(stale); self.file(self.a).unlink()
        with self.b.store.lock: self.b.m.backup_restore(self.b.app, old)
        self.b.join('mine'); self.file(c).write_bytes(now); self.file(self.a).write_bytes(ahead)
        c.sync(); self.assertEqual(c.item('knowledge', 'k')['content'], '乙的舊筆記'); self.assertEqual(self.safeties(c), before + 2)
        for _ in range(4): self.a.sync(); self.b.sync(); c.sync()
        self.assertEqual(self.safeties(c), before + 2)  # known now: not once a round

    def test_the_same_moment_on_two_macs_ends_alike(self):
        c = self.third(); self.note(self.b, '乙的'); self.rounds(); c.sync(); old = self.b.m.backup_write(self.b.store, 'manual', self.b.store.data)
        c.clock.ahead = 7200; self.note(c, '丙的'); c.sync(); self.rounds()
        self.restore(); self.a.join('mine'); hidden = self.file(self.a).read_bytes(); self.file(self.a).unlink()
        with self.b.store.lock: self.b.m.backup_restore(self.b.app, old)
        self.b.join('mine'); self.file(self.a).write_bytes(hidden)
        for _ in range(4): self.a.sync(); self.b.sync(); c.sync()
        self.assertEqual(len({m.item('knowledge', 'k')['content'] for m in (self.a, self.b, c)}), 1)

    def test_once_saved_it_is_not_done_again(self):
        for again in (False, True):
            with self.subTest(restarted=again):
                if again: self.setUp()
                self.spoil(); self.restore(); real, calls = self.a.m.sync_marks_save, []
                with self.a.store.lock: self.a.m.sync_join(self.a.store, str(self.folder), False, True)
                def cut(*args):
                    calls.append(1)
                    if len(calls) > 1: raise OSError(errno.ENOSPC, 'full')
                    return real(*args)
                with mock.patch.object(self.a.m, 'sync_marks_save', side_effect=cut): self.assertTrue(self.a.sync()['error'])
                if again: self.a.open()
                time.sleep(0.03); self.note(self.b, '失敗之後改的'); self.b.sync(); self.rounds(4)
                for mac in (self.a, self.b): self.assertEqual(mac.item('knowledge', 'k')['content'], '失敗之後改的')

    def test_every_different_conversation_is_kept(self):
        c = self.third(); c.add('x', '丙說的'); c.sync(); time.sleep(0.01); stay = self.file(c).read_bytes(); self.file(c).unlink()
        self.b.add('x', '乙說的'); self.b.sync(); self.file(c).write_bytes(stay)  # C does not come back
        self.restore(); self.a.join('mine'); self.assertIn('乙說的', self.words(self.a)); self.assertIn('丙說的', self.words(self.a))
        self.rounds(); c.sync(); self.rounds(); c.sync()
        for mac in (self.a, self.b, c): self.assertEqual(sorted(mac.said('x'), key=str), sorted([['一', '二'], ['一', '二', '乙說的'], ['一', '二', '丙說的']], key=str), mac.name)

    def test_a_message_changed_in_place_is_kept(self):
        self.b.save(lambda d: self.b.bot('x')['messages'][1].update(content='二，改過')); self.rounds()
        self.restore(); self.a.join('mine'); self.rounds()
        for mac in (self.a, self.b): self.assertEqual(sorted(mac.said('x')), [['一', '二'], ['一', '二，改過']])

    def test_what_every_other_mac_had_can_be_put_back(self):
        self.spoil(); self.restore(); self.a.join('mine'); self.is_a(self.a)
        names = self.theirs(self.a); self.assertEqual(len(names), 1)
        with self.a.store.lock: self.a.m.backup_restore(self.a.app, names[0])
        self.assertEqual(self.a.item('knowledge', 'k')['content'], '壞的'); self.assertEqual(self.a.bot('x')['instructions'], '壞的指示'); self.assertEqual(self.a.said('x'), [['一', '二', '之後說的']])
        self.assertEqual(self.a.store.data['settings']['rules'], '壞的規則'); self.assertIsNotNone(self.a.bot('only'))

    def test_nothing_happens_until_every_other_mac_is_read_and_kept(self):
        self.spoil(); self.restore(); whole = self.file(self.b).read_bytes(); self.file(self.b).write_bytes(whole[:200])
        self.a.join('mine'); self.assertIn('讀不到', self.a.error()); self.assertFalse(self.file(self.a).exists())
        self.file(self.b).unlink(); away = self.folder / ('.' + self.file(self.b).name + '.icloud'); away.write_text('x'); self.a.sync(); self.assertIn('讀不到', self.a.error())
        away.unlink(); self.file(self.b).write_bytes(whole)
        with mock.patch.object(self.a.m, 'backup_write', side_effect=OSError(errno.ENOSPC, 'full')): self.assertIn('同步前', self.a.sync()['error'])
        self.assertFalse(self.file(self.a).exists()); self.rounds(4); self.is_a()

    @unittest.skipUnless(NODE, 'needs node')
    def test_the_choice_is_shown_before_anything_is_taken(self):
        def draw(found, days):
            at = '' if days is None else time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time() - days * 86400))
            parts = [re.search(p, JS, re.S | re.M).group(0) for p in (r'^  const SYNC_JOIN = .*?$', r'^  const SYNC_MINE = .*?$', r'^  function syncJoinForm\(.*?^  }$')]
            stubs = "const esc = String, formatDate = x => 'DATE'; const dropdown = (n, v, o) => '[' + v + '|' + o.map(x => x.id).join() + ']';"
            return subprocess.run([NODE, '-e', stubs + '\n'.join(parts) + ';console.log(syncJoinForm(%s, %s))' % (json.dumps(found), json.dumps(at))], capture_output=True, text=True, check=True).stdout
        b = dict(folder='/c', others=[dict(name='B')], unread=0)
        self.assertIn('[mine|mine,replace,merge]', draw(b, 1)); self.assertIn('更新到最新版', draw(b, 1)); self.assertIn('DATE', draw(b, 1))
        self.assertIn('[merge|mine,replace,merge]', draw(b, 8)); self.assertIn('DATE', draw(b, 8))
        self.assertIn('沒有讀到', draw(dict(b, others=[]), 1)); self.assertIn('[mine|mine,merge]', draw(dict(b, others=[]), 1))
        self.assertIn('還讀不到', draw(dict(b, others=[], unread=1), 1))
        self.assertIn('if (!found.others.length && !state.sync?.restored)', JS)

    def ask_mine(self):
        with self.a.store.lock: self.a.m.sync_join(self.a.store, str(self.folder), False, True)

    def test_no_backup_of_the_round_is_dropped(self):
        self.spoil(); self.restore(); first = [x['name'] for x in self.a.m.backup_list(self.a.store) if x['kind'] == 'safety'][0]; whole = json.loads(self.file(self.b).read_text())
        for n in range(11): whole['device']['name'] = 'Mac %d' % n; (self.folder / ('zook-sync-%016x.json' % (n + 1))).write_text(json.dumps(whole))
        self.ask_mine()
        with mock.patch.object(self.a.m, 'sync_mine', side_effect=RuntimeError('stopped')), self.assertRaises(RuntimeError): self.a.sync()
        made = self.theirs(self.a); self.assertEqual(len(made), 12)
        for name in made[:2]: self.a.m.backup_path(self.a.store, name).unlink()
        self.a.m.backup_path(self.a.store, made[2]).write_bytes(b'broken'); self.a.open()
        self.assertFalse(self.a.sync().get('error')); labels = self.a.m.backup_labels(self.a.store)
        good = {labels.get(name) for name in self.theirs(self.a) if self.a.m._backup_whole(self.a.store, name)}; self.assertEqual(len(good), 12, good)
        self.assertEqual(sorted(set(made[3:]) - set(self.theirs(self.a))), []); self.assertTrue(self.a.m._backup_whole(self.a.store, first)); self.assertNotIn('batch', self.a.store.data['sync'])

    def test_what_was_here_before_the_restore_outlives_many_tries(self):
        self.spoil(); self.restore(); first = [x['name'] for x in self.a.m.backup_list(self.a.store) if x['kind'] == 'safety'][0]
        whole = self.file(self.b).read_bytes(); self.file(self.b).write_bytes(b'{')
        for _ in range(12):
            self.ask_mine(); self.a.sync(); self.assertTrue(self.a.m._backup_whole(self.a.store, self.a.store.data['sync']['own'])); self.a.leave()
        self.assertTrue(self.a.m.backup_path(self.a.store, first)); self.file(self.b).write_bytes(whole); self.a.join('mine'); self.rounds(4); self.is_a()

    def test_another_macs_data_is_never_put_back_by_itself(self):
        self.spoil(); self.restore(); self.a.join('mine'); self.assertEqual(len(self.theirs(self.a)), 1)
        newest = self.a.m.backup_path(self.a.store, self.theirs(self.a)[0]); later = time.time() + 5; os.utime(newest, (later, later))
        self.a.store.path.write_text('{broken', encoding='utf-8'); self.a.open()
        self.assertTrue(self.a.store.data['settings'].get('recovered')); self.assertEqual(self.a.item('knowledge', 'k')['content'], '好的')

    def test_a_reply_that_began_while_waiting_puts_the_round_off(self):
        self.spoil(); self.restore(); whole = self.file(self.b).read_bytes(); self.file(self.b).write_bytes(b'{'); self.a.join('mine')
        job = dict(id='j', botId='x', chatId='x-c', status='running'); self.a.store.data['jobs'].append(job); self.file(self.b).write_bytes(whole)
        self.assertIn('回覆', self.a.sync()['error']); self.assertTrue(self.a.store.data['sync']['mine']); self.assertFalse(self.file(self.a).exists())
        self.a.store.data['jobs'].remove(job); self.rounds(4); self.is_a()

    def test_a_file_with_a_part_that_cannot_be_kept_stops_it(self):
        self.spoil(); self.restore(); whole = json.loads(self.file(self.b).read_text()); good = self.file(self.b).read_bytes(); whole['device']['name'] = '家裡的 Mac'
        chat = next(e for k, e in whole['items'].items() if k == 'chats:x:x-c')
        for key, entry in (('chats:ghost:c', dict(chat)), ('knowledge:odd', dict(t=time.time(), v=dict(title='壞筆記', content=5))), ('bots:x', dict(whole['items']['bots:x'], t='soon'))):
            with self.subTest(key):
                self.file(self.b).write_text(json.dumps(dict(whole, items=dict(whole['items'], **{key: entry}))))
                if key == 'chats:ghost:c': self.a.join('mine')
                else: self.a.sync()
                self.assertIn('家裡的 Mac', self.a.error()); self.assertIn('不完整', self.a.error()); self.assertEqual(self.theirs(self.a), []); self.assertTrue(self.a.store.data['sync']['mine'])
        self.file(self.b).write_bytes(good); self.rounds(4); self.is_a()

    def test_more_than_the_others_can_read_is_not_sent(self):
        self.spoil(); big = lambda item: dict(id=item, title=item, content='字' * 30000, botId='', tags=[], createdAt='', updatedAt='')
        self.b.save(lambda d: d['knowledge'].append(big('big-b'))); self.b.sync(); self.restore(); self.a.save(lambda d: d['knowledge'].append(big('big-a')))
        with mock.patch.object(self.a.m, 'MAX_SYNC_FILE', 150000):
            self.a.join('mine'); self.assertIn('100 MB', self.a.error()); self.assertTrue(self.a.store.data['sync']['mine']); self.assertFalse(self.file(self.a).exists())
            self.assertIsNone(self.a.item('knowledge', 'big-b')); self.assertEqual(self.a.said('x'), [['一', '二']])  # nothing half done is left for the next save
            self.a.save(lambda d: None); self.a.open()
        self.rounds(4); self.is_a()
        before = self.file(self.b).read_bytes()
        with mock.patch.object(self.b.m, 'MAX_SYNC_FILE', 150000): self.note(self.b, '太大之後'); self.assertIn('100 MB', self.b.sync()['error'])
        self.assertEqual(self.file(self.b).read_bytes(), before); self.rounds(); self.assertEqual(self.a.item('knowledge', 'k')['content'], '太大之後')

    def test_exactly_the_same_moment_ends_alike_on_three_macs(self):
        c = self.third(); self.note(self.b, '乙的'); self.b.save(lambda d: self.b.bot('x')['messages'][1].update(content='乙回的')); self.rounds(); c.sync(); old = self.b.m.backup_write(self.b.store, 'manual', self.b.store.data)
        c.clock.ahead = 7200; self.note(c, '丙的'); c.save(lambda d: c.bot('x')['messages'][1].update(content='丙回的')); c.sync(); self.rounds()
        with mock.patch.object(self.a.m.secrets, 'token_hex', side_effect=['a' * 16, 'a' * 8 + 'b' * 8]):
            self.restore(); self.a.join('mine'); hidden = self.file(self.a).read_bytes(); self.file(self.a).unlink()
            with self.b.store.lock: self.b.m.backup_restore(self.b.app, old)
            self.b.join('mine')
        self.file(self.a).write_bytes(hidden)
        self.assertEqual(*[json.loads(self.file(m).read_text())['items']['knowledge:k']['t'] for m in (self.a, self.b)])
        for _ in range(5): c.sync(); self.b.sync(); self.a.sync()
        self.assertEqual(len({m.item('knowledge', 'k')['content'] for m in (self.a, self.b, c)}), 1)
        self.assertEqual(*[sorted(m.said('x')) for m in (self.a, self.b)]); self.assertEqual(*[sorted(m.said('x')) for m in (self.a, c)])
        self.assertIn(['一', '丙回的'], self.a.said('x'))
        self.assertFalse(any(m.sync()['took'] for m in (self.a, self.b, c)))

    def test_a_new_round_is_told_however_many_there_were(self):
        many = ['%012x%016x' % (1000 + n, n) for n in range(1200)]; self.a.store.data['sync']['bases'] = list(many); self.b.store.data['sync']['bases'] = list(many)
        self.spoil(); self.restore(); self.a.join('mine'); before = self.safeties(self.b); self.b.sync(); self.assertEqual(self.safeties(self.b), before + 1)
        self.rounds(4); self.is_a(); self.assertEqual(self.safeties(self.b), before + 1)
        self.assertEqual(self.a.store.data['sync']['bases'], self.b.store.data['sync']['bases']); self.assertLessEqual(len(self.a.store.data['sync']['bases']), 200)

    def test_no_second_copy_of_the_same_words(self):
        self.b.add('x', '之後說的'); self.b.save(lambda d: self.b.bot('x')['chats'].append(dict(id='same', title='已有的副本', createdAt='', updatedAt='', messages=[dict(m) for m in self.b.bot('x')['messages']]))); self.rounds()
        self.restore(); self.a.join('mine'); self.rounds()
        for mac in (self.a, self.b): self.assertEqual(sorted(mac.said('x'), key=len), [['一', '二'], ['一', '二', '之後說的']])

    def renamed(self, mac, name):
        whole = json.loads(self.file(mac).read_text()); whole['device']['name'] = name; self.file(mac).write_text(json.dumps(whole)); return whole

    def test_a_part_a_backup_would_not_take_stops_it(self):
        self.spoil(); self.restore(); good = self.file(self.b).read_bytes(); whole = self.renamed(self.b, '家裡的 Mac')
        said = whole['items']['chats:x:x-c']['v']['messages']; said[0]['id'] = 123; self.file(self.b).write_text(json.dumps(whole))
        self.a.join('mine'); self.assertIn('家裡的 Mac', self.a.error()); self.assertIn('不完整', self.a.error())
        self.assertEqual(self.theirs(self.a), []); self.assertTrue(self.a.store.data['sync']['mine']); self.assertFalse(self.file(self.a).exists())
        said[0].update(id='ok', attachments=[dict(id=5, name='a.txt')]); self.file(self.b).write_text(json.dumps(whole)); self.assertIn('不完整', self.a.sync()['error'])
        self.file(self.b).write_bytes(good); self.rounds(4); self.is_a()

    def broken(self, mac, kind):
        real = mac.m.backup_save
        return mock.patch.object(mac.m, 'backup_save', side_effect=lambda folder, name, fill: real(folder, name, (lambda out: out.write(b'broken')) if '-%s-' % kind in name else fill))

    def test_every_backup_is_read_back_before_anything_is_taken(self):
        self.spoil(); self.restore(); self.renamed(self.b, '家裡的 Mac')
        with self.broken(self.a, 'sync'):
            self.a.join('mine'); self.a.sync(); self.assertIn('家裡的 Mac', self.a.error()); self.assertIn('同步前', self.a.error())
        self.assertEqual(self.theirs(self.a), []); self.assertTrue(self.a.store.data['sync']['mine']); self.assertFalse(self.file(self.a).exists())
        self.a.sync(); self.is_a(self.a); kept = self.safeties(self.b)
        with self.broken(self.b, 'safety'): self.assertIn('還原前', self.b.sync()['error'])
        self.assertEqual(self.b.item('knowledge', 'k')['content'], '壞的'); self.assertEqual(self.safeties(self.b), kept)
        self.rounds(4); self.is_a()

    def test_which_backup_could_not_be_made_and_why_is_told(self):
        self.spoil(); self.restore(); self.renamed(self.b, '家裡的 Mac'); real = self.a.m.backup_write; self.ask_mine()
        def fails(kind, exc):
            def write(store, k, *more, **how):
                if k == kind: raise exc
                return real(store, k, *more, **how)
            return mock.patch.object(self.a.m, 'backup_write', side_effect=write)
        with fails('sync', OSError(errno.ENOSPC, 'full')): text = self.a.sync()['error']; [self.assertIn(x, text) for x in ('家裡的 Mac', '同步前', '磁碟滿了')]
        with fails('sync', OSError(errno.EACCES, 'no')): text = self.a.sync()['error']; [self.assertIn(x, text) for x in ('家裡的 Mac', '寫不進')]; self.assertNotIn('磁碟滿了', text)
        with fails('sync', self.a.m.BackupTooBig('x')): text = self.a.sync()['error']; [self.assertIn(x, text) for x in ('家裡的 Mac', '同步前', '太大', '刪掉')]; self.assertNotIn('磁碟', text)
        self.a.m.backup_path(self.a.store, self.a.store.data['sync']['own']).unlink()
        with fails('safety', self.a.m.BackupTooBig('x')): text = self.a.sync()['error']; [self.assertIn(x, text) for x in ('這台 Mac', '還原前', '太大')]; self.assertNotIn('家裡的 Mac', text)
        self.rounds(4); self.is_a()

    def test_the_first_and_the_newest_backup_of_a_round_not_done_yet_stay(self):
        self.spoil(); self.restore(); self.ask_mine(); made = []
        for n in range(12):
            self.note(self.b, '第 %d 次' % n); self.b.sync()
            with mock.patch.object(self.a.store, 'save_chats', side_effect=OSError(errno.ENOSPC, 'full')): self.assertTrue(self.a.sync()['error'])
            now = self.theirs(self.a); made += [x for x in now if x not in made]; self.assertIn(made[0], now); self.assertLessEqual(len(now), 2)
            self.assertIn('第 %d 次' % n, self.kept_words(self.a, 'sync'))
        self.assertIn('第 0 次', self.kept_words(self.a, 'sync')); self.rounds(4); self.is_a()

    def kept_words(self, mac, kind): return ' '.join(json.dumps(mac.m.backup_check(mac.m.backup_read(mac.m.backup_path(mac.store, x['name']))), ensure_ascii=False) for x in mac.m.backup_list(mac.store) if x['kind'] == kind)

    def test_a_copy_that_was_edited_is_never_written_over(self):
        for backed_up in (True, False):
            with self.subTest(edited_copy_in_backup=backed_up):
                if not backed_up: self.setUp()
                self.b.add('x', '之後說的'); self.rounds(); c = self.third()  # C is away from here on: its file keeps this version
                old = self.backup; self.restore(); self.a.join('mine'); self.rounds()
                def edit(d):
                    chat = next(x for x in self.a.bot('x')['chats'] if x['id'] != 'x-c'); talk = self.a.m.chat_messages(self.a.bot('x'), chat['id']); talk[-1]['content'] = '我改過的'
                    if self.a.bot('x')['chatId'] != chat['id']: chat['messages'] = talk
                self.a.save(edit); self.rounds(); self.backup = self.a.m.backup_write(self.a.store, 'manual', self.a.store.data) if backed_up else old
                self.restore(); self.a.join('mine'); self.assertFalse(self.a.error()); self.rounds()
                for mac in (self.a, self.b): self.assertEqual(sorted(mac.said('x'), key=str), sorted([['一', '二'], ['一', '二', '之後說的'], ['一', '二', '我改過的']], key=str), mac.name)

    def olders(self, mac): return [x['name'] for x in mac.m.backup_list(mac.store) if x['kind'] == 'older']

    def as_older(self, mac):
        """Its file as Zook 0.25.106 writes it: nothing about 以這台為準."""
        whole = json.loads(self.file(mac).read_text()); whole.pop('bases', None); self.file(mac).write_text(json.dumps(whole))

    def unsent(self, mac, text):
        """Changed while the folder was away: Zook knows when, and nobody was sent it."""
        away = self.root / 'away'; self.note(mac, text); self.folder.rename(away); mac.sync(); away.rename(self.folder); time.sleep(0.03)

    def through_an_older_mac(self):
        """A is put back, B (an older Zook) passes it on, and A's own file has not reached C, which has a change nobody was sent."""
        c = self.third(); self.spoil(); c.sync(); self.unsent(c, '丙還沒送的'); self.restore(); self.a.join('mine')
        self.b.sync(); self.as_older(self.b); ahead = self.file(self.a).read_bytes(); self.file(self.a).unlink(); return c, ahead

    def test_what_an_older_mac_passed_on_is_kept_from(self):
        c, ahead = self.through_an_older_mac(); before, had = self.safeties(c), self.olders(c); c.sync(); made = set(self.olders(c)) - set(had)
        self.assertEqual(c.item('knowledge', 'k')['content'], '好的'); self.assertEqual(len(made), 1); self.assertEqual(self.safeties(c), before)
        data = c.m.backup_read(c.m.backup_path(c.store, made.pop())); self.assertEqual(next(x for x in data['knowledge'] if x['id'] == 'k')['content'], '丙還沒送的')
        for _ in range(3): c.sync()
        self.file(self.a).write_bytes(ahead)
        for _ in range(3): c.sync(); self.a.sync(); self.b.sync(); self.as_older(self.b)
        self.assertEqual(len(self.olders(c)), len(had) + 1); self.is_a(self.a, self.b, c)

    def test_nothing_is_taken_from_an_older_mac_without_that_backup(self):
        c, _ = self.through_an_older_mac()
        with mock.patch.object(c.m, 'backup_write', side_effect=OSError(errno.ENOSPC, 'full')): c.sync(); self.assertIn('舊版', c.error()); self.assertIn('磁碟滿了', c.error())
        self.assertEqual(c.item('knowledge', 'k')['content'], '丙還沒送的'); self.assertEqual(c.bot('x')['instructions'], '壞的指示')
        c.sync(); self.assertFalse(c.error()); self.is_a(c)

    def test_an_older_mac_costs_few_backups_and_a_new_one_none(self):
        with mock.patch.object(self.a.m, 'backup_write', side_effect=AssertionError('not between two new ones')):
            for n in range(3): self.note(self.b, '新版 %d' % n); self.b.add('x', '話 %d' % n); self.rounds(1); self.a.sync()
        self.assertEqual(self.a.item('knowledge', 'k')['content'], '新版 2'); kept = {x['name'] for x in self.a.m.backup_list(self.a.store)}
        for n in range(5): self.b.add('x', '再說 %d' % n); self.from_older()
        self.assertEqual(self.a.said('x')[0][-1], '再說 4'); self.assertEqual(self.olders(self.a), [])  # nothing of this Mac's is gone: no backup
        for n in range(8): self.note(self.b, '舊版 %d' % n); self.from_older()
        self.assertLessEqual(len(self.olders(self.a)), self.a.m.BACKUP_KEEP['older'] + 1)  # one more when several are made in one second
        self.assertLessEqual(kept, {x['name'] for x in self.a.m.backup_list(self.a.store)})

    def from_older(self): self.b.sync(); self.as_older(self.b); self.a.sync(); self.a.sync()

    def test_whatever_an_older_mac_takes_the_place_of_is_in_a_backup(self):
        """By what it says, not by the day, and also when the other Mac's version grew from it. However many there were, none is trimmed away."""
        said = ['好的']
        for n in range(8):
            self.note(self.b, '內容 %d' % n); self.from_older(); self.assertEqual(self.a.item('knowledge', 'k')['content'], '內容 %d' % n)
            for text in said: self.assertIn(text, self.kept_words(self.a, 'older'))
            said.append('內容 %d' % n)
            if n == 4: self.a.open()
        self.b.save(lambda d: self.b.bot('x')['messages'][1].update(content='二，改過')); self.b.save(lambda d: (d['memories'][0].update(content='新記憶'), d['settings'].update(rules='新規則'), self.b.bot('x').update(instructions='新指示'))); self.from_older()
        self.b.save(lambda d: (d['memories'][0].update(content='更新的記憶'), d['settings'].update(rules='更新的規則'), self.b.bot('x').update(instructions='更新的指示'))); self.from_older()
        self.b.drop('x'); self.from_older(); self.assertIsNone(self.a.bot('x')); self.note(self.b, '最後'); self.from_older()
        newest = max(self.olders(self.a), key=lambda name: self.a.m.backup_path(self.a.store, name).stat().st_mtime_ns); before = len(self.a.store.data['bots'])
        with self.a.store.lock: self.a.m.backup_restore(self.a.app, newest)
        self.assertEqual(len(self.a.store.data['bots']), before + 1); held = self.a.bot(self.a.m.OLDER_BOT); talks = self.a.said(self.a.m.OLDER_BOT); whole = ' '.join(sum(talks, []))
        for text in said[:-1] + ['好的記憶', '新記憶', '好的規則', '新規則', '新指示']: self.assertIn(text, whole)
        self.assertIn(['一', '二'], talks); self.assertFalse(held.get('isAdmin')); self.assertEqual(self.a.m.bot_scope(held)[0], 'workspace')
        self.a.open(); self.a.join('mine'); self.assertFalse(self.a.error()); self.note(self.b, '還原之後'); self.from_older(); self.assertIn('內容 3', self.kept_words(self.a, 'older'))

    def test_a_backup_that_is_gone_does_not_count(self):
        self.note(self.b, '甲'); self.from_older(); self.assertIn('好的', self.kept_words(self.a, 'older'))
        for name in self.olders(self.a): self.a.m.backup_path(self.a.store, name).unlink()
        self.note(self.b, '好的'); self.from_older(); self.note(self.b, '乙'); self.from_older(); self.assertIn('好的', self.kept_words(self.a, 'older'))

    def test_joining_starts_only_with_a_backup_that_was_read_back(self):
        for how in ('merge', 'replace', 'mine'):
            with self.subTest(how):
                if how != 'merge': self.setUp()
                self.spoil(); self.restore(); was, notes = json.dumps(self.a.store.data['sync'], sort_keys=True), json.dumps(self.a.store.data['knowledge'])
                with self.broken(self.a, 'safety'): code, text = self.a.join(how)
                self.assertGreaterEqual(code, 400); self.assertIn('還原前', text); self.assertIn('讀回來', text)
                with mock.patch.object(self.a.m, 'backup_write', side_effect=self.a.m.BackupTooBig('x')): self.assertIn('太大', self.a.join(how)[1])
                self.assertEqual(json.dumps(self.a.store.data['sync'], sort_keys=True), was); self.assertEqual(json.dumps(self.a.store.data['knowledge']), notes)
                self.assertTrue(self.a.m.sync_view(self.a.store)['restored']); self.assertFalse(self.file(self.a).exists()); self.assertTrue(self.a.join(how)['on'])

    def test_a_backup_with_a_damaged_inside_is_made_again(self):
        self.spoil(); self.restore(); self.ask_mine()
        with mock.patch.object(self.a.store, 'save_chats', side_effect=OSError(errno.ENOSPC, 'full')): self.a.sync()
        path = self.a.m.backup_path(self.a.store, self.theirs(self.a)[0]); raw = bytearray(path.read_bytes()); raw[10:60] = b'\xff' * 50; path.write_bytes(bytes(raw))
        with self.assertRaises(ValueError) as told, self.a.store.lock: self.a.m.backup_restore(self.a.app, path.name)
        self.assertIn('無法讀取', str(told.exception)); self.rounds(4); self.is_a()

    def test_a_round_that_ends_in_an_unknown_way_is_told(self):
        with mock.patch.object(self.a.m, 'sync_note', side_effect=KeyError('odd')), mock.patch('traceback.print_exc'):
            self.assertIsNone(self.a.m.sync_if_on(self.a.app)); self.assertIn('沒有完成', self.a.error())
            self.a.store.data['sync']['lastError'] = ''; self.a.app.sync_last = 0; self.a.app.sync_tick(); self.assertIn('沒有完成', self.a.error())
        self.a.sync(); self.assertFalse(self.a.error())

    def test_a_backup_that_cannot_be_read_back_costs_no_older_one(self):
        self.spoil(); self.restore(); self.a.join('mine')
        while self.safeties(self.b) < 5: self.b.m.backup_write(self.b.store, 'safety', self.b.store.data)
        had = {x['name'] for x in self.b.m.backup_list(self.b.store)}
        with self.broken(self.b, 'safety'): self.b.sync(); self.b.sync(); self.assertIn('還原前', self.b.error())
        self.assertEqual({x['name'] for x in self.b.m.backup_list(self.b.store)}, had); self.rounds(4); self.is_a(); self.assertEqual(self.safeties(self.b), 5)
    def unreadable(self, mac, *names):
        real, paths = mac.m.backup_read, {str(mac.m.backup_path(mac.store, n)) for n in names}
        def read(path):
            if str(path) in paths: raise PermissionError(errno.EACCES, 'not now')
            return real(path)
        return mock.patch.object(mac.m, 'backup_read', side_effect=read)

    def test_a_backup_that_cannot_be_read_now_is_never_trimmed(self):
        for n in range(4): self.note(self.b, '甲%d' % n); self.from_older()
        only = max(self.olders(self.a), key=lambda n: self.a.m.backup_path(self.a.store, n).stat().st_mtime_ns)
        for name in set(self.olders(self.a)) - {only}: self.a.m.backup_path(self.a.store, name).unlink()
        self.a.open()
        with self.unreadable(self.a, only):
            for n in range(8): self.note(self.b, '乙%d' % n); self.from_older(); self.assertFalse(self.a.error())
            self.assertIn(only, self.olders(self.a)); self.assertLessEqual(len(self.olders(self.a)), self.a.m.BACKUP_KEEP['older'] + 2)
        self.note(self.b, '丙'); self.from_older(); newest = max(self.olders(self.a), key=lambda n: self.a.m.backup_path(self.a.store, n).stat().st_mtime_ns)
        text = json.dumps(self.a.m.backup_read(self.a.m.backup_path(self.a.store, newest)), ensure_ascii=False)
        for word in ['好的', '甲0', '甲2', '甲3', '乙0', '乙7']: self.assertIn(word, text)  # read again, and carried on
        for n in range(5): self.note(self.b, '丁%d' % n); self.from_older()
        self.assertIn('甲2', self.kept_words(self.a, 'older'))

    def test_damaged_ones_stay_for_the_user_and_there_is_an_end_to_it(self):
        folder = self.a.m.backup_home(self.a.store); bad = [folder / ('zook-older-2026010%d-000000.json.gz' % n) for n in range(1, 6)]
        for path in bad[:4]: path.write_bytes(b'broken')
        for n in range(8): self.note(self.b, '甲%d' % n); self.from_older()
        self.assertEqual(self.a.item('knowledge', 'k')['content'], '甲7'); self.assertTrue(all(p.exists() for p in bad[:4])); self.assertLessEqual(len(self.olders(self.a)), 4 + self.a.m.BACKUP_KEEP['older'] + 1)
        bad[4].write_bytes(b'broken'); self.note(self.b, '乙'); self.from_older(); had = self.olders(self.a); self.from_older()
        self.assertEqual(self.a.item('knowledge', 'k')['content'], '甲7'); self.assertIn('5 份', self.a.error()); self.assertIn('找不回來', self.a.error()); self.assertEqual(self.olders(self.a), had)
        bad[4].unlink(); self.from_older(); self.assertEqual(self.a.item('knowledge', 'k')['content'], '乙'); self.assertFalse(self.a.error())

    def test_a_name_given_to_a_conversation_is_kept_too(self):
        title = lambda mac, text: mac.save(lambda d: mac.bot('x')['chats'][0].update(title=text))
        self.unsent(self.a, '好的'); title(self.a, '客戶確認的最終報價'); self.a.sync(); title(self.b, '別的名字'); self.from_older()
        self.assertEqual(self.a.bot('x')['chats'][0]['title'], '別的名字'); self.assertIn('客戶確認的最終報價', self.kept_words(self.a, 'older'))
        count = len(self.olders(self.a)); self.b.add('x', '接著說'); self.from_older(); self.assertEqual(len(self.olders(self.a)), count)

    def test_every_field_the_user_can_set_counts(self):
        m, big = self.a.m, '字' * 5
        bot = dict({k: 'red' for k in m.SYNC_BOT_TEXT}, provider='codex', model='gpt', pinned=True, createdAt='')
        items = {'bots:x': bot, 'chats:x:c': dict(title=big, kind='', createdAt='', updatedAt='', messages=[dict(id='1', role='user', content=big)]),
                 'knowledge:k': dict(title=big, content=big, botId='x', tags=['a', 'b'], source='a.txt', createdAt='', updatedAt=''), 'memories:m': dict(content=big, botId='x', createdBy='user', createdAt='', origin='bot'),
                 'settings:shared': dict(rules=big, sections=['a', 'b']), 'settings:fallbacks': dict(order=['codex', 'claude'], models=dict(codex='gpt'))}
        for key, value in items.items():
            clean = m.sync_clean(key, value); self.assertIsNotNone(clean, key)
            for field, was in clean.items():
                if field in ('createdAt', 'updatedAt', 'kind', 'createdBy', 'origin', 'fixedModel'): continue  # not set by the user
                for other in ([was[::-1], was[:1]] if isinstance(was, list) and field != 'messages' else [[]] if field == 'messages' else [{}] if isinstance(was, dict) else [False] if was is True else ['別的']):
                    self.assertTrue(set(m._says(key, clean)) - set(m._says(key, dict(clean, **{field: other}))), (key, field, other))

    def test_a_full_backup_says_first_what_loses_nothing(self):
        self.note(self.b, '甲'); self.b.sync(); self.as_older(self.b)
        with mock.patch.object(self.a.m, 'backup_write', side_effect=self.a.m.BackupTooBig('x')): self.a.sync()
        text = self.a.error(); self.assertIn('找不回來', text); self.assertLess(text.index('每台 Mac 的 Zook 更新到最新版'), text.index('刪掉'))

    def test_lists_are_told_apart_by_their_items(self):
        m, seen = self.a.m, {}
        for items in (['研究、工作', '生活'], ['研究', '工作', '生活'], ['研究', '工作、生活'], ['生活', '研究、工作'], ['研究、工作', '生活', ''], ['', '研究、工作', '生活'], ['研究\n工作', '生活'], ['研究', '工作\n生活'], ['"研究"、"工作"', '生活'], ['研究、工作、生活']):
            for key, value in (('settings:shared', dict(rules='', sections=items)), ('knowledge:k', dict(title='t', content='c', tags=items))):
                says = m._says(key, value); shown = m._older_shown(says)
                for other, (theirs, text) in seen.get(key, {}).items(): self.assertTrue(set(says) - set(theirs), (items, other)); self.assertNotEqual(shown, text, (items, other))
                seen.setdefault(key, {})[tuple(items)] = says, shown
        self.assertIn('"研究、工作"、"生活"', seen['settings:shared'][('研究、工作', '生活')][1])
        self.assertNotEqual(m._says('settings:fallbacks', dict(order=['codex'], models=dict(codex='a、claude=b'))), m._says('settings:fallbacks', dict(order=['codex'], models=dict(codex='a', claude='b'))))
        self.assertEqual(m._says('chats:x:c', dict(title='', messages=[])), [])  # nothing said, nothing to lose

    def test_groups_split_another_way_are_kept(self):
        def both(sections, tags): self.b.save(lambda d: (d['settings'].update(sections=sections), self.b.item('knowledge', 'k').update(tags=tags))); self.from_older()
        both(['團隊', '研究、工作', '生活'], ['甲、乙', '丙']); both(['團隊', '研究', '工作', '生活'], ['甲', '乙', '丙']); self.assertEqual(self.a.item('knowledge', 'k')['tags'], ['甲', '乙', '丙'])
        kept = [x['content'] for name in self.olders(self.a) for b in self.a.m.backup_read(self.a.m.backup_path(self.a.store, name))['bots'] if b['id'] == self.a.m.OLDER_BOT for c in b['chats'] for x in c.get('messages') or b['messages']]
        self.assertTrue(any('"研究、工作"、"生活"' in x for x in kept)); self.assertTrue(any('"甲、乙"、"丙"' in x for x in kept))


if __name__ == '__main__': unittest.main()
