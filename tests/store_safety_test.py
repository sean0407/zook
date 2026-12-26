# -*- coding: utf-8 -*-
"""What the user made is not lost quietly: a write that fails leaves the old file, an answer of 「failed」 means nothing was made,
and a limit that drops something says so."""
import datetime, errno, http.client, importlib.util, json, os, subprocess, sys, tempfile, threading, time, unittest, zipfile
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
spec = importlib.util.spec_from_file_location('zook_server_for_safety', SERVER)
server = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(server)
HALF = json.loads('"\\ud83d"')
FULL = OSError(errno.ENOSPC, 'No space left on device')


class Base(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.dir = Path(self.temp.name).resolve() / 'data'
        self.store = server.Store(self.dir); self.bot = self.store.data['bots'][0]; self.notes = []
        self.store.notice_app = mock.Mock(); self.store.notice_app.notify = lambda title, body, *a, **k: self.notes.append(body)
        self.app = mock.Mock(store=self.store)

    def again(self): return server.Store(self.dir)
    def log(self):
        path = server.activity_path(self.store); return path.read_text(encoding='utf-8') if path.exists() else ''


class HalfCharacters(Base):
    def test_half_an_emoji_never_stops_a_save(self):
        self.bot['messages'].append(dict(id='m', role='assistant', content='好' + HALF, status='completed')); self.store.data['settings']['rules'] = HALF
        self.store.save(everything=True); self.store.data['bots'].append(dict(id='later', name='之後', messages=[])); self.store.save(everything=True)
        again = self.again(); self.assertIn('later', [b['id'] for b in again.data['bots']]); self.assertTrue(again.data['bots'][0]['messages'][0]['content'].startswith('好'))

    def test_a_copy_with_one_can_be_put_back(self):
        self.bot['messages'].append(dict(id='m', role='user', content='好' + HALF, status='completed'))
        name = server.backup_write(self.store, 'manual', self.store.data); server.backup_restore(self.app, name)
        self.assertEqual(self.store.data['bots'][0]['messages'][0]['content'], '好\ufffd')

    def test_what_comes_in_is_made_whole(self):
        line = '{"type":"item.completed","item":{"type":"agent_message","text":"ok \\ud83d"}}'
        self.assertEqual(server.parse_cli_output('codex', line)['content'], 'ok \ufffd')
        pair = json.loads('["\\ud83d"]')[0] + json.loads('["\\ude00"]')[0]
        self.assertEqual(server.whole_text({'a': [pair, '好', 3, None]}), {'a': ['\U0001f600', '好', 3, None]})


class Files(Base):
    def test_a_skill_keeps_its_text_when_the_disk_is_full(self):
        made = server.custom_skill_add(self.store, dict(name='Mine', description='d', body='原本的內容')); path = self.dir / 'skills' / made['folder'] / 'SKILL.md'; before = path.read_bytes()
        with mock.patch.object(server.os, 'fsync', side_effect=FULL), mock.patch.object(Path, 'write_text', side_effect=lambda *a, **k: path.write_bytes(b'') and None):
            try: server.custom_skill_edit(self.store, made['id'], dict(name='Mine', description='d', body='新的'))
            except OSError: pass
        self.assertEqual(path.read_bytes(), before)

    def test_a_skill_folder_left_on_disk_is_not_in_the_way(self):
        for folder in ('my-skill', 'my-skill-2', 'meeting-notes'): (self.dir / 'skills' / folder).mkdir(parents=True)
        self.assertEqual(server.custom_skill_add(self.store, dict(name='客服', description='d', body='b'))['folder'], 'my-skill-3')
        self.assertEqual(server.template_add(self.store, 'meeting-notes')['folder'], 'meeting-notes-2')

    def test_a_conversation_file_goes_only_once_the_main_file_is_saved(self):
        self.bot['messages'].append(dict(id='m', role='user', content='x', status='completed')); self.store.save()
        path = self.dir / 'chats' / self.bot['id'] / (self.bot['chatId'] + '.json'); self.assertTrue(path.is_file())
        self.store.data['bots'].remove(self.bot)
        with mock.patch.object(server.Store, 'save_main', side_effect=FULL), self.assertRaises(OSError): self.store.save()
        self.assertTrue(path.is_file()); self.store.save(); self.assertFalse(path.is_file())

    def test_a_conversation_that_cannot_be_written_is_told(self):
        self.bot['messages'].append(dict(id='m1', role='user', content='x', status='completed')); self.store.save()
        with mock.patch.object(server.ChatFiles, '_chat_write', side_effect=FULL):
            for n in ('m2', 'm3'): self.bot['messages'].append(dict(id=n, role='user', content='y', status='completed')); self.store.save()
        self.assertEqual(len(self.notes), 1, self.notes); self.assertIn('對話', self.notes[0])
        again = self.again(); note = again.data['settings']['recovered']
        self.assertEqual([(c['name'].split(' · ')[0], c['missing']) for c in note['chats']], [(self.bot['name'], 2)]); self.assertEqual([m['id'] for m in again.data['bots'][0]['messages']], ['m1'])

    def test_a_conversation_that_could_not_be_written_is_written_at_the_next_save(self):
        self.bot['messages'].append(dict(id='m1', role='user', content='x', status='completed')); self.store.save(); real = server._write_whole
        def full(path, text):
            if 'chats' in Path(path).parts: raise FULL
            real(path, text)
        self.bot['messages'].append(dict(id='m2', role='user', content='y', status='completed'))
        with mock.patch.object(server, '_write_whole', full): self.store.save()
        self.store.save(); self.assertEqual([m['id'] for m in self.again().data['bots'][0]['messages']], ['m1', 'm2'])

    def test_a_main_file_of_the_wrong_shape_goes_back_to_a_copy(self):
        self.store.data['settings']['rules'] = '備份裡的'; server.backup_write(self.store, 'manual', self.store.data); self.store.save(); good = json.loads(self.store.path.read_text(encoding='utf-8'))
        for key, bad in (('settings', None), ('jobs', None), ('groups', None), ('jobs', {}), ('accounts', 'x'), ('jobs', ['x']), ('bots', [3]), ('knowledge', [None]), ('knowledge', 'x'), ('memories', [None]), ('jobs', [{}]), ('bots', [{}]),
                         ('jobs', [dict(id='j', botId='b', status='running')]), ('jobs', [dict(id='j', botId='b', status='failed', approvals=[{}])]), ('jobs', [dict(id='j', botId='b', status='failed', questions=[None])]), ('groups', [dict(id='g', messages=[None])]), ('bots', [dict(id='b', chats=[{}])])):
            self.store.path.write_text(json.dumps(dict(good, **{key: bad})), encoding='utf-8')
            got = self.again().data; self.assertEqual(got['settings']['rules'], '備份裡的', (key, bad)); self.assertTrue(got['settings']['recovered']['backup'])


    def test_every_field_read_at_the_start_is_looked_at_first(self):
        self.store.data['settings']['rules'] = '備份裡的'; server.backup_write(self.store, 'manual', self.store.data); self.store.save(); good = json.loads(self.store.path.read_text(encoding='utf-8'))
        one = lambda **more: dict(dict(id='j', botId='b', status='running', messageId='m'), **more)
        for key, bad in (('bots', [dict(id='b', messages='x')]), ('bots', [dict(id='b', messages=0)]), ('bots', [dict(id='b', chatId='c', chats=[dict(id='c'), dict(id='d', messages=5)])]), ('bots', [dict(id='b', section=['x'])]), ('bots', [dict(id='b', enabledMcp=5)]),
                         ('bots', [dict(id='b', enabledMcp=[{}])]), ('groups', [dict(id='g', messages={})]), ('groups', [dict(id='g', mode=['x'])]), ('jobs', [one(redoOf=5)]), ('jobs', [one(redoOf=['x'])])):
            self.store.path.write_text(json.dumps(dict(good, **{key: bad})), encoding='utf-8')
            got = self.again().data; self.assertEqual(got['settings']['rules'], '備份裡的', (key, bad)); self.assertTrue(got['settings'].get('recovered'), (key, bad))

    def test_older_data_with_gaps_opens_with_everything_in_it(self):
        talk = lambda *ids: [dict(id=i, role='user', content=i) for i in ids]
        old = dict(settings=dict(rules='舊的'), bots=[dict(id='b1', name='甲', messages=None), dict(id='b2', name='乙', messages=talk('x') + [dict(role='user', content='沒有編號')]), dict(id='b3', name='丙', chatId='c', chats=[dict(id='c', messages=None), dict(id='d', messages=None)], messages=talk('y'))],
                   groups=[dict(id='g%d' % n, name='群', botIds=['b1', 'b2'], messages=None if n else talk('z'), **more) for n, more in enumerate((dict(paused='x'), dict(paused=['x']), dict(paused=dict(steps=5)), dict(paused=None), {}, dict(paused=dict(steps=[], pending=[])),
                           dict(taskRun=dict(id='r', status='running', tasks=['x'])), dict(taskRun=dict(status='running')), dict(taskRun=dict(id='r', status='running', tasks=[], gates=[3]))))],
                   deletedBots=[dict(id='b9', name='舊', chats=5), dict(id='b8', name='舊', messages=None), 'x'])
        self.store.path.write_text(json.dumps(old), encoding='utf-8')
        for _ in range(2):  # and again in the form it is saved in
            got = self.again().data; self.assertNotIn('recovered', got['settings']); self.assertEqual((got['settings']['rules'], got['jobs']), ('舊的', []))
            self.assertEqual([[m['content'] for m in b['messages']] for b in sorted(got['bots'], key=lambda b: b['id'])], [[], ['x', '沒有編號'], ['y']]); self.assertTrue(all(isinstance(m['id'], str) for b in got['bots'] for m in b['messages']))
            groups = {g['id']: g for g in got['groups']}; self.assertEqual([m['content'] for m in groups['g0']['messages']], ['z']); self.assertEqual([i for i, g in groups.items() if g.get('paused')], ['g5']); self.assertTrue(all(isinstance(g['messages'], list) for g in got['groups']))
            self.assertEqual([b['id'] for b in got['deletedBots']], ['b8'])

    def test_a_conversation_file_with_a_message_without_an_id_opens(self):
        self.bot['messages'].append(dict(id='m', role='user', content='x')); self.store.save(); path = self.dir / 'chats' / self.bot['id'] / (self.bot['chatId'] + '.json')
        kept = json.loads(path.read_text(encoding='utf-8')); kept['messages'] = [dict(role='user', content='a'), dict(id=['x'], role='user', content='b')]; path.write_text(json.dumps(kept), encoding='utf-8')
        self.store.data['jobs'] = [dict(id='j', botId=self.bot['id'], messageId='none', status='running')]; self.store.save_main()
        got = self.again().data['bots'][0]['messages']; self.assertEqual([m['content'] for m in got], ['a', 'b']); self.assertTrue(all(isinstance(m['id'], str) for m in got))


class FailedAdd(Base):
    def test_a_team_that_cannot_be_saved_leaves_nothing(self):
        app = server.App.__new__(server.App); app.store = self.store; before = json.dumps(self.store.data, sort_keys=True)
        role = lambda n: dict(name=n, jobTitle='職稱', persona='個性')
        body = dict(goal='目標', team='新團隊', roles=[role('甲一'), role('乙二'), role('丙三'), role('丁四')])
        with mock.patch.object(server, 'clean_team_role', lambda raw, seen: dict(raw)), mock.patch.object(server, 'team_role_model', lambda *a: {}), mock.patch.object(server, 'team_instructions', lambda *a: 'x'), mock.patch.object(server.Store, 'save', side_effect=FULL):
            with self.assertRaises(OSError): app.create_team(body)
        after = json.loads(json.dumps(self.store.data)); after['settings'].pop('sections', None); want = json.loads(before); want['settings'].pop('sections', None)
        self.assertEqual((after['bots'], after['groups']), (want['bots'], want['groups'])); self.assertNotIn('新團隊', self.store.data['settings'].get('sections') or [])


    def test_a_team_whose_first_message_cannot_be_saved_is_there_and_nothing_runs(self):
        app = server.App.__new__(server.App); app.store = self.store; app.want_intro = lambda ident: None; real, saves = server.Store.save, []
        role = lambda n: dict(name=n, jobTitle='職稱', persona='個性')
        body = dict(goal='目標', team='新團隊', roles=[role('甲一'), role('乙二'), role('丙三'), role('丁四')], kickoff=True)
        def save(store, *a, **k):
            saves.append(1)
            if len(saves) == 2: raise FULL
            return real(store, *a, **k)
        with mock.patch.object(server, 'clean_team_role', lambda raw, seen: dict(raw)), mock.patch.object(server, 'team_role_model', lambda *a: {}), mock.patch.object(server, 'team_instructions', lambda *a: 'x'), \
                mock.patch.object(server.App, 'run_group', lambda *a, **k: None), mock.patch.object(server.Store, 'save', save):
            with self.store.lock: made = app.create_team(body)
        group = self.store.data['groups'][-1]; self.assertEqual((made['kickoffFailed'], group['status'], group['runId'], group['messages']), (True, 'idle', None, []))
        self.assertEqual(self.again().data['groups'][-1]['name'], '新團隊')
        self.assertIn('kickoffFailed', (SERVER.parents[1] / 'frontend/js/31-team.js').read_text(encoding='utf-8'))

    def test_a_team_begins_only_once_it_is_on_disk(self):
        role = lambda n: dict(name=n, jobTitle='職稱', persona='個性')
        def make(team, names, main):
            app = server.App.__new__(server.App); app.store = self.store; app.want_intro = lambda ident: None; ran = []
            def run(app, group_id, run_id, *a):
                saved = json.loads(self.store.path.read_text(encoding='utf-8')); ran.append(next(g['stored'] for g in saved['groups'] if g['id'] == group_id) == 1)
            body = dict(goal='目標', team=team, roles=[role(n) for n in names], kickoff=True)
            with mock.patch.object(server, 'clean_team_role', lambda raw, seen: dict(raw)), mock.patch.object(server, 'team_role_model', lambda *a: {}), mock.patch.object(server, 'team_instructions', lambda *a: 'x'), \
                    mock.patch.object(server.App, 'run_group', run), mock.patch.object(server.ChatFiles, 'save_main', main):
                with self.store.lock: made = app.create_team(body)
                time.sleep(0.2)
            return made, ran
        real, saves = server.ChatFiles.save_main, []
        def main(store):  # the conversation is written, the main file is not
            saves.append(1)
            if len(saves) > 1: raise FULL
            return real(store)
        made, ran = make('甲隊', ['甲一', '乙二', '丙三', '丁四'], main); self.assertEqual((made['kickoffFailed'], ran), (True, []))
        group = next(g for g in self.again().data['groups'] if g['name'] == '甲隊'); self.assertEqual((group['messages'], group['status']), ([], 'idle'))
        made, ran = make('乙隊', ['戊一', '己二', '庚三', '辛四'], real); self.assertEqual((made['kickoffFailed'], ran), (False, [True]))

    def test_a_skill_brought_in_twice_at_once_keeps_the_one_that_was_saved(self):
        source = self.dir.parent / 'from'; source.mkdir(); (source / 'SKILL.md').write_text('---\nname: Same\ndescription: d\n---\nx')
        inventory = dict(skills=[dict(id='s', name='Same', source='claude')], _private=dict(skills=dict(s=dict(root=str(source))))); real, both = server.skill_copy, threading.Barrier(2, timeout=10)
        def copy_both(*a, **k):
            try: both.wait()  # both have chosen their folder
            except threading.BrokenBarrierError: pass
            return real(*a, **k)
        add, tries, results = server.Store.add, [], []
        def add_once(store, kind, item):
            tries.append(item['folder'])
            if fail_second and len(tries) == 2: raise FULL
            return add(store, kind, item)
        def bring():
            try: results.append(server.skills_import(self.store, inventory, ['s']))
            except OSError: results.append(None)
        for fail_second in (True, False):
            tries.clear(); results.clear(); both.reset(); self.store.data['skills'] = []
            with mock.patch.object(server, 'skill_copy', copy_both), mock.patch.object(server.Store, 'add', add_once):
                two = [threading.Thread(target=bring) for _ in range(2)]; [t.start() for t in two]; [t.join() for t in two]
            self.assertEqual(len(self.store.data['skills']), 1); folder = self.store.data['skills'][0]['folder']
            self.assertTrue((self.dir / 'skills' / folder / 'SKILL.md').is_file())
            self.assertEqual([p.name for p in (self.dir / 'skills').iterdir()], [folder]); server.folder_gone(self.store, 'skills', folder)

    def test_a_skill_that_cannot_be_copied_leaves_no_folder(self):
        source = self.dir.parent / 'empty'; source.mkdir()
        got = server.skills_import(self.store, dict(skills=[dict(id='s', name='None', source='claude')], _private=dict(skills=dict(s=dict(root=str(source))))), ['s'])
        self.assertEqual(len(got['failed']), 1); self.assertEqual(list((self.dir / 'skills').iterdir()), [])


class Copies(Base):
    def test_a_restore_whose_last_save_fails_goes_all_the_way_back(self):
        say = lambda text: self.bot['messages'].__setitem__(slice(None), [dict(id=text, role='user', content=text, status='completed')])
        say('old'); self.store.save(); name = server.backup_write(self.store, 'manual', self.store.data); say('now'); self.store.save(); data = self.store.data; before = self.store.path.read_bytes()
        real, calls = server.ChatFiles.save_main, []
        def last_fails(store):
            calls.append(store)
            if store is self.store: raise FULL  # the copy is loaded and saved by a Store of its own; what follows is saved by this one
            return real(store)
        with mock.patch.object(server.ChatFiles, 'save_main', last_fails), self.assertRaisesRegex(ValueError, '沒有還原'): server.backup_restore(self.app, name)
        self.assertGreater(len(calls), 1); self.assertIs(self.store.data, data); self.assertIs(server._active['data'], data); self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual([m['id'] for m in self.again().data['bots'][0]['messages']], ['now']); self.assertFalse((self.dir / 'chats.old').exists())

    def test_a_copy_that_could_not_be_put_back_is_not_made(self):
        self.store.data['settings']['rules'] = 'a'; name = server.backup_write(self.store, 'manual', self.store.data); kept = [server.backup_write(self.store, 'auto', self.store.data) for _ in range(14)]
        with mock.patch.object(server, 'MAX_BACKUP_FILE', 4000):
            self.store.data['settings']['rules'] = 'x' * 40000; data = self.store.data
            for kind in ('auto', 'manual'):
                with self.assertRaises(ValueError): server.backup_write(self.store, kind, self.store.data)
            with self.assertRaisesRegex(ValueError, '沒有還原'): server.backup_restore(self.app, name)
            self.assertIs(self.store.data, data); self.store.data['settings']['backup'] = dict(withFiles=True)
            with self.assertRaises(ValueError): server.backup_make(self.store, 'manual')
            self.assertFalse(self.store.__dict__.get('backup_running'))
            with mock.patch.object(server, 'backup_due', return_value=True):
                for _ in range(3): server.backup_tick(self.app)
        self.assertEqual({x['name'] for x in server.backup_list(self.store)}, {name, *kept}); self.assertEqual(len(self.notes), 1); self.assertIn('太大', self.notes[0])

    def test_everything_left_out_is_in_the_activity_record(self):
        work = self.dir / 'workspaces' / 'b1'; work.mkdir(parents=True); names = ['名稱很長的憑證檔案-%02d.pem' % n for n in range(40)]
        for n in names: (work / n).write_text('x')
        (work / 'closed.txt').write_text('x'); (work / 'closed.txt').chmod(0)
        server.backup_files_job(self.store, 'manual', 'zook-manual-20260101-000000.zip', json.dumps(server.sync_left_out(self.store.data)).encode(), ''); (work / 'closed.txt').chmod(0o600)
        self.assertEqual([n for n in names if n not in self.log()], []); self.assertIn('讀不到', self.store.backup_note); self.assertIn('closed.txt', self.store.backup_note)

    def test_a_file_that_cannot_be_looked_at_is_named_too(self):
        work = self.dir / 'workspaces' / 'b1'; (work / '鎖住的資料夾').mkdir(parents=True); (work / '鎖住的資料夾' / 'x.txt').write_text('x'); (work / 'fine.txt').write_text('x')
        for n in range(12): (work / ('壞的%02d.txt' % n)).write_text('x')
        (work / '剛刪掉.txt').write_text('x'); real = os.lstat
        def look(path, *a, **k):
            if '壞的' in str(path): raise FULL
            if '剛刪掉' in str(path): raise FileNotFoundError(errno.ENOENT, 'x')
            return real(path, *a, **k)
        (work / '鎖住的資料夾').chmod(0)
        try:
            with mock.patch.object(server.os, 'lstat', look): server.backup_files_job(self.store, 'manual', 'zook-manual-20260101-000000.zip', json.dumps(server.sync_left_out(self.store.data)).encode(), '')
        finally: (work / '鎖住的資料夾').chmod(0o700)
        for name in ['鎖住的資料夾/'] + ['壞的%02d.txt' % n for n in range(12)]: self.assertIn(name, self.log())
        self.assertNotIn('剛刪掉', self.log()); self.assertIn('有 13 個檔案讀不到', self.store.backup_note); self.assertIn('還有 3 個', self.store.backup_note)

    def test_a_list_that_is_cut_short_says_how_many_more(self):
        server.backup_names_log(self.store, '沒有放進：', ['f%d' % n for n in range(1003)]); self.assertIn('另有 3 個沒有列出', self.log())

    def test_a_restore_that_cannot_write_says_so_and_leaves_the_main_file(self):
        name = server.backup_write(self.store, 'manual', self.store.data); before = self.store.path.read_bytes()
        real = server._write_whole
        def full(path, text): raise FULL if Path(path) == self.store.path else real(path, text)
        with mock.patch.object(server, '_write_whole', full), mock.patch.object(server.Store, 'save', lambda *a, **k: None):
            with self.assertRaisesRegex(ValueError, '寫不進去'): server.backup_restore(self.app, name)
        self.assertEqual(self.store.path.read_bytes(), before)
        with mock.patch.object(server, 'backup_save', side_effect=FULL), self.assertRaisesRegex(ValueError, '寫不進去'): server.backup_restore(self.app, name)

    def test_two_copies_in_one_second_are_two_files(self):
        names = [server.backup_write(self.store, 'safety', dict(self.store.data, n=n)) for n in range(3)]
        self.assertEqual(len(set(names)), 3); self.assertEqual([server.backup_read(server.backup_path(self.store, n))['n'] for n in names], [0, 1, 2])

    def test_the_limits_shown_are_the_limits_kept(self):
        for kind, most in (('manual', 20), ('file', 5)):
            names = [server.backup_write(self.store, kind, self.store.data) for _ in range(most + 1)]
            self.assertEqual({x['name'] for x in server.backup_list(self.store) if x['kind'] == kind}, set(names[1:]))
        page = (SERVER.parents[1] / 'frontend/js/39-upkeep.js').read_text(encoding='utf-8')
        self.assertIn('手動備份最多留 20 份', page); self.assertIn('最多留 5 份', page)

    def test_a_copy_that_can_be_made_can_be_put_back(self):
        with mock.patch.object(server, 'MAX_BACKUP_FILE', 4000):
            self.store.data['settings']['rules'] = os.urandom(6000).hex(); name = server.backup_write(self.store, 'manual', self.store.data)
            self.assertGreater(server.backup_path(self.store, name).stat().st_size, 4000); self.assertFalse(server.backup_too_big(server.backup_path(self.store, name))); self.assertEqual(self.notes, [])

    def test_an_automatic_copy_that_fails_is_told_once_a_day(self):
        with mock.patch.object(server, 'backup_daily', side_effect=FULL):
            for _ in range(3): server.backup_tick(self.app)
        self.assertEqual(len(self.notes), 1); self.assertIn('空間', self.notes[0]); self.assertIn('自動備份', self.log())
        with mock.patch.object(server, 'backup_daily', side_effect=PermissionError(errno.EACCES, 'x')): server.backup_tick(self.app)
        self.assertEqual(len(self.notes), 2)

    def test_files_left_out_of_a_copy_are_named_and_a_keynote_is_not_one(self):
        work = self.dir / 'workspaces' / 'b1'; work.mkdir(parents=True)
        (work / '簡報.key').write_bytes(b'PK\x03\x04keynote'); (work / 'server.key').write_bytes(b'-----BEGIN'); (work / 'my-secret.key').write_bytes(b'PK\x03\x04x'); (work / 'token-usage.xlsx').write_bytes(b'PK\x03\x04x'); (work / 'ok.txt').write_text('x')
        server.backup_files_job(self.store, 'manual', 'zook-manual-20260101-000000.zip', json.dumps(server.sync_left_out(self.store.data)).encode(), '')
        path = self.dir / 'backups/zook-manual-20260101-000000.zip'
        with zipfile.ZipFile(path) as z: self.assertEqual(sorted(Path(n).name for n in z.namelist() if n.startswith('files/')), ['ok.txt', '簡報.key'])
        for text in (self.store.backup_note, self.log()):
            for name in ('server.key', 'my-secret.key', 'token-usage.xlsx'): self.assertIn(name, text)
        (work / '簡報.key').unlink(); (work / 'ok.txt').unlink(); server.backup_files_restore(self.store, path)
        self.assertEqual((work / '簡報.key').read_bytes(), b'PK\x03\x04keynote')

    def test_attachments_a_restore_can_bring_back_are_kept(self):
        kept, loose = 'a' * 32, 'b' * 32; self.bot['messages'].append(dict(id='m', role='user', content='x', attachments=[dict(id=kept, name='a', size=1, kind='file')]))
        name = server.backup_write(self.store, 'safety', self.store.data); self.bot['messages'].clear()
        for ident in (kept, loose): (self.dir / 'uploads' / ident).mkdir(parents=True); os.utime(self.dir / 'uploads' / ident, (1, 1))
        self.assertEqual(server.sweep_uploads(self.store, force=True), 1); self.assertTrue((self.dir / 'uploads' / kept).is_dir())
        path = server.backup_path(self.store, name); other = path.with_name('zook-safety-20200101-000000.json.gz'); other.write_bytes(b'\x1f\x8bbroken')
        (self.dir / 'uploads' / loose).mkdir(); os.utime(self.dir / 'uploads' / loose, (1, 1))
        self.assertEqual(server.sweep_uploads(self.store, force=True), 0)  # a copy that cannot be read may name it
        other.unlink(); path.unlink(); self.assertEqual(server.sweep_uploads(self.store, force=True), 2)


class Limits(Base):
    def test_deleted_bots_are_kept_for_thirty_days(self):
        old = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=31)).isoformat()
        self.store.data['deletedBots'] = [dict(id='old%d' % n, name='x', deletedAt=old) for n in range(3)]
        for n in range(35): server.trash_bot(self.store, dict(id='n%d' % n, name='x'))
        ids = [b['id'] for b in self.store.data['deletedBots']]; self.assertEqual(ids, ['n%d' % n for n in range(35)])

    def test_a_full_memory_never_pushes_out_what_others_share(self):
        mems = self.store.data['memories']; mems[:] = [dict(id='s%d' % n, botId='', content='共用 %d' % n) for n in range(499)] + [dict(id='own', botId='b1', content='自己最舊的')]
        remember = server.remember_tool(self.store, 'b1', server.runtime_module(), 'user')[1]
        self.assertTrue(remember(dict(content='新的'))['saved']); self.assertEqual((len(mems), mems[0]['id'], mems[-1]['content']), (500, 's0', '新的')); self.assertNotIn('own', [m['id'] for m in mems]); self.assertIn('自己最舊的', self.log())
        other = server.remember_tool(self.store, 'b2', server.runtime_module(), 'user')[1]
        got = other(dict(content='放不下')); self.assertFalse(got['saved']); self.assertIn('500', got['reason']); self.assertEqual(len(mems), 500); self.assertNotIn('放不下', [m['content'] for m in mems])


