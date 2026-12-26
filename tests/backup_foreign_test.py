# -*- coding: utf-8 -*-
"""A backup may come from someone else or have been changed: what it names is checked in one place (foreign.py), nothing in it
starts by itself, and an ordinary older backup still goes back as it did."""
import copy, importlib.util, io, json, os, shutil, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
spec = importlib.util.spec_from_file_location('zook_server_for_foreign', SERVER)
server = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(server)
A, B, C = 'a' * 32, 'b' * 32, 'c' * 32


def native(session='s-1'): return dict(provider='codex', account='', model='', folder='/x', session=session, features=[], access=None, planned=False)


def data(**more):
    """A backup as Zook writes it."""
    asked = dict(id='m1', role='user', content='請整理', createdAt='2026-12-01T00:00:00+00:00', attachments=[dict(id=A, name='報告.pdf', size=3, kind='file')])
    reply = dict(id='m2', role='assistant', content='', status='failed', createdAt='2026-12-01T00:00:01+00:00')
    out = dict(bots=[dict(id='b1', name='甲', provider='codex', model='gpt-5', chatId='c1', messages=[asked, reply], chats=[dict(id='c1', title='x', native=native())])],
               groups=[dict(id='g1', name='群', botIds=['b1'], status='idle', messages=[])], deletedBots=[], jobs=[], settings=dict(onboarded=True, trashSeeded=True),
               knowledge=[], memories=[], schedules=[], skills=[], connectors=[], accounts=[])
    out.update(more); return out


def job(**more): return dict(dict(id='j1', botId='b1', chatId='c1', messageId='m2', status='failed', content='', createdAt='2026-12-01T00:00:01+00:00', toolCalls=[], approvals=[], toolWatch=True), **more)


class Resumer(server.Resuming):
    """App's restart part, with the two places that would start something counted."""
    def __init__(self, store): self.store, self.began = store, []
    def continue_job(self, bot, old, inventory): self.began.append(old['id']); return dict(id='new')
    def task_pickup(self, group): self.began.append(group['id'])


