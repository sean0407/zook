# -*- coding: utf-8 -*-
"""多台 Mac 同步 never takes "not here" for "deleted", never remembers more than what is saved, and says so when something stays behind.
Each Mac is its own copy of the backend (its own module); they share one temporary folder, as Macs share iCloud Drive."""
import copy, errno, importlib.util, json, os, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
os.environ['ZOOK_CLI_DIRS'] = ''


class Clock:
    """The time module as one Mac sees it: its clock may be ahead."""
    ahead = 0
    def __getattr__(self, name): return getattr(time, name)
    def time(self): return time.time() + self.ahead


class Mac:
    def __init__(self, root, name, folder):
        self.root, self.name, self.folder, self.app, self.clock = root, name, folder, None, Clock(); self.open()

    def open(self):
        """Start Zook on this Mac's data: also after a crash, from only what is on disk."""
        if self.app: self.app.server_close()
        spec = importlib.util.spec_from_file_location('zook_keep_' + self.name, ROOT / 'backend/server.py')
        self.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.m)
        self.store = self.m.Store(self.root / self.name)
        self.app = self.m.App(('127.0.0.1', 0), self.store, str(self.root), 'token-' + self.name)
        self.m.time = self.clock; self.log = []
        self.m.log_activity = lambda store, kind, text, by='', **k: self.log.append(text)

    def route(self, method, **body):
        handler = type('H', (), dict(device=None, command=method, server=self.app, body=lambda h: body, respond=lambda h, code, data: data, error=lambda h, code, text: (code, text)))()
        return self.m.sync_route(handler, self.store, ['api', 'sync'], '/api/sync')

    def join(self, how='merge'): return self.route('POST', folder=str(self.folder), join=how)
    def leave(self): return self.route('DELETE')
    def sync(self): time.sleep(0.002); return self.m.sync_pass(self.app)
    def error(self): return self.m.sync_view(self.store)['lastError']

    def save(self, change):
        with self.store.lock: out = change(self.store.data); self.store.save()
        time.sleep(0.002); return out

    def new_bot(self, bot_id, texts=('一', '二')):
        def add(data):
            bot = dict(id=bot_id, name='Bot ' + bot_id, provider='codex', model='', section='團隊', pinned=False, isAdmin=False, instructions='', persona='', chatId=bot_id + '-c',
                       chats=[dict(id=bot_id + '-c', title='對話', createdAt='2026-01-01T00:00:00+00:00', updatedAt='2026-01-01T00:00:00+00:00')], messages=[])
            data['bots'].append(bot)
            for text in texts: self.say(bot, text)
        self.save(add)

    @staticmethod
    def say(bot, text, **more):
        n = len(bot['messages']); bot['messages'].append(dict(id='%s-%s-%d' % (bot['id'], abs(hash(text)) % 10 ** 8, n), role='assistant' if n % 2 else 'user', content=text, **more))

    def bot(self, bot_id): return self.store.find('bots', bot_id)
    def add(self, bot_id, text): self.save(lambda d: self.say(self.bot(bot_id), text))
    def drop(self, bot_id):
        def gone(data): bot = self.bot(bot_id); self.m.trash_bot(self.store, bot); data['bots'].remove(bot)
        self.save(gone)

    def said(self, bot_id):
        """Every conversation of a Bot, as the texts in it; None when the Bot is not here."""
        bot = self.bot(bot_id)
        return None if bot is None else [[x['content'] for x in (bot['messages'] if c['id'] == bot['chatId'] else c.get('messages') or [])] for c in bot['chats']]

    def item(self, kind, item_id): return next((x for x in self.store.data.get(kind) or [] if x['id'] == item_id), None)
    def file(self): return self.folder / ('zook-sync-%s.json' % self.store.data['sync']['deviceId'])


