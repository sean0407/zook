# -*- coding: utf-8 -*-
"""以這台為準: after a backup was put back, switching syncing on again can keep what was put back instead of the folder's newer versions.
What only another Mac has stays, a conversation that differs is kept as a copy, and it is offered only after a restore."""
import errno, tempfile, unittest
from pathlib import Path
from unittest import mock

from sync_keep_test import Mac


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
        self.assertEqual((self.safeties(self.a), self.safeties(self.b)), (before[0] + 1, before[1] + 1))  # each Mac kept what it had, once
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


if __name__ == '__main__': unittest.main()