class Foreign(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root = Path(self.temp.name).resolve()
        self.store = server.Store(self.root / 'data'); self.app = mock.Mock(store=self.store)

    def put(self, value, kind='manual', stamp='20200101-000000'):
        name = 'zook-%s-%s.json' % (kind, stamp); server.backup_home(self.store).joinpath(name).write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8'); return name

    def restore(self, value, kind='manual'): return server.backup_restore(self.app, self.put(value, kind))

    # ---- names that become folders
    def test_an_account_or_skill_that_names_another_folder_is_refused(self):
        outside = str(self.root / 'mine')
        for bad in (dict(accounts=[dict(id=outside, provider='claude', name='x', type='login')]), dict(accounts=[dict(id='../../mine', provider='claude', name='x', type='login')]),
                    dict(skills=[dict(id='s1', name='x', folder=outside)]), dict(skills=[dict(id='s1', name='x', folder='../mine')]), dict(skills=[dict(id='s1', name='x', folder='')]), dict(skills=[dict(id='s1', name='x')])):
            with self.assertRaises(ValueError, msg=str(bad)): server.backup_check(data(**bad))
        fine = server.backup_check(data(accounts=[dict(id=A, provider='claude', name='x', type='login')], skills=[dict(id='s1', name='x', folder='my-skill-2')]))
        self.assertEqual((fine['accounts'][0]['id'], fine['skills'][0]['folder']), (A, 'my-skill-2'))

    def test_a_skill_put_back_does_not_bring_a_source_from_a_file(self):
        folder = self.store.dir / 'skills' / 'kept'; folder.mkdir(parents=True); (folder / 'SKILL.md').write_text('---\nname: x\n---\n')
        record = dict(id='s1', name='x', folder='kept', origin='claude', originPath='/somewhere/else', stamp='1')
        self.restore(data(skills=[dict(record)]), 'file'); self.assertNotIn('originPath', self.store.data['skills'][0])
        self.store.data['skills'] = []; self.restore(data(skills=[dict(record)]), 'manual'); self.assertEqual(self.store.data['skills'][0]['originPath'], '/somewhere/else')  # this Mac's own copy
        self.store.data['skills'][0]['originPath'] = '/here'
        self.restore(data(skills=[dict(record)]), 'file'); self.assertEqual(self.store.data['skills'][0]['originPath'], '/here')

    def test_a_wrong_folder_already_in_the_data_is_never_deleted_or_read(self):
        mine = self.root / 'mine'; mine.mkdir(); (mine / 'SKILL.md').write_text('---\nname: x\n---\nprivate')
        self.store.data['skills'] = [dict(id='s1', name='x', folder=str(mine), origin='custom')]
        self.store.data['accounts'] = [dict(id=str(mine), provider='claude', name='x', type='login')]; self.store.save()
        with self.assertRaises(ValueError): server.custom_skill_read(self.store, 's1')
        with self.assertRaises(ValueError): server.custom_skill_edit(self.store, 's1', dict(name='x', description='y', body='z'))
        self.assertEqual([s for s in server.inventory_for(self.store)['skills'] if s['source'] == 'zook'], [])
        server.folder_gone(self.store, 'skills', str(mine)); server.folder_gone(self.store, 'accounts', str(mine)); server.folder_gone(self.store, 'skills', '..')
        self.assertTrue((mine / 'SKILL.md').is_file()); self.assertTrue(self.store.path.is_file())
        own = self.store.dir / 'skills' / 'own'; own.mkdir(parents=True); server.folder_gone(self.store, 'skills', 'own'); self.assertFalse(own.exists())
        source = (SERVER.parent / 'zook/handler.py').read_text(encoding='utf-8')
        for left in ("'accounts' / account['id']", "rmtree(str(store.dir / 'skills'"): self.assertNotIn(left, source)  # both deletes go through folder_gone

    # ---- nothing starts by itself
    def resumed(self):
        out = Resumer(self.store); out._resume_all(None); return out.began

    def test_cut_off_work_in_a_copy_never_starts_by_itself(self):
        now = server.NOW()
        for value in (job(interrupted='2099-01-01T00:00:00+00:00'), job(interrupted=now), job(interrupted=now, resumeSeen=True, resumedBy='gone'), job(interrupted=now, status='running')):
            run = dict(id='r1', status='stopped', interrupted=now, tasks=[], gates=[])
            for text in (run, dict(run, status='running', resumeSeen=True)):
                copy_ = data(jobs=[copy.deepcopy(value)], savedAt=now); copy_['groups'][0]['taskRun'] = copy.deepcopy(text)
                with mock.patch.object(server, 'task_run_ok', lambda r: True): self.restore(copy_)
                self.assertEqual(self.resumed(), [], value)
                self.assertEqual(Resumer(server.Store(self.store.dir)).store.data['jobs'][0].get('status'), 'failed')
                self.store.save(everything=True)

    def test_this_macs_own_cut_off_reply_still_goes_on(self):
        self.restore(data()); self.store.data['jobs'] = [job(interrupted=server.NOW())]
        self.assertEqual(self.resumed(), ['j1'])

    def test_a_cut_off_time_in_the_future_is_not_recent(self):
        self.assertFalse(server.resume_age_ok('2099-01-01T00:00:00+00:00')); self.assertTrue(server.resume_age_ok(server.NOW()))

    def test_marks_of_a_running_process_are_not_taken(self):
        marks = dict(runner=dict(dir='/x'), runnerSalt='s', cliPid=[1, 'x', 'y'], reattach=True, cliSession=native())
        got = server.backup_check(data(jobs=[job(**marks)]))['jobs'][0]
        self.assertEqual([k for k in marks if k in got], [])

    def test_the_recovery_from_a_copy_starts_nothing_either(self):
        now = server.NOW(); server.backup_write(self.store, 'manual', data(jobs=[job(interrupted=now, status='running')], savedAt=now))
        self.store.path.write_text('{"bots": [')
        self.store = server.Store(self.store.dir); self.assertEqual([j['id'] for j in self.store.data['jobs']], ['j1']); self.assertEqual(self.resumed(), [])

    def test_a_reply_that_was_running_is_not_left_running(self):
        def running(**more):
            value = data(jobs=[job(status='running')], **more); value['bots'][0]['messages'][1]['status'] = 'running'; return value
        self.restore(running()); self.assertEqual(self.store.data['bots'][0]['messages'][1]['status'], 'failed')
        self.assertEqual(server.backup_check(running())['bots'][0]['messages'][1]['status'], 'failed')
        # A copy from before the reply began, while the conversation file is newer.
        server.backup_write(self.store, 'manual', data()); self.store.data['bots'][0]['messages'][1]['status'] = 'running'; self.store.save(everything=True); self.store.path.write_text('{"bots": [')
        self.assertEqual(server.Store(self.store.dir).data['bots'][0]['messages'][1]['status'], 'failed')

    def test_a_reply_being_done_again_keeps_the_answer_it_had(self):
        value = data(jobs=[job(status='running', askedId='m1', redoOf=[dict(id='m1', role='user', content='請整理'), dict(id='m0', role='assistant', content='原本的回覆', status='completed')])]); value['bots'][0]['messages'][1]['status'] = 'running'
        self.restore(value); self.assertEqual([m['content'] for m in self.store.data['bots'][0]['messages']], ['請整理', '原本的回覆'])

    def redo(self, *later, **more):
        """A copy made while m1 was being answered again: m0 and m9 are what the conversation had before."""
        was = [dict(id='m0', role='user', content='請整理'), dict(id='m9', role='assistant', content='原本的回覆', status='completed')]
        value = data(jobs=[job(**dict(dict(status='running', askedId='m1', redoOf=was), **more))], savedAt=server.NOW())
        value['bots'][0]['messages'][1]['status'] = 'running'; value['bots'][0]['messages'] += later; return value

    def said(self, store=None): return [(m['id'], m.get('status')) for m in (store or self.store).data['bots'][0]['messages']]

    def test_the_answer_from_before_comes_back_only_in_its_own_place(self):
        self.restore(self.redo()); self.assertEqual(self.said(), [('m0', None), ('m9', 'completed')])
        self.assertNotIn('redoOf', self.store.data['jobs'][0]); self.assertEqual(self.store.data['jobs'][0]['status'], 'failed')
        after = dict(id='m3', role='user', content='後來的話'); whole = [('m1', None), ('m2', 'failed')]
        twice = [dict(id='m1', role='user', content='x')]
        for value, want in ((self.redo(after), whole + [('m3', None)]), (self.redo(askedId='m2'), whole), (self.redo(askedId=None), whole), (self.redo(messageId='m1'), None), (self.redo(chatId='c2'), whole),
                            (self.redo(botId='b2'), whole), (self.redo(groupId='g1'), whole), (self.redo(redoOf=twice + twice), whole), (self.redo(redoOf=[]), whole)):
            self.restore(value); self.assertEqual([i for i, _ in self.said()], [i for i, _ in want or whole], value['jobs'])
            if want: self.assertEqual(self.said(), want)
            self.assertNotIn('redoOf', self.store.data['jobs'][0]); self.assertEqual(self.resumed(), [])

    def test_an_edited_question_stays_after_a_restore(self):
        value = self.redo(); value['bots'][0]['messages'][-2]['content'] = '改過的提問'
        self.restore(value); self.assertEqual([m['content'] for m in self.store.data['bots'][0]['messages'] if m['role'] == 'user'], ['改過的提問'])
        self.assertEqual(self.store.data['bots'][0]['messages'][-1]['status'], 'failed'); self.assertEqual(self.resumed(), [])

    def test_the_answer_from_before_is_checked_like_any_message(self):
        value = self.redo(); value['jobs'][0]['redoOf'][0]['attachments'] = [dict(id=A, name='x/../../y.txt', size=1, kind='file'), dict(id='../z', name='z')]
        self.restore(value); self.assertEqual([(a['id'], a['name']) for a in self.store.data['bots'][0]['messages'][0]['attachments']], [(A, 'y.txt')])
        for bad in ('x', [3], [dict(id='m0', role='user', content=['x'])], [dict(id='m0', role={}, content='x')], [dict(id='m0', role='user', content='x', note=3)]):
            with self.assertRaises(ValueError, msg=str(bad)): server.backup_check(self.redo(redoOf=bad))

    def test_the_recovery_keeps_what_the_conversation_file_says_now(self):
        after = dict(id='m3', role='user', content='後來的話')
        for later, want in (([], ['m0', 'm9']), ([after], ['m1', 'm2', 'm3'])):
            server.backup_write(self.store, 'manual', self.redo()); self.store.data['bots'] = self.redo(*later)['bots']; self.store.save(everything=True); self.store.path.write_text('{"bots": [')
            self.store = server.Store(self.store.dir); self.assertEqual([i for i, _ in self.said()], want); self.assertEqual(self.resumed(), [])

    # ---- Zook ended by force at any moment while a copy is put back
    def moments(self, act):
        """The data folder as it was before and after every file that was put in its place while act() ran."""
        real, kept = os.replace, []
        def keep(): kept.append(self.root / ('at%d' % len(kept) + os.urandom(3).hex())); shutil.copytree(str(self.store.dir), str(kept[-1]))
        def replace(*a, **k): keep(); real(*a, **k); keep()
        with mock.patch.object(os, 'replace', replace): act()
        keep(); return kept

    def test_ended_at_any_moment_nothing_starts_and_no_message_is_missing(self):
        now = server.NOW(); task = dict(id='t1', n=1, title='一', status='running', assignee='b1', spec='s', doneWhen='d', deps=[], attempts=[dict(id='a', state='running')])
        plain = data(jobs=[job(status='running')], savedAt=now); plain['bots'][0]['messages'][1]['status'] = 'running'
        plain['groups'][0].update(status='running', runId='x', taskRun=dict(id='r1', status='running', origin='user', hostId='b1', tasks=[task], gates=[]))
        self.assertTrue(server.task_run_ok(plain['groups'][0]['taskRun'])); after = dict(id='m3', role='user', content='後來的話')
        def full(value):
            real = server.ChatFiles.save_main
            def save(store):
                if store is self.store: raise OSError(28, 'full')
                real(store)
            with mock.patch.object(server.ChatFiles, 'save_main', save), self.assertRaises(ValueError): self.restore(value)
        def recover(value): server.Store(self.store.dir)
        for value, want in ((plain, ['m1', 'm2']), (self.redo(), ['m0', 'm9']), (self.redo(after), ['m1', 'm2', 'm3'])):
            for way in (self.restore, full, recover):
                for old in server.backup_list(self.store): server.backup_path(self.store, old['name']).unlink()
                here = data(); here['bots'][0]['messages'] = [dict(id='now', role='user', content='現在的')]; self.store.data.update(here); self.store.save(everything=True)
                if way is recover: server.backup_write(self.store, 'manual', value); self.store.data['bots'] = copy.deepcopy(value['bots']); self.store.save(everything=True); self.store.path.write_text('{"bots": [')
                places = self.moments(lambda: way(copy.deepcopy(value))); self.assertGreater(len(places), 6)
                for at, place in enumerate(places):
                    again = server.Store(place); ran = Resumer(again); ran._resume_all(None)
                    self.assertEqual(ran.began, [], (way, at)); self.assertFalse([j for j in again.data['jobs'] if j['status'] == 'running'])
                    self.assertIn([i for i, _ in self.said(again)], [want] if way is recover else [['now'], want], (way, at))

    def test_this_macs_own_reply_cut_off_goes_on_after_a_start(self):
        self.store.data.update(data(jobs=[job(status='running')])); self.store.data['bots'][0]['messages'][1]['status'] = 'running'; self.store.save(everything=True)
        self.store = server.Store(self.store.dir); self.assertEqual(self.resumed(), ['j1'])
        self.store.data.update(self.redo()); self.store.save(everything=True); self.assertEqual([i for i, _ in self.said(server.Store(self.store.dir))], ['m0', 'm9'])

    # ---- what the window shows
    def test_a_notice_in_a_copy_is_not_taken(self):
        bad = data(); bad['settings']['recovered'] = dict(chatsOnly=True, chats=[dict(name='x', missing='<b>x</b>')])
        self.assertNotIn('recovered', server.backup_check(copy.deepcopy(bad))['settings']); self.restore(bad, 'file'); self.assertFalse(self.store.data['settings'].get('recovered'))
        page = (SERVER.parents[1] / 'frontend/js/39-upkeep.js').read_text(encoding='utf-8')
        for raw in ('${c.missing}', '${r.adopted}'): self.assertNotIn(raw, page)

    # ---- what reaches a CLI's command line
    def test_a_conversation_goes_on_from_what_zook_kept(self):
        self.restore(data()); chat = self.store.data['bots'][0]['chats'][0]
        self.assertNotIn('native', chat); self.assertEqual([m['id'] for m in self.store.data['bots'][0]['messages']], ['m1', 'm2'])

    def test_a_conversation_id_or_model_is_never_an_option(self):
        app = mock.Mock(store=self.store); bot = self.store.data['bots'][0]; server.ensure_chats(bot); chat = bot['chats'][0]
        spot = dict(botId=bot['id'], chatId=chat['id'], features=[], nativeAccess=None)
        for sid, want in (('-cfoo=bar', ''), ('--settings={}', ''), ('.x', ''), ('01-ab:c_d.e', '01-ab:c_d.e')):
            chat['native'] = native(sid)
            with mock.patch.object(server, 'ability_on', lambda *a: True): self.assertEqual(server.App.native_session(app, spot, 'codex', '', None, '/x'), want)
        self.assertEqual(server.cli_session('claude', json.dumps(dict(session_id='-x'))), '')
        bad = data(); bad['bots'][0]['model'] = '--settings=x'; bad['settings'].update(provider='codex', model='-x'); bad['jobs'] = [job(ran=['codex', '-x', ''])]
        got = server.backup_check(bad); self.assertEqual((got['bots'][0]['model'], got['settings']['model'], 'ran' in got['jobs'][0]), ('', '', False))
        self.assertEqual(server.bot_model(self.store, dict(provider='claude', model='-x')), ('claude', ''))  # another Mac's too

    # ---- attachments
    def test_an_attachment_name_stays_inside_the_folder(self):
        up = self.store.dir / 'uploads' / A; up.mkdir(parents=True); (up / 'file').write_bytes(b'abc')
        evil = 'x/../../../../../out/new.txt'; (self.root / 'out').mkdir()
        (up / 'meta.json').write_text(json.dumps(dict(id='../../out', name=evil, size=3, kind='file')))
        self.assertEqual((server.upload_meta(self.store, A)['id'], server.upload_meta(self.store, A)['name']), (A, 'new.txt'))
        placed = server.place_attachments(self.store, 'b1', [dict(id=A, name=evil, size=3, kind='file')])
        self.assertEqual(placed, [self.store.dir / 'workspaces/b1/attachments' / (A[:8] + '-new.txt')]); self.assertEqual(placed[0].read_bytes(), b'abc')
        with server.bot_folder(self.store, 'b1', 'attachments') as fd:
            for name in ('../x', '..', '.', ''):
                with self.assertRaises(OSError): server.write_into_folder(fd, name, io.BytesIO(b'x'))
        self.assertEqual(list((self.root / 'out').iterdir()), [])

    def test_attachments_in_a_copy_are_cleaned_everywhere(self):
        odd = [dict(id=A, name='x/../../y.txt', size=1, kind='file'), dict(id='../z', name='z'), 'odd']
        bad = data(); bad['bots'][0]['messages'][0]['attachments'] = copy.deepcopy(odd)
        bad['groups'][0]['messages'] = [dict(id='g', role='user', content='x', attachments=copy.deepcopy(odd))]
        bad['deletedBots'] = [dict(id='b9', name='舊', chatId='c9', chats=[dict(id='c9')], messages=[dict(id='d', role='user', content='x', attachments=copy.deepcopy(odd))])]
        got = server.backup_check(bad)
        for m in (got['bots'][0]['messages'][0], got['groups'][0]['messages'][0], got['deletedBots'][0]['messages'][0]): self.assertEqual([(a['id'], a['name']) for a in m['attachments']], [(A, 'y.txt')])
        self.assertEqual(server.backup_check(data())['bots'][0]['messages'][0]['attachments'], data()['bots'][0]['messages'][0]['attachments'])  # an ordinary one is as it was

    # ---- Skills whose files are gone
    def test_a_skill_without_its_file_is_left_out_and_named(self):
        folder = self.store.dir / 'skills' / 'here'; folder.mkdir(parents=True); (folder / 'SKILL.md').write_text('---\nname: 在\n---\n')
        more = self.restore(data(skills=[dict(id='s1', name='在', folder='here', origin='custom'), dict(id='s2', name='不在', folder='gone', origin='custom')]))[2]
        self.assertEqual([s['name'] for s in self.store.data['skills']], ['在']); self.assertEqual(more['skillsLost'], ['不在'])

    def test_the_recovery_from_a_copy_names_them_too(self):
        folder = self.store.dir / 'skills' / 'here'; folder.mkdir(parents=True); (folder / 'SKILL.md').write_text('---\nname: 在\n---\n')
        server.backup_write(self.store, 'manual', data(skills=[dict(id='s1', name='在', folder='here', origin='custom')] + [dict(id='g%d' % n, name='不在%d' % n, folder='gone%d' % n, origin='custom') for n in range(8)]))
        self.store.path.write_text('{"bots": ['); got = server.Store(self.store.dir).data
        self.assertEqual([s['name'] for s in got['skills']], ['在']); self.assertEqual(got['settings']['recovered']['skillsLost'], ['不在%d' % n for n in range(8)])
        page = (SERVER.parents[1] / 'frontend/js/39-upkeep.js').read_text(encoding='utf-8'); self.assertIn('r.skillsLost', page); self.assertNotIn('backupNames(done.skillsLost)', page)


if __name__ == '__main__': unittest.main()