class Case(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root = Path(self.temp.name).resolve()
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1', 'ZOOK_SKIP_UPDATE_CHECK': '1', 'ZOOK_SHELL_ENV': '0', 'ZOOK_SECRETS_DIR': str(self.root / 'secrets')}); env.start(); self.addCleanup(env.stop)
        self.folder = self.root / 'cloud'; self.folder.mkdir()
        self.a, self.b = self.mac('a'), self.mac('b')

    def mac(self, name):
        mac = Mac(self.root, name, self.folder); self.addCleanup(lambda: mac.app.server_close()); return mac

    def together(self, *bots, **more):
        for bot_id in bots: self.a.new_bot(bot_id, **more)
        self.a.join(); self.b.join('replace'); self.rounds()

    def rounds(self, n=2):
        for _ in range(n): self.a.sync(); self.b.sync()

    def both(self, look): return look(self.a), look(self.b)


class SavedFirstTest(Case):
    """What this Mac remembers of a round is written only after the data of that round."""
    def test_a_round_cut_short_is_done_again(self):
        self.together('x')
        self.a.new_bot('late'); self.a.save(lambda d: d['memories'].append(dict(id='m1', content='記得這個', botId='', createdBy='', createdAt=''))); self.a.sync()
        with mock.patch.object(self.b.store, 'save_main', side_effect=KeyboardInterrupt):  # the process ends right there
            with self.assertRaises(KeyboardInterrupt): self.b.sync()
        self.b.open(); self.rounds(3)
        for mac in (self.a, self.b): self.assertEqual(mac.said('late'), [['一', '二']]); self.assertTrue(mac.item('memories', 'm1'))

    def cut_after_saving(self, mac):
        """The process ends with the data of a round saved, before the round is over."""
        real = mac.store.save
        def save(*args, **kw): real(*args, **kw); raise KeyboardInterrupt
        with mock.patch.object(mac.store, 'save', save), self.assertRaises(KeyboardInterrupt): mac.sync()

    def test_a_round_cut_short_after_saving_never_puts_an_older_version_back(self):
        self.a.save(lambda d: d['knowledge'].append(dict(id='k1', title='地址', content='一', botId='', tags=[], createdAt='', updatedAt=''))); self.together('x')
        write = lambda mac, text: mac.save(lambda d: mac.item('knowledge', 'k1').update(content=text))
        write(self.a, '二'); self.a.sync(); self.cut_after_saving(self.b)
        write(self.a, '三'); self.a.sync(); self.b.open(); self.assertEqual(self.b.item('knowledge', 'k1')['content'], '二'); self.b.sync(); self.rounds()
        self.assertEqual(self.both(lambda m: m.item('knowledge', 'k1')['content']), ('三', '三'))

    def cut_before_saving(self, mac):
        """The process ends in a round just before its data is saved."""
        with mock.patch.object(mac.store, 'save_chats', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt): mac.sync()

    def test_two_rounds_cut_short_in_a_row_never_put_an_older_version_back(self):
        self.a.save(lambda d: d['knowledge'].append(dict(id='k1', title='地址', content='一', botId='', tags=[], createdAt='', updatedAt=''))); self.together('x')
        write = lambda text: self.a.save(lambda d: self.a.item('knowledge', 'k1').update(content=text))
        write('二'); self.a.sync(); self.cut_after_saving(self.b); self.b.open()
        write('三'); self.a.sync(); self.cut_before_saving(self.b); self.b.open(); self.assertEqual(self.b.item('knowledge', 'k1')['content'], '二')
        self.b.sync(); self.rounds(); self.assertEqual(self.both(lambda m: m.item('knowledge', 'k1')['content']), ('三', '三'))

    def test_a_round_whose_marks_could_not_be_saved_is_finished_before_the_next(self):
        self.a.save(lambda d: d['knowledge'].append(dict(id='k1', title='地址', content='一', botId='', tags=[], createdAt='', updatedAt=''))); self.together('x')
        write = lambda text: self.a.save(lambda d: self.a.item('knowledge', 'k1').update(content=text))
        write('二'); self.a.sync(); real = self.b.m.sync_marks_save
        def fail(store, marks=None):
            if marks is None: raise OSError(errno.ENOSPC, 'full')
            real(store, marks)
        with mock.patch.object(self.b.m, 'sync_marks_save', fail): self.assertTrue(self.b.sync()['error'])  # the data is saved, what is remembered of it is not
        write('三'); self.a.sync()
        def cut(*args, **kw):  # the process ends as the data of the version after that is about to be saved
            if self.b.item('knowledge', 'k1')['content'] == '三': raise KeyboardInterrupt
            return chats(*args, **kw)
        chats = self.b.store.save_chats
        with mock.patch.object(self.b.store, 'save_chats', cut), self.assertRaises(KeyboardInterrupt): self.b.sync()
        self.b.open(); self.assertEqual(self.b.item('knowledge', 'k1')['content'], '二'); self.b.sync(); self.rounds()
        self.assertEqual(self.both(lambda m: m.item('knowledge', 'k1')['content']), ('三', '三'))

    def test_a_deletion_cut_short_after_saving_keeps_its_time(self):
        self.together('x'); c = self.mac('c'); c.join('replace'); c.sync()
        self.a.drop('x'); self.a.sync(); self.cut_after_saving(self.b)
        c.save(lambda d: c.bot('x').update(pinned=True)); c.sync(); self.b.open(); self.assertIsNone(self.b.said('x')); self.b.sync(); c.sync(); self.rounds()
        for mac in (self.a, self.b, c): self.assertEqual(mac.said('x'), [['一', '二']])  # changed on c after the deletion: it stays

    def test_a_full_disk_sends_nothing_says_so_and_goes_on_later(self):
        self.together('x'); self.a.new_bot('late'); self.a.sync()
        before = self.b.file().read_bytes()
        with mock.patch.object(self.b.store, 'save_main', side_effect=OSError(errno.ENOSPC, 'full')): out = self.b.sync()
        self.assertIn('存', out['error']); self.assertEqual(self.b.error(), out['error']); self.assertEqual(self.b.file().read_bytes(), before)
        self.b.sync(); self.assertEqual(self.b.error(), ''); self.assertNotEqual(self.b.file().read_bytes(), before)
        self.b.open(); self.rounds()
        self.assertEqual(self.both(lambda x: x.said('late')), ([['一', '二']],) * 2)

    def test_something_made_here_that_was_never_saved_is_not_a_deletion(self):
        self.together('x')
        with self.b.store.lock: self.b.store.data['memories'].append(dict(id='m2', content='只在記憶體', botId='', createdBy='', createdAt=''))
        self.b.sync(); self.b.open()
        self.assertTrue(self.b.item('memories', 'm2'))  # the round saved it before remembering it

    def test_a_conversation_of_the_same_length_is_saved_right_after_zook_starts(self):
        self.together('x')
        with mock.patch.object(self.a.clock, 'monotonic', lambda: 5.0, create=True):  # macOS counts from when the program started
            self.a.store._chat_swept = 0; self.b.save(lambda d: self.b.bot('x')['messages'][1].update(content='改寫過')); self.rounds()
        self.a.open(); self.assertEqual(self.a.said('x'), [['一', '改寫過']])

    def test_a_conversation_file_that_cannot_be_written(self):
        for restart in (True, False):
            with self.subTest(restart=restart):
                x = 'x%d' % restart; self.together(x); self.a.add(x, '三'); self.a.sync()
                real = self.b.store._chat_write
                def fail(key, rel, messages, root=None):
                    if key[0] == x and len(messages) == 3: raise OSError(errno.ENOSPC, 'full')
                    return real(key, rel, messages, root)
                with mock.patch.object(self.b.store, '_chat_write', fail):
                    out = self.b.sync(); self.assertIn('存', out['error'])
                    if restart: self.b.store.save()  # Zook closing
                if restart: self.b.open()
                self.rounds(3)
                self.assertEqual(self.both(lambda m: m.said(x)), ([['一', '二', '三']],) * 2)  # nothing lost, and no copy made of it
                self.a.leave(); self.b.leave()


class NotDeletedTest(Case):
    """Something that is still here but not shared this time is never reported as deleted, nor replaced."""
    def test_a_conversation_over_the_limit_stays_and_is_named(self):
        self.together('n', 'w')
        self.b.save(lambda d: [self.b.say(self.b.bot('n'), 't%d' % i) for i in range(4999)]); self.b.add('w', '長' * 400001)
        self.a.add('n', 'A 又寫了'); self.rounds(3)
        self.assertEqual(self.a.said('n'), [['一', '二', 'A 又寫了']]); self.assertEqual(self.a.said('w'), [['一', '二']])
        self.assertEqual([len(self.b.said(x)[0]) for x in 'nw'], [5001, 3])
        self.assertIn('太長', self.b.error()); self.assertIn('對話', self.b.error())

    def test_a_note_being_read_again_and_a_bot_being_set_up(self):
        self.a.save(lambda d: d['knowledge'].append(dict(id='k1', title='檔案', content='內容', botId='', tags=[], createdAt='', updatedAt=''))); self.together('x')
        self.b.save(lambda d: (self.b.item('knowledge', 'k1').update(status='reading'), self.b.bot('x').update(preparing=True))); self.rounds()
        self.assertTrue(self.a.item('knowledge', 'k1')); self.assertEqual(self.a.said('x'), [['一', '二']])

    def test_a_conversation_whose_file_was_lost_comes_back_from_the_other_mac(self):
        self.together('x')
        with self.b.store.lock: self.b.bot('x')['messages'] = []
        self.rounds(); self.assertEqual(self.both(lambda m: m.said('x')), ([['一', '二']],) * 2)

    def test_deleting_one_conversation_still_travels(self):
        self.together('x')
        self.a.save(lambda d: self.a.bot('x')['chats'].append(dict(id='second', title='第二個', createdAt='', updatedAt='', messages=[dict(id='s1', role='user', content='二號')]))); self.rounds()
        self.assertEqual(self.b.said('x'), [['一', '二'], ['二號']])
        self.a.save(lambda d: self.a.bot('x')['chats'].pop()); self.rounds()
        self.assertEqual(self.b.said('x'), [['一', '二']])


    def test_what_was_written_while_the_folder_was_away_survives_a_later_deletion(self):
        self.a.save(lambda d: d['knowledge'].append(dict(id='k1', title='地址', content='一', botId='', tags=[], createdAt='', updatedAt=''))); self.together('x')
        self.a.save(lambda d: self.a.bot('x')['chats'].append(dict(id='second', title='第二個', createdAt='', updatedAt='', messages=[dict(id='s1', role='user', content='二號')]))); self.rounds()
        away = self.root / 'away'; self.folder.rename(away)
        self.b.save(lambda d: (self.b.bot('x')['chats'][1]['messages'].append(dict(id='s2', role='user', content='還沒送出')), self.b.item('knowledge', 'k1').update(content='二'))); self.assertTrue(self.b.sync()['error'])
        away.rename(self.folder); self.a.save(lambda d: (self.a.bot('x')['chats'].pop(), d['knowledge'].clear())); self.a.sync(); self.b.sync(); self.rounds()
        for mac in (self.a, self.b): self.assertEqual((mac.said('x'), mac.item('knowledge', 'k1')['content']), ([['一', '二'], ['二號', '還沒送出']], '二'))
        self.a.save(lambda d: self.a.bot('x')['chats'].pop()); self.rounds(); self.assertEqual(self.b.said('x'), [['一', '二']])  # seen there by now: deleted


    def test_what_was_written_while_the_folder_was_away_survives_a_deletion_that_arrives_a_round_later(self):
        for restart in (False, True):
            with self.subTest(restart=restart):
                x, k = 'x%d' % restart, 'k%d' % restart
                self.a.save(lambda d: d['knowledge'].append(dict(id=k, title='地址', content='一', botId='', tags=[], createdAt='', updatedAt=''))); self.together(x)
                self.a.save(lambda d: self.a.bot(x)['chats'].append(dict(id='second', title='第二個', createdAt='', updatedAt='', messages=[dict(id='s1', role='user', content='二號')]))); self.rounds()
                away = self.root / 'away'; self.folder.rename(away)
                self.b.save(lambda d: (self.b.bot(x)['chats'][1]['messages'].append(dict(id='s2', role='user', content='還沒送出')), self.b.item('knowledge', k).update(content='二'))); self.assertTrue(self.b.sync()['error'])
                if restart: self.b.open()
                away.rename(self.folder); self.a.save(lambda d: (self.a.bot(x)['chats'].pop(), d['knowledge'].remove(self.a.item('knowledge', k))))
                before = self.a.file().read_bytes(); self.a.sync(); after = self.a.file().read_bytes()
                self.a.file().write_bytes(before); self.b.sync(); self.a.file().write_bytes(after); self.b.sync(); self.rounds()
                for mac in (self.a, self.b): self.assertEqual((mac.said(x), mac.item('knowledge', k)['content']), ([['一', '二'], ['二號', '還沒送出']], '二'))
                self.a.leave(); self.b.leave()

    def test_what_waits_for_a_busy_bot_still_counts_as_not_sent(self):
        self.together('x'); self.b.save(lambda d: self.b.bot('x')['chats'].append(dict(id='second', title='第二個', createdAt='', updatedAt='', messages=[dict(id='s1', role='user', content='二號')]))); self.rounds()
        away = self.root / 'away'; self.folder.rename(away); self.b.save(lambda d: self.b.bot('x')['chats'][1]['messages'].append(dict(id='s2', role='user', content='還沒送出'))); self.b.sync(); away.rename(self.folder)
        with mock.patch.object(self.b.m, '_busy_bots', return_value={'x'}): self.b.add('x', '先送這個'); self.b.save(lambda d: d['settings'].update(rules='改')); self.b.sync()
        stamp = self.b.m.sync_marks(self.b.store)['stamps']['chats:x:second']; self.assertEqual(stamp[2], self.b.m.SYNC_UNSENT)
        self.b.sync(); self.assertGreater(stamp[2], self.b.m.SYNC_UNSENT); self.rounds(); self.assertIn(['二號', '還沒送出'], self.a.said('x'))

    def test_a_deletion_takes_only_the_version_that_was_deleted(self):
        self.a.save(lambda d: d['knowledge'].append(dict(id='k1', title='地址', content='一', botId='', tags=[], createdAt='', updatedAt=''))); self.together('x')
        self.a.save(lambda d: self.a.bot('x')['chats'].append(dict(id='second', title='第二個', createdAt='', updatedAt='', messages=[dict(id='s1', role='user', content='二號')]))); self.rounds()
        self.b.save(lambda d: (self.b.bot('x')['chats'][1]['messages'].append(dict(id='s2', role='user', content='B 又寫了')), self.b.item('knowledge', 'k1').update(content='二'))); self.b.sync()
        self.a.save(lambda d: (self.a.bot('x')['chats'].pop(), d['knowledge'].clear()))
        with mock.patch.object(self.a.m, 'sync_read_others', return_value=[]): self.a.sync()  # B's file has not arrived yet
        self.b.sync(); self.rounds()
        for mac in (self.a, self.b): self.assertEqual((mac.said('x'), mac.item('knowledge', 'k1')['content']), ([['一', '二'], ['二號', 'B 又寫了']], '二'))
        self.a.save(lambda d: (self.a.bot('x')['chats'].pop(), d['knowledge'].clear())); self.rounds()
        for mac in (self.a, self.b): self.assertEqual((mac.said('x'), mac.item('knowledge', 'k1')), ([['一', '二']], None))  # seen by now: deleted

    def test_what_could_not_be_written_to_the_folder_survives_a_deletion_too(self):
        self.a.save(lambda d: d['knowledge'].append(dict(id='k1', title='地址', content='一', botId='', tags=[], createdAt='', updatedAt=''))); self.together('x')
        self.b.save(lambda d: self.b.item('knowledge', 'k1').update(content='二'))
        with mock.patch.object(self.b.m.json, 'dump', side_effect=lambda value, f, real=json.dump, **k: real(value, f, **k) if 'format' not in value else (_ for _ in ()).throw(OSError(errno.EROFS, 'read-only'))): self.assertIn('寫不進', self.b.sync()['error'])
        self.a.save(lambda d: d['knowledge'].clear()); before = self.a.file().read_bytes(); self.a.sync(); after = self.a.file().read_bytes()
        self.b.open(); self.a.file().write_bytes(before); self.b.sync(); self.a.file().write_bytes(after); self.rounds()
        self.assertEqual([(m.item('knowledge', 'k1') or {}).get('content') for m in (self.a, self.b)], ['二', '二'])

    def test_this_macs_own_file_is_read_with_the_same_checks(self):
        self.together('x'); own = self.b.store.data['sync']['deviceId']; sent = lambda: self.b.m.sync_sent(str(self.folder), own)[1]
        self.assertIn('bots:x', sent())
        with mock.patch.object(self.b.m, 'MAX_SYNC_FILE', 10): self.assertEqual(sent(), {})
        path = self.b.file(); path.rename(self.root / 'elsewhere.json'); path.symlink_to(self.root / 'elsewhere.json'); self.assertEqual(sent(), {})


class DeletedBotTest(Case):
    def test_a_bot_that_stays_keeps_its_conversations(self):
        self.together('x')
        self.a.drop('x'); self.a.sync(); self.b.save(lambda d: self.b.bot('x').update(pinned=True)); self.b.sync(); self.rounds(3)
        self.assertEqual(self.both(lambda m: m.said('x')), ([['一', '二']],) * 2); self.assertTrue(self.a.bot('x')['pinned'])

    def test_what_was_only_in_the_deleted_one_is_kept_too(self):
        self.together('x')
        self.a.add('x', 'A 刪除前才寫的'); self.a.drop('x'); self.a.sync()
        self.b.save(lambda d: self.b.bot('x').update(pinned=True)); self.b.add('x', 'B 寫的'); self.rounds(3)
        for mac in (self.a, self.b): self.assertEqual(sorted(mac.said('x')), sorted([['一', '二', 'A 刪除前才寫的'], ['一', '二', 'B 寫的']]))

    def test_what_was_written_here_before_the_deletion_arrived_comes_back_with_the_bot(self):
        self.together('x'); c = self.mac('c'); c.join('replace'); c.sync()
        self.b.drop('x'); self.b.sync(); self.a.add('x', '還沒同步'); self.a.sync(); self.a.sync(); self.assertIsNone(self.a.said('x'))
        c.save(lambda d: c.bot('x').update(pinned=True)); c.sync(); self.rounds(3)
        self.assertIn(['一', '二', '還沒同步'], self.a.said('x'))

    def test_what_was_written_here_is_kept_when_the_bot_comes_back_and_a_third_mac_wrote_too(self):
        self.together('x'); c = self.mac('c'); c.join('replace'); c.sync(); self.rounds()
        self.a.add('x', 'A 寫的'); self.rounds(1); self.a.drop('x'); self.a.sync()
        self.b.save(lambda d: self.b.bot('x').update(pinned=True)); self.b.sync(); self.a.sync(); c.add('x', 'C 寫的')
        with mock.patch.object(c.m, 'sync_read_others', return_value=[]): c.sync()  # the others' files have not arrived yet
        for _ in range(3): self.rounds(1); c.sync()
        for mac in (self.a, self.b, c): self.assertEqual(sorted(mac.said('x')), sorted([['一', '二', 'A 寫的'], ['一', '二', 'C 寫的']]))

    def test_joining_again_after_deleting_the_bot_here(self):
        self.together('x'); self.a.leave(); self.a.add('x', '停止後寫的'); self.a.drop('x'); self.a.join(); self.rounds(3)
        for mac in (self.a, self.b): self.assertIn(['一', '二', '停止後寫的'], mac.said('x'))  # the Bot is back from the folder: so is what was only here
        self.a.leave(); self.b.leave(); self.a.add('x', '全部停止後寫的'); self.a.drop('x'); self.a.join(); self.a.sync(); self.b.join(); self.rounds(3)
        self.assertIn('全部停止後寫的', str(self.a.said('x')))  # the same when the others join after this Mac
        self.a.add('x', '只在 A'); self.a.join('replace'); self.rounds(3)
        self.assertNotIn('只在 A', str(self.a.said('x')))  # 取代 takes only what the folder has

    def test_joining_with_merge_after_an_earlier_replace(self):
        self.together('x'); self.b.leave(); self.b.join('replace'); self.rounds()
        self.b.leave(); self.b.add('x', '停止後寫的'); self.b.drop('x'); self.b.join(); self.rounds(3)
        for mac in (self.a, self.b): self.assertIn(['一', '二', '停止後寫的'], mac.said('x'))

    def test_an_older_zook_that_emptied_it_gets_the_conversations_back(self):
        self.together('x'); self.a.drop('x'); self.a.sync()
        data = json.loads(self.b.file().read_text()); gone = json.loads(self.a.file().read_text())['tombs']
        data['items'] = {k: v for k, v in data['items'].items() if not k.startswith('chats:x:')}
        data['items']['bots:x']['t'] = gone['bots:x'] + 1; data['items']['bots:x']['v']['pinned'] = True; data['tombs'] = {k: t for k, t in gone.items() if k.startswith('chats:')}
        (self.folder / 'zook-sync-00000000000000ff.json').write_text(json.dumps(data)); self.b.file().unlink(); time.sleep(1.1); self.a.sync()
        self.assertEqual(self.a.said('x'), [['一', '二']]); self.assertTrue(any(k.startswith('chats:x:') for k in json.loads(self.a.file().read_text())['items']))

    def test_a_bot_deleted_on_both_or_untouched_goes_to_the_trash_whole(self):
        self.together('x'); self.a.drop('x'); self.rounds(3)
        for mac in (self.a, self.b):
            self.assertIsNone(mac.said('x')); self.assertEqual([len(b['messages']) for b in mac.store.data['deletedBots'] if b['id'] == 'x'], [2])

    def test_an_old_file_of_a_retired_mac_brings_nothing_back(self):
        self.together('x'); self.a.drop('x'); self.a.sync(); self.assertIsNone(self.a.said('x'))
        self.a.clock.ahead = 181 * 86400; self.a.sync(); self.a.sync(); self.assertIsNone(self.a.said('x'))
        self.b.file().unlink(); self.a.sync(); self.assertEqual(json.loads(self.a.file().read_text())['tombs'], {})  # nobody lists it any more: forgotten


class MemoryTest(Case):
    def test_a_memory_of_a_deleted_bot_never_becomes_everyones(self):
        note = lambda i: dict(id=i, content='只給 X ' + i, botId='x', createdBy='x', createdAt='')
        self.a.save(lambda d: d['memories'].append(note('m1'))); self.together('x')
        self.a.drop('x'); self.a.sync(); self.b.save(lambda d: d['memories'].append(note('m2'))); self.rounds()
        c = self.mac('c'); c.join(); c.sync(); self.rounds()
        for mac in (self.a, self.b, c): self.assertEqual({x['id']: x['botId'] for x in mac.store.data['memories']}, {'m1': 'x', 'm2': 'x'})

    def test_where_a_memory_came_from_travels(self):
        self.together('x')
        self.a.save(lambda d: d['memories'].extend([dict(id='m1', content='排程記下的', botId='x', createdBy='x', createdAt='', origin='schedule'), dict(id='m2', content='怪來源', botId='x', createdBy='x', createdAt='', origin='別的')])); self.rounds()
        self.assertEqual((self.b.item('memories', 'm1')['origin'], self.b.item('memories', 'm2').get('origin')), ('schedule', None))


    def test_the_first_round_after_an_update_does_not_undo_a_deletion(self):
        def updated(mac, on): mac.m.SYNC_ORIGINS = ('schedule',) if on else ()  # an older Zook did not send where a memory came from
        for mac in (self.a, self.b): updated(mac, False)
        self.together('x'); self.b.save(lambda d: d['memories'].extend(dict(id=i, content=i, botId='x', createdBy='x', createdAt='', origin='schedule') for i in ('m1', 'm2'))); self.rounds()
        self.a.save(lambda d: d['memories'].remove(self.a.item('memories', 'm1'))); self.a.sync()
        for mac in (self.a, self.b): updated(mac, True)
        self.b.sync(); self.rounds()
        self.assertEqual(self.both(lambda m: m.item('memories', 'm1')), (None, None))
        self.assertEqual(self.both(lambda m: m.item('memories', 'm2').get('origin')), ('schedule',) * 2)  # and it still arrives


class ConversationTest(Case):
    def test_the_next_reply_starts_from_the_conversation_as_it_is_now(self):
        self.together('x')
        def native(data): self.a.bot('x')['chats'][0]['native'] = dict(provider='codex', session='S-old')
        self.a.save(native); self.b.save(lambda d: self.b.bot('x')['chats'][0].update(title='改名')); self.rounds()
        self.assertEqual(self.a.bot('x')['chats'][0]['title'], '改名'); self.assertIn('native', self.a.bot('x')['chats'][0])  # nothing new was said
        self.b.add('x', 'B 說的'); self.rounds()
        self.assertEqual(self.a.said('x'), [['一', '二', 'B 說的']]); self.assertNotIn('native', self.a.bot('x')['chats'][0])

    def test_what_only_this_mac_has_of_a_message_stays(self):
        extra = dict(versions=[dict(id='v', role='assistant', content='第一版')], who='Claude', options=['好'], missingFiles=['a.pdf'])
        self.together('x'); self.a.save(lambda d: self.a.bot('x')['messages'][1].update(copy.deepcopy(extra)))
        self.b.add('x', 'B 說的'); self.rounds()
        got = self.a.bot('x')['messages']; self.assertEqual(len(got), 3); self.assertEqual({k: got[1].get(k) for k in extra}, extra)
        self.b.save(lambda d: self.b.bot('x')['messages'][1].update(content='改寫過')); self.rounds()
        now = self.a.bot('x')['messages'][1]; self.assertEqual((now['content'], now['versions']), ('改寫過', extra['versions']))  # the same reply carried on elsewhere: the answers before it stay to be read
        for k in ('who', 'options', 'missingFiles'): self.assertNotIn(k, now)  # these were about the words it had

    def test_an_answer_with_words_added_midway_is_kept_too(self):
        self.together('x')
        added = dict(id='mid', role='user', content='補充', status='completed', interjected=True)
        self.a.save(lambda d: self.a.bot('x')['messages'].extend([dict(id='q1', role='user', content='問', status='completed'), copy.deepcopy(added), dict(id='a1', role='assistant', content='先前的', status='completed')])); self.rounds()
        def redo(data): self.b.bot('x')['messages'][-3:] = [dict(id='q2', role='user', content='問', status='completed'), copy.deepcopy(added), dict(id='a2', role='assistant', content='後來的', status='completed')]
        self.b.save(redo); self.rounds()
        last = self.a.bot('x')['messages'][-1]; self.assertEqual((last['id'], [v['content'] for v in last['versions']]), ('a2', ['先前的']))

    def test_the_copy_kept_of_this_macs_version_is_whole(self):
        self.together('x'); self.a.save(lambda d: self.a.bot('x')['messages'][1].update(versions=[dict(id='v', content='第一版')]))
        self.a.add('x', 'A 說的'); self.a.sync(); self.b.add('x', 'B 說的')
        with mock.patch.object(self.b.m, 'sync_read_others', return_value=[]): self.b.sync()
        self.a.sync(); kept = next(c for c in self.a.bot('x')['chats'] if '這台 Mac 的版本' in c['title'])
        self.assertEqual([len(kept['messages']), len(kept['messages'][1]['versions'])], [3, 1])


class SettingsTest(Case):
    sections = staticmethod(lambda mac: mac.store.data['settings']['sections'])

    def test_a_deleted_section_stays_deleted_unless_a_bot_here_is_in_it(self):
        self.a.save(lambda d: d['settings'].update(sections=['團隊', '空的', '有人'])); self.together('x')
        self.assertIn('空的', self.sections(self.b))
        with self.b.store.lock: self.b.store.data['bots'].append(dict(self.b.bot('x'), id='y', name='y', section='有人', preparing=True, chats=[], messages=[])); self.b.store.save()
        self.a.save(lambda d: d['settings'].update(sections=['團隊'])); self.rounds(3)
        for mac in (self.a, self.b): self.assertNotIn('空的', self.sections(mac))
        self.assertIn('有人', self.sections(self.b))

    def test_sections_made_on_two_macs_at_the_same_time_both_stay(self):
        self.together('x'); c = self.mac('c'); c.join('replace'); self.rounds(); c.sync()
        self.a.save(lambda d: d['settings'].update(sections=['團隊', '甲'])); self.a.sync(); c.sync()
        self.b.save(lambda d: d['settings'].update(sections=['團隊', '乙']))
        with mock.patch.object(self.b.m, 'sync_read_others', return_value=[]): self.b.sync()  # A's file has not arrived yet
        self.rounds()
        for mac in (self.a, self.b): self.assertEqual(sorted(self.sections(mac)), sorted(['團隊', '甲', '乙']))
        self.b.save(lambda d: d['settings'].update(sections=['團隊', '乙'])); self.rounds(); c.sync(); self.rounds()
        for mac in (self.a, self.b, c): self.assertEqual(sorted(self.sections(mac)), sorted(['團隊', '乙']))  # c still had the list from before

    def test_a_section_made_again_after_it_was_deleted_stays(self):
        self.a.save(lambda d: d['settings'].update(sections=['團隊', '甲'])); self.together('x'); c = self.mac('c'); c.join('replace'); self.rounds(); c.sync()
        put = lambda mac, *names: mac.save(lambda d: d['settings'].update(sections=['團隊', *names]))
        put(self.a); self.rounds(); c.sync(); self.assertEqual(self.sections(self.b), ['團隊'])
        for turn in range(2):  # the second time B has made and deleted the same list itself
            put(self.a, '甲'); self.a.sync()
            with mock.patch.object(self.b.m, 'sync_read_others', return_value=[]):  # A's file has not arrived yet
                if turn: put(self.b, '甲'); self.b.sync(); put(self.b); self.b.sync()
                put(self.b, '乙'); self.b.sync()
            self.rounds(); c.sync(); self.rounds()
            for mac in (self.a, self.b, c): self.assertEqual(sorted(self.sections(mac)), sorted(['團隊', '甲', '乙']))
            put(self.b); self.rounds(); c.sync(); self.rounds()
            for mac in (self.a, self.b, c): self.assertEqual(self.sections(mac), ['團隊'])  # everyone had seen them by now: deleted

    def test_a_section_stays_when_two_other_lists_arrive_in_one_round(self):
        self.together('x'); c = self.mac('c'); c.join('replace'); self.rounds(); c.sync(); put = lambda mac, *names: mac.save(lambda d: d['settings'].update(sections=['團隊', *names]))
        real = c.m.sync_read_others; order = lambda *args: sorted(real(*args), key=lambda o: o[1]['settings:shared']['t'])  # the older one first
        put(c, '丙'); c.sync(); c.file().unlink()  # on its way
        put(self.a, '甲'); self.a.sync(); self.b.sync(); put(self.b, '甲', '乙'); self.b.sync()
        with mock.patch.object(c.m, 'sync_read_others', order): c.sync()
        c.sync(); self.rounds(); c.sync(); self.rounds()
        for mac in (self.a, self.b, c): self.assertTrue({'甲', '乙', '丙'} <= set(self.sections(mac)), self.sections(mac))

    def test_joining_keeps_the_sections_of_both(self):
        self.a.save(lambda d: d['settings'].update(sections=['團隊', '甲'])); self.b.save(lambda d: d['settings'].update(sections=['團隊', '乙']))
        self.a.join(); self.b.join(); self.rounds()
        for mac in (self.a, self.b): self.assertEqual(sorted(self.sections(mac)), sorted(['團隊', '甲', '乙']))


class NewerWinsTest(Case):
    def set(self, mac, text): mac.save(lambda d: mac.bot('x').update(instructions=text))
    def get(self, mac): return mac.bot('x')['instructions']

    def test_a_change_made_while_the_folder_was_away_has_its_own_time(self):
        self.together('x'); away = self.root / 'away'
        self.folder.rename(away); self.set(self.b, '先改'); self.assertTrue(self.b.sync()['error']); self.b.open(); self.b.sync()
        away.rename(self.folder); self.set(self.a, '後改'); self.a.sync(); self.rounds()
        self.assertEqual(self.both(self.get), ('後改', '後改'))
        self.folder.rename(away); self.set(self.b, '只有 B 改'); self.b.sync(); away.rename(self.folder); self.rounds()
        self.assertEqual(self.both(self.get), ('只有 B 改',) * 2)

    def offline(self, mac, change, how):
        """A change made on this Mac, noted in a round that cannot send it: the folder is away, or cannot be written to. Then it can again."""
        dump = json.dump
        def no(value, f, **k):
            if 'format' in value: raise OSError(errno.EROFS, 'read-only')
            return dump(value, f, **k)
        mac.save(change); away = self.root / 'away'
        if how == 'away': self.folder.rename(away); self.assertTrue(mac.sync()['error']); away.rename(self.folder)
        else:
            with mock.patch.object(mac.m.json, 'dump', no): self.assertIn('寫不進', mac.sync()['error'])

    def test_a_change_sent_late_is_no_newer_than_when_it_was_made(self):
        self.a.save(lambda d: d['knowledge'].append(dict(id='k1', title='地址', content='一', botId='', tags=[], createdAt='', updatedAt=''))); self.together('x')
        note = lambda mac, text: lambda d: (mac.item('knowledge', 'k1').update(content=text), mac.bot('x').update(instructions=text))
        for how in ('read-only', 'away'):
            for restart in (False, True):
                with self.subTest(how=how, restart=restart):
                    last = 'A 後改 %s %s' % (how, restart); self.offline(self.b, note(self.b, 'B 先改 %s %s' % (how, restart)), how); before = self.a.file().read_bytes()
                    if restart: self.b.open()
                    self.a.save(note(self.a, last)); self.a.sync(); after = self.a.file().read_bytes()
                    self.a.file().write_bytes(before); self.b.sync(); self.a.file().write_bytes(after); self.rounds()
                    self.assertEqual(self.both(lambda m: (m.item('knowledge', 'k1')['content'], self.get(m))), ((last,) * 2,) * 2)

    def test_what_was_sent_late_and_then_seen_can_be_deleted(self):
        for how in ('read-only', 'away'):
            for restart in (False, True):
                with self.subTest(how=how, restart=restart):
                    x, k = 'x%s%d' % (how[0], restart), 'k%s%d' % (how[0], restart)
                    self.a.save(lambda d: d['knowledge'].append(dict(id=k, title='地址', content='一', botId='', tags=[], createdAt='', updatedAt=''))); self.together(x)
                    self.a.save(lambda d: self.a.bot(x)['chats'].append(dict(id='second', title='第二個', createdAt='', updatedAt='', messages=[dict(id='s1', role='user', content='二號')]))); self.rounds()
                    self.offline(self.b, lambda d: (self.b.item('knowledge', k).update(content='二'), self.b.bot(x).update(instructions='改'), self.b.bot(x)['chats'][1]['messages'].append(dict(id='s2', role='user', content='晚送'))), how)
                    if restart:  # Zook ends right after the file is written
                        real, was = self.b.m.sync_marks_save, self.b.file().stat().st_mtime_ns
                        def ended(*args):
                            if self.b.file().stat().st_mtime_ns != was: raise KeyboardInterrupt
                            real(*args)
                        with mock.patch.object(self.b.m, 'sync_marks_save', ended), self.assertRaises(KeyboardInterrupt): self.b.sync()
                        self.b.open()
                    else: self.b.sync()
                    self.a.sync(); self.assertEqual((self.a.item('knowledge', k)['content'], self.a.bot(x)['instructions'], self.a.said(x)[1]), ('二', '改', ['二號', '晚送']))
                    self.a.save(lambda d: (d['knowledge'].remove(self.a.item('knowledge', k)), self.a.bot(x)['chats'].pop())); self.rounds()
                    for mac in (self.a, self.b): self.assertEqual((mac.item('knowledge', k), mac.said(x)), (None, [['一', '二']]))
                    self.a.drop(x); self.rounds(); self.assertEqual(self.both(lambda m: m.said(x)), (None, None))
                    self.a.leave(); self.b.leave()

    def test_a_bot_changed_while_the_folder_was_away_survives_a_deletion_that_arrives_later(self):
        for how in ('read-only', 'away'):
            for restart in (False, True):
                with self.subTest(how=how, restart=restart):
                    x = 'x%s%d' % (how[0], restart); self.together(x); self.offline(self.b, lambda d: self.b.bot(x).update(instructions='改'), how)
                    before = self.a.file().read_bytes(); self.a.drop(x); self.a.sync(); after = self.a.file().read_bytes()
                    self.a.file().write_bytes(before); self.b.sync()
                    if restart: self.b.open()  # when it was first sent is still known
                    self.a.file().write_bytes(after); self.b.sync(); self.rounds()
                    self.assertEqual(self.both(lambda m: (m.said(x), (m.bot(x) or {}).get('instructions'))), (([['一', '二']], '改'),) * 2)
                    self.a.leave(); self.b.leave()

    def test_joining_while_the_folder_is_away_still_deletes_nothing(self):
        self.together('x'); self.b.save(lambda d: d['bots'].remove(self.b.bot('x'))); self.b.sync(); self.a.leave()
        self.a.join = lambda: self.a.m.sync_join(self.a.store, str(self.folder), False)
        with self.a.store.lock: self.a.join()
        away = self.root / 'away'; self.folder.rename(away); self.a.sync(); away.rename(self.folder); self.a.sync()
        self.assertEqual(self.a.said('x'), [['一', '二']])

    def test_a_clock_far_ahead_is_said(self):
        self.together('x'); self.b.clock.ahead = 2 * 86400; self.set(self.b, '未來'); self.rounds()
        self.assertEqual(self.get(self.a), ''); self.assertIn('時鐘', self.a.error()); self.assertIn(self.b.store.data['sync']['deviceName'], self.a.error())

    def test_joining_again_keeps_what_only_this_mac_changed(self):
        self.a.save(lambda d: d['knowledge'].append(dict(id='k1', title='地址', content='舊', botId='', tags=[], createdAt='', updatedAt=''))); self.together('x')
        self.a.leave(); self.set(self.a, 'A 停止後改的'); self.a.save(lambda d: (self.a.item('knowledge', 'k1').update(content='A 的'), d['settings'].update(rules='新規則')))
        self.a.open(); self.a.join(); self.rounds()
        for mac in (self.a, self.b): self.assertEqual((self.get(mac), mac.item('knowledge', 'k1')['content'], mac.store.data['settings']['rules']), ('A 停止後改的', 'A 的', '新規則'))
        self.assertEqual([x for x in self.a.log if '兩邊都改過' in x], [])

    def test_joining_again_after_both_changed_takes_the_folders_and_names_it(self):
        self.together('x'); self.a.leave(); self.set(self.a, 'A 的'); self.set(self.b, 'B 的'); self.b.sync()
        self.a.join(); self.rounds()
        self.assertEqual(self.both(self.get), ('B 的', 'B 的'))
        told = [x for x in self.a.log if '兩邊都改過' in x]; self.assertEqual(len(told), 1); self.assertIn('Bot x', told[0]); self.assertIn('還原前', told[0])

    def test_joining_again_with_no_change_here_takes_the_folders_quietly(self):
        self.together('x'); self.a.leave(); self.set(self.b, 'B 的'); self.b.sync(); self.a.join(); self.rounds()
        self.assertEqual(self.both(self.get), ('B 的', 'B 的')); self.assertEqual([x for x in self.a.log if '兩邊都改過' in x], [])

    def test_a_change_the_others_never_got_before_stopping(self):
        self.together('x'); self.set(self.a, 'A 剛改'); self.a.sync(); self.a.leave(); self.a.join(); self.rounds()
        self.assertEqual(self.both(self.get), ('A 剛改',) * 2)

    def test_what_was_written_here_before_joining_again_still_gets_its_copy(self):
        self.together('x'); c = self.mac('c'); c.join('replace'); c.sync(); self.rounds()
        real = self.a.m.sync_read_others; newest = lambda *args: sorted(real(*args), key=lambda o: -o[1]['chats:x:x-c']['t'])  # b's file first: it has what A wrote
        self.a.add('x', 'A 寫的'); self.rounds(1); self.a.leave()
        with mock.patch.object(self.a.m, 'sync_read_others', newest): self.a.join()
        c.add('x', 'C 寫的')
        with mock.patch.object(c.m, 'sync_read_others', return_value=[]): c.sync()  # the others' files have not arrived yet
        for _ in range(3): self.rounds(1); c.sync()
        for mac in (self.a, self.b, c): self.assertEqual(sorted(mac.said('x')), sorted([['一', '二', 'A 寫的'], ['一', '二', 'C 寫的']]))

    def test_another_folder_or_data_put_back_starts_from_nothing(self):
        self.together('x'); older = copy.deepcopy(self.a.store.data); self.set(self.a, '較新'); self.rounds()
        with self.a.store.lock: self.a.m.sync_halt(self.a.store); older['sync'] = self.a.store.data['sync']; self.a.store.data = older; self.a.store.save()
        self.a.join(); self.rounds(); self.assertEqual(self.both(self.get), ('較新', '較新'))  # older data never wins
        self.set(self.a, '更早'); made = self.a.m.backup_write(self.a.store, 'manual', self.a.store.data); self.set(self.a, '較新'); self.rounds()
        self.a.leave(); self.set(self.a, '停止後改的')
        with self.a.store.lock: self.a.m.backup_restore(self.a.app, made)  # put back while syncing is off: older data too
        self.assertEqual(self.get(self.a), '更早'); self.a.join(); self.rounds(); self.assertEqual(self.both(self.get), ('較新', '較新'))
        self.a.leave(); self.set(self.a, '改'); self.folder = self.a.folder = self.b.folder = self.root / 'cloud2'; self.folder.mkdir()
        self.b.join(); self.a.join(); self.rounds(); self.assertEqual(self.both(self.get), ('較新', '較新'))

    def test_half_a_character_in_another_macs_file_does_not_stop_the_rounds(self):
        self.together('x'); self.set(self.a, '改過 HALF'); self.a.sync()
        for path in self.folder.glob('zook-sync-*.json'): path.write_text(path.read_text(encoding='utf-8').replace('HALF', '\\ud83d'), encoding='utf-8')
        self.b.sync(); self.set(self.b, '之後照常'); self.rounds()
        self.assertEqual(self.both(self.get), ('之後照常', '之後照常'))


if __name__ == '__main__':
    unittest.main()