class FailedCreate(unittest.TestCase):
    """The data folder cannot be written: what was asked for is refused and is not there afterwards."""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'home').mkdir()
        env = dict(os.environ, HOME=str(self.root / 'home'), ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', ZOOK_SHELL_ENV='0', ZOOK_SCHEDULE_TICK='3600', ZOOK_SECRETS_DIR=str(self.root / 'secrets'))
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def tearDown(self):
        (self.root / 'data').chmod(0o700); self.proc.terminate(); self.proc.wait(timeout=10); self.proc.stdout.close(); self.temp.cleanup()

    def req(self, method, path, body=None, raw=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        conn.request(method, path, raw or (json.dumps(body).encode() if body is not None else None), {'Authorization': 'Bearer ' + self.token, 'X-File-Name': 'a.txt'})
        resp = conn.getresponse(); out = resp.read(); conn.close(); return resp.status, json.loads(out)

    def test_nothing_is_left_after_a_refused_create(self):
        bots = [b['id'] for b in self.req('GET', '/api/state')[1]['bots']]
        self.assertEqual(self.req('POST', '/api/skills', dict(name='First', description='d', body='b'))[0], 201)
        self.assertEqual(self.req('POST', '/api/knowledge/file', raw=b'hello')[0], 201)
        asks = [('/api/bots', dict(name='新 Bot', provider='codex'), 'bots'), ('/api/groups', dict(name='新群組', botIds=bots[:2]), 'groups'), ('/api/knowledge', dict(title='t', content='c'), 'knowledge'),
                ('/api/schedules', dict(botId=bots[0], content='做事', time='09:00', repeat='daily'), 'schedules'), ('/api/skills', dict(name='Second', description='d', body='b'), 'skills'), ('/api/skills/template', dict(id='weekly-report'), 'skills'),
                ('/api/accounts/claude/profiles', dict(name='另一個', type='key', key='test-key-1234567890'), 'accounts'), ('/api/accounts/claude/profiles', dict(name='登入', type='login'), 'accounts')]
        disk = lambda: json.loads((self.root / 'data/swarmr.json').read_text(encoding='utf-8'))
        for folder in ('secrets', 'data/accounts'): (self.root / folder).mkdir(exist_ok=True)
        (self.root / 'data').chmod(0o500)
        for path, body, kind in asks: self.assertEqual(self.req('POST', path, body)[0], 409 if kind == 'accounts' else 500, path)
        self.assertEqual(self.req('POST', '/api/knowledge/file', raw=b'hello')[0], 500)
        (self.root / 'data').chmod(0o700); before = disk(); self.assertEqual([p.name for p in (self.root / 'secrets').iterdir()], []); self.assertEqual([p.name for p in (self.root / 'data/accounts').iterdir()], [])
        self.assertEqual(sorted(p.name for p in (self.root / 'data/skills').iterdir()), ['First']); self.assertEqual(len(list((self.root / 'data/knowledge').iterdir())), 1)
        for path, body, _ in asks: self.assertEqual(self.req('POST', path, body)[0], 201, path)
        after = disk()
        for key, more in (('bots', 1), ('groups', 1), ('knowledge', 1), ('schedules', 1), ('skills', 2), ('accounts', 2)): self.assertEqual(len(after.get(key) or []) - len(before.get(key) or []), more, key)

    def test_half_an_emoji_in_a_request(self):
        status, made = self.req('POST', '/api/knowledge', raw=b'{"title":"t","content":"x\\ud83d"}'); self.assertEqual((status, made['content']), (201, 'x\ufffd'))
        self.assertEqual(self.req('GET', '/api/state')[0], 200); self.assertEqual(self.req('POST', '/api/bots', dict(name='之後', provider='codex'))[0], 201)



class Refused(Base):
    """A request answered with 「failed」 because nothing could be saved has changed nothing, also not after the next save."""
    def setUp(self):
        super().setUp(); self.app = server.App(('127.0.0.1', 0), self.store, self.temp.name, 'local-token'); self.app.resumed = True
        threading.Thread(target=self.app.serve_forever, daemon=True).start(); self.addCleanup(self.app.server_close); self.addCleanup(self.app.shutdown)
        with self.store.lock:
            b = self.bot; server.ensure_chats(b); b['messages'].append(dict(id='m1', role='user', content='舊的', status='completed')); self.chat = b['chatId']
            b['chats'].append(dict(id='c2', title='第二個', createdAt=server.NOW(), updatedAt=server.NOW(), messages=[dict(id='m2', role='user', content='另一段', status='completed')]))
            self.group = dict(id='g1', name='小組', botIds=[x['id'] for x in self.store.data['bots'][:2]], hostId='', mode='free', checkMode='none', messages=[dict(id='gm', role='user', content='群組')], status='idle', runId=None, activeJobId=None)
            self.store.data['groups'] = [self.group]; self.store.data['memories'] = [dict(id='mem', content='記得', botId='')]
            self.store.data['knowledge'] = [dict(id='k1', title='地址', content='台北', botId='', tags=[])]; self.store.data['schedules'] = [dict(id='s1', botId=b['id'], content='週報', time='09:00', repeat='daily', on=True)]; self.store.save(everything=True)
        self.folder = server.group_files_dir(self.store, 'g1'); self.folder.mkdir(parents=True, exist_ok=True); (self.folder / 'a.txt').write_text('檔案')

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=15)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer local-token'})
        resp = conn.getresponse(); raw = resp.read(); conn.close(); return resp.status, json.loads(raw)

    def now(self): return json.dumps({k: v for k, v in self.store.data.items() if k != 'savedAt'}, sort_keys=True, ensure_ascii=False)
    def full(self): return mock.patch.object(self.store, 'save_main', side_effect=FULL)

    def test_nothing_of_it_is_done_later(self):
        bot = '/api/bots/' + self.bot['id']; order = [dict(id=b['id'], pinned=True) for b in reversed(self.store.data['bots'])]
        for method, path, body in (('PATCH', bot + '/chats/' + self.chat, {'title': '新名稱'}), ('DELETE', bot + '/chats/' + self.chat, None), ('DELETE', bot + '/chats/c2', None), ('POST', bot + '/chats/c2/open', {}), ('POST', bot + '/chats', {}),
                                   ('PATCH', bot, {'name': '改了名'}), ('DELETE', bot, None), ('POST', '/api/bots/arrange', {'sections': ['x'], 'bots': order}), ('PATCH', '/api/groups/g1', {'name': '改組名'}), ('DELETE', '/api/groups/g1', None),
                                   ('DELETE', '/api/groups/g1/files/a.txt', None), ('DELETE', '/api/memories/mem', None), ('DELETE', '/api/knowledge/k1', None)):
            before = self.now()
            with self.full(): status = self.req(method, path, body)[0]
            self.assertEqual(status, 500, path); self.assertEqual(self.now(), before, method + ' ' + path)
        with self.store.lock: self.store.save()
        again = self.again(); mine = next(b for b in again.data['bots'] if b['id'] == self.bot['id'])
        self.assertEqual([m['id'] for m in mine['messages']], ['m1']); self.assertEqual([m['id'] for m in next(c for c in mine['chats'] if c['id'] == 'c2')['messages']], ['m2']); self.assertEqual(len(mine['chats']), 2)
        self.assertEqual(again.data['groups'][0]['messages'][0]['id'], 'gm'); self.assertTrue((self.folder / 'a.txt').is_file())
        self.assertEqual(self.req('DELETE', bot + '/chats/c2')[0], 200); self.assertFalse((self.dir / 'chats' / self.bot['id'] / 'c2.json').exists())  # and it works once there is room

    def test_a_conversation_file_that_cannot_be_written_counts_too(self):
        before = self.now()
        with mock.patch.object(self.store, 'save_chats', side_effect=FULL): self.assertEqual(self.req('DELETE', '/api/bots/%s/chats/c2' % self.bot['id'])[0], 500)
        self.assertEqual(self.now(), before)

    def test_what_was_saved_before_the_failure_stays(self):
        with self.assertRaises(OSError), self.store.lock:
            self.store.lock.watch(('PATCH', 'bots', self.bot['id'])); self.bot['name'] = '存好的'; self.store.save()
            with self.full(): self.store.save()
        self.assertEqual(self.bot['name'], '存好的')

    def test_only_the_requests_named_pay_for_it(self):
        """And they note once, and only the Bot or group they are about."""
        seen = []; real = self.store.lock.note
        def note(*scope): seen.append((scope, real(*scope))); return seen[-1][1]
        with mock.patch.object(self.store.lock, 'note', note):
            for method, path, body in (('POST', '/api/jobs/none/cancel', {}), ('PATCH', '/api/settings', {'rules': 'x'}), ('POST', '/api/stop-all', {}), ('GET', '/api/state', None), ('DELETE', '/api/remote/devices/none', None)): self.req(method, path, body)
            self.assertEqual(seen, [])
            self.assertEqual(self.req('PATCH', '/api/bots/%s/chats/c2' % self.bot['id'], {'title': '新'})[0], 200)
        self.assertEqual([x[0] for x in seen], [('', 'bots', self.bot['id'])])
        touched = [x for x, _ in seen[0][1][2]]
        self.assertTrue(any(x is self.bot for x in touched)); self.assertFalse(any(x is b for x in touched for b in self.store.data['bots'] + self.store.data['groups'] if b is not self.bot))

    def test_a_restore_that_stops_what_runs_never_leaves_it_running(self):
        """Syncing is paused first; when that cannot be saved the restore ends there, and what was stopped stays stopped."""
        cloud = Path(self.temp.name) / 'cloud'; cloud.mkdir(); self.assertEqual(self.req('POST', '/api/sync', {'folder': str(cloud), 'join': 'merge'})[0], 200)
        with self.store.lock:
            name = server.backup_write(self.store, 'manual', self.store.data)
            self.group.update(status='running', runId='r', activeJobId='j', activeJobIds=['j']); self.group['messages'].append(dict(id='r1', role='assistant', content='', status='running'))
            job = dict(id='j', groupId='g1', botId=self.bot['id'], messageId='r1', status='running', content='', toolCalls=[], approvals=[]); self.store.data['jobs'].append(job); self.store.save()
        name = self.req('GET', '/api/backups')[1]['items'][0]['name']; self.app.processes['j'] = proc = object(); self.addCleanup(self.app.processes.clear)
        with mock.patch.object(server, 'terminate_tree') as ended, self.full(): status = self.req('POST', '/api/backups/%s/restore' % name, {'stop': True})[0]
        self.assertGreaterEqual(status, 400); ended.assert_called_once_with(proc)
        self.assertEqual((self.group['status'], self.group['runId'], job['status']), ('idle', None, 'cancelled'))

    def test_a_reply_going_on_meanwhile_is_not_taken_back(self):
        with self.store.lock:
            reply = dict(id='r', role='assistant', content='', status='running'); other = self.store.data['bots'][1]; server.ensure_chats(other); other['messages'].append(reply)
            job = dict(id='j', botId=other['id'], chatId=other['chatId'], messageId='r', status='running', content='', toolCalls=[], approvals=[dict(id='card', status='pending')]); self.store.data['jobs'].append(job)
            chat = other['chats'][0]; other['queue'] = [dict(id='q', chatId=other['chatId'], content='等')]
        with self.full():
            with self.store.lock: job['toolCalls'].append(dict(id='t')); reply['content'] = '寫到一半'; chat['native'] = dict(session='S')  # not saved, but not the request's either
            self.assertEqual(self.req('DELETE', '/api/bots/%s/chats/c2' % self.bot['id'])[0], 500)
        with self.store.lock:
            self.assertIs(self.store.find('jobs', 'j'), job); self.assertIs(server.find_message(other, 'r'), reply); self.assertIs(other['chats'][0], chat)
            self.assertEqual((len(job['toolCalls']), reply['content'], chat['native'], len(other['queue'])), (1, '寫到一半', dict(session='S'), 1)); job.update(status='completed'); reply['status'] = 'completed'

    def test_a_limit_just_set_stays_when_it_cannot_be_saved(self):
        """What the user has just taken away or switched off is never given back, whatever the disk says."""
        data = self.store.data; cloud = Path(self.temp.name) / 'cloud'; cloud.mkdir()
        self.assertEqual(self.req('POST', '/api/sync', {'folder': str(cloud), 'join': 'merge'})[0], 200)
        with self.store.lock:
            data['remoteDevices'] = [dict(id='phone', name='手機', tokenHash='x'), dict(id='tablet', name='平板', tokenHash='y')]
            data['settings'].update(remote=dict(enabled=True, relayUrl='wss://relay.invalid')); self.bot.update(allowCommands=True, enabledSkills=['s']); self.store.save()
            card = dict(id='card', status='pending', name='x', arguments={}); data['jobs'].append(dict(id='j', botId=self.bot['id'], messageId='', status='running', content='', toolCalls=[], approvals=[card]))
        with self.full():
            for what, method, path, body, look, want in (
                    ('a phone', 'DELETE', '/api/remote/devices/phone', None, lambda: [d['id'] for d in data['remoteDevices']], ['tablet']),
                    ('what a Bot may do', 'PATCH', '/api/bots/' + self.bot['id'], {'name': '同時改名', 'allowCommands': False}, lambda: self.bot['allowCommands'], False),
                    ('rules of a group', 'PATCH', '/api/groups/g1', {'name': '同時改組名', 'instructions': '不要對外寄信'}, lambda: self.group.get('instructions'), '不要對外寄信'),
                    ('remote', 'PATCH', '/api/settings', {'remote': {'enabled': False, 'relayUrl': ''}}, lambda: data['settings']['remote']['enabled'], False),
                    ('sync', 'DELETE', '/api/sync', None, lambda: data['sync']['folder'], ''),
                    ('a card', 'POST', '/api/approvals/card', {'decision': 'deny'}, lambda: card['status'], 'denied'),
                    ('a schedule', 'DELETE', '/api/schedules/s1', None, lambda: data['schedules'], [])):  # work that starts by itself is not switched back on
                with self.subTest(what): self.assertEqual((self.req(method, path, body)[0], look()), (500, want))
            self.assertEqual(self.req('DELETE', '/api/bots/%s/chats/c2' % self.bot['id'])[0], 500)  # and what is taken back afterwards brings none of it back
        self.assertEqual((len(data['remoteDevices']), self.bot['allowCommands'], data['settings']['remote']['enabled'], data['sync']['folder'], card['status'], data['schedules']), (1, False, False, '', 'denied', []))
        self.assertEqual(len(self.bot['chats']), 2)
        with self.store.lock: data['jobs'][-1]['status'] = 'completed'
        server.save_again(self.store); again = self.again().data
        self.assertEqual(([d['id'] for d in again['remoteDevices']], again['sync']['folder']), (['tablet'], ''))  # written as soon as there is room

    def test_a_name_changed_in_the_whole_form_is_taken_back(self):
        """The window sends every field of its form; one that older data does not have, sent as what it means when missing, is not a change.
        Any other difference is, and then nothing is taken back."""
        host = next(b for b in self.store.data['bots'] if b['id'] in self.group['botIds'] and b.get('isAdmin'))['id']
        with self.store.lock:
            for key in ('effort', 'features', 'account', 'persona'): self.bot.pop(key, None)
            for key in ('hostId', 'mode', 'checkMode', 'turnLimit', 'checkerId', 'instructions'): self.group.pop(key, None)
            self.store.save()
        b, g = self.bot, self.group
        def bot_form(): return dict(name='新名', shape=b.get('shape'), color=b.get('color'), instructions=b.get('instructions') or '', persona='', provider=b.get('provider'), model=b.get('model') or '', effort='', features={}, account='', base=json.loads(json.dumps(b)))
        def group_form(): return dict(name='新名', botIds=list(g['botIds']), hostId=host, mode='free', turnLimit=4, checkMode='name', checkerId='', instructions='', base=json.loads(json.dumps(g)))
        for path, item, form, changes in (('/api/bots/' + b['id'], b, bot_form, (dict(features={'browser': False}), dict(instructions='不要對外寄信'), dict(persona='謹慎'), dict(alwaysAllow=False), dict(allowCommands=False), dict(enabledMcp=[]))),
                                          ('/api/groups/g1', g, group_form, (dict(hostId=''), dict(checkMode='none'), dict(instructions='不要對外寄信'), dict(turnLimit=5)))):
            whole = json.loads(json.dumps(item))
            with self.full(): self.assertEqual(self.req('PATCH', path, form())[0], 500)
            self.assertEqual(item, whole)
            for change in changes:
                with self.subTest(change), self.store.lock: item.clear(); item.update(json.loads(json.dumps(whole)), **({k: True if type(v) is bool else ['x'] for k, v in change.items() if type(v) is bool or v == []}))
                with self.full(): self.assertEqual(self.req('PATCH', path, dict(form(), **change))[0], 500)
                self.assertEqual({k: item.get(k) for k in change}, change)
            with self.store.lock: item.clear(); item.update(whole)

    def test_a_task_board_goes_back_with_its_tasks(self):
        with self.store.lock:
            task = dict(id='t1', n=1, title='稿', assignee=self.group['botIds'][0], spec='寫', doneWhen='好', changes='none', status='ready', confirmed=False, attempts=[])
            run = self.group['taskRun'] = dict(id='run', status='running', origin='user', hostId='', tasks=[task], goalId='', attempts=0, awaitingConfirm=True); board = dict(id='board', role='system', taskBoard='run', content='', createdAt=server.NOW())
            self.group['messages'].append(board); server.task_board_update(self.store, self.group); self.store.save(); was = board['content']
        self.assertIn('照這個做', was)
        with self.full(): self.assertEqual(self.req('POST', '/api/groups/g1/tasks/confirm', {'tasks': ['t1']})[0], 500)
        self.assertEqual((run['awaitingConfirm'], task['confirmed'], board['content'], len(self.group['messages'])), (True, False, was, 2))
        with self.store.lock: self.store.save()
        disk = ''.join(f.read_text(encoding='utf-8') for f in (self.dir / 'chats').rglob('*.json')); self.assertIn(json.dumps(was, ensure_ascii=False), disk)

    def test_a_stop_that_is_not_on_disk_says_so_and_is_written_later(self):
        bot, other = self.store.data['bots'][:2]
        def start(n):
            with self.store.lock:
                for b in (bot, other): server.ensure_chats(b)
                for i, b in enumerate((bot, other)):
                    b['messages'].append(dict(id='r%d%d' % (n, i), role='assistant', content='', status='running'))
                    self.store.data['jobs'].append(dict(id='j%d%d' % (n, i), botId=b['id'], chatId=b['chatId'], messageId='r%d%d' % (n, i), status='running', content='', toolCalls=[], approvals=[]))
                bot['queue'] = [dict(id='q', chatId=bot['chatId'], content='排隊的')]; self.group.update(status='running', runId='r'); self.store.save()
        start(1)
        with self.full():
            for path in ('/api/jobs/j10/cancel', '/api/groups/g1/stop', '/api/stop-all'):
                status, out = self.req('POST', path, {}); self.assertEqual(status, 200); self.assertIn('還沒存檔', out['unsaved'], path)
            self.assertIs(out['ok'], False); self.assertEqual({j['status'] for j in self.store.data['jobs']}, {'cancelled'})
            self.assertEqual(self.again().data['bots'][0]['queue'][0]['content'], '排隊的')  # why it is said: closed now, this would be sent
            server.save_again(self.store)  # still full: tried in vain
        server.save_again(self.store)
        kept = self.again().data
        self.assertEqual((kept['bots'][0].get('queue') or [], {j['status'] for j in kept['jobs']}, kept['groups'][0]['status']), ([], {'cancelled'}, 'idle'))
        start(2)
        for path in ('/api/jobs/j20/cancel', '/api/groups/g1/stop', '/api/stop-all'): self.assertNotIn('unsaved', self.req('POST', path, {})[1])

    def test_a_phone_hears_about_it_as_an_error(self):
        said = []; phone = mock.Mock(device=dict(id='p')); phone.error = lambda code, why: said.append((code, why))
        self.store.unsaved = True; server.stop_answer(phone, self.store, {})
        self.assertEqual(said[0][0], 500); self.assertIn('已停止，但還沒存檔', said[0][1])  # the app shows it as it is

    def test_the_lock_is_free_again_when_noting_fails(self):
        lock = self.store.lock
        with mock.patch.object(lock, 'note', side_effect=MemoryError), self.assertRaises(MemoryError):
            with lock: lock.watch(('', 'bots', 'x'))
        took = []; t = threading.Thread(target=lambda: took.append(lock.acquire(timeout=2)) or (took[0] and lock.release())); t.start(); t.join()
        self.assertEqual((took, lock.depth), ([True], 0))

    def test_a_group_message_that_was_not_saved_can_be_sent_again(self):
        body = {'content': '一起想', 'clientId': 'client-0001'}
        with mock.patch.object(self.app, 'run_job'), self.full():
            self.assertEqual(self.req('POST', '/api/groups/g1/messages', body)[0], 500)
        with self.store.lock: self.assertEqual((self.group['status'], len(self.group['messages'])), ('idle', 1))
        with mock.patch.object(self.app, 'run_group'): status, out = self.req('POST', '/api/groups/g1/messages', body)
        self.assertEqual((status, out.get('duplicate')), (202, None)); self.assertEqual(self.group['messages'][-1]['content'], '一起想')


if __name__ == '__main__': unittest.main()
