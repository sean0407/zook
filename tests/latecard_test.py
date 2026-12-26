# -*- coding: utf-8 -*-
"""#404: the card of zook_update_bot stays after the Bot's reply ends, and Zook itself makes the change when the user allows it."""
import copy, importlib.util, json, os, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


m = load('zook_server_for_latecard', ROOT / 'backend/server.py')
runtime = load('zook_runtime_for_latecard', ROOT / 'backend/runtime.py')


class LateCardTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = m.Store(Path(self.temp.name) / 'data')
        self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'local-token')
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        self.addCleanup(self.app.server_close); self.addCleanup(self.app.shutdown)
        self.store.data['autoStatus'] = {'codex': dict(signedIn=True, billed=False, checkedAt=time.time())}
        for p in (mock.patch.object(m, 'find_cli', return_value='/bin/true'), mock.patch.object(m, 'refresh_auto_status', lambda store, wait=False: None)):
            p.start(); self.addCleanup(p.stop)
        with self.store.lock:
            self.admin = next(b for b in self.store.data['bots'] if b.get('isAdmin')); m.ensure_chats(self.admin)
            writer = next(b for b in self.store.data['bots'] if not b.get('isAdmin')); writer.update(name='文案', jobTitle='舊')
            self.writer_id = writer['id']
            for i in range(17): self.store.data['bots'].append(dict(copy.deepcopy(writer), id='b%d' % i, name='員工%d' % i, messages=[], chats=[]))
        self.job = self.reply()

    def reply(self, **extra):
        job = dict(dict(id=m.ID(), botId=self.admin['id'], chatId=self.admin['chatId'], messageId='x', status='running', createdAt=m.NOW(), toolCalls=[], approvals=[]), **extra)
        with self.store.lock: self.store.data['jobs'].append(job)
        return job

    def ask(self, args, job=None):
        job = job or self.job
        schema, handler, need = next(t for t in self.app.app_tools(self.admin, runtime, job_id=job['id']) if t[0]['name'] == 'zook_update_bot')
        s = runtime.RuntimeSession([], ['builtin:workspace'], True, self.temp.name, lambda *a: self.app.approve(job['id'], *a), lambda e: self.app.record_event(job['id'], e),
                                   inventory={'skills': [], 'mcp': [], '_private': {'skills': {}, 'mcp': {}}}, extra_tools=[(schema, handler, need)], permission_mode='bypass')
        self.addCleanup(s.close)
        return s.call('zook_update_bot', args)

    def title(self, ident=None): return self.store.find('bots', ident or self.writer_id).get('jobTitle')
    def names(self): return [b['name'] for b in self.store.data['bots'] if not b.get('isAdmin')]
    def end(self, status='completed'):
        with self.store.lock: self.job['status'] = status; self.app.expire_job(self.job['id'])

    def press(self, approval, decision='approve'):
        req = urllib.request.Request('http://127.0.0.1:%d/api/approvals/%s' % (self.app.server_port, approval['id']), json.dumps({'decision': decision}).encode(),
                                     {'Content-Type': 'application/json', 'Authorization': 'Bearer local-token'})
        try: return urllib.request.urlopen(req, timeout=10).status
        except urllib.error.HTTPError as exc: return exc.code

    def test_a_card_stays_up_when_what_it_belongs_to_could_not_be_deleted(self):
        """Only a card that was still up: one already answered or gone stays so. It works once."""
        group = dict(id='g1', name='小組', botIds=[self.admin['id'], self.writer_id], hostId='', mode='free', messages=[], status='idle', runId=None, activeJobId=None)
        with self.store.lock: self.store.data['groups'] = [group]
        self.end()
        for n, (path, where) in enumerate((('/api/bots/' + self.admin['id'], {}), ('/api/bots/%s/chats/%s' % (self.admin['id'], self.job['chatId']), {}), ('/api/groups/g1', dict(groupId='g1', chatId=None)))):
            with self.subTest(path):
                job = self.reply(**dict(dict(chatId=self.job['chatId']), **where)); args = {'bots': [{'bot_name': '文案', 'jobTitle': '第%d' % n}]}
                self.ask(dict(bots=[{'bot_name': '文案', 'jobTitle': '不要'}]), job); refused = job['approvals'][0]; self.assertEqual(self.press(refused, 'deny'), 200)
                self.ask(dict(bots=[{'bot_name': '文案', 'jobTitle': '過期'}]), job); gone = job['approvals'][1]
                self.ask(args, job); card = job['approvals'][2]
                with self.store.lock: gone['status'] = 'expired'; job['toolCalls'] = [dict(id=card['toolCallId'], status='completed')]; job['status'] = 'completed'; self.app.expire_job(job['id'])
                with mock.patch.object(self.store, 'save_main', side_effect=OSError(28, 'full')): self.assertEqual(self.send('DELETE', path), 500)
                self.assertEqual([a['status'] for a in job['approvals']], ['denied', 'expired', 'pending']); self.assertEqual(job['toolCalls'][0]['status'], 'completed')
                self.assertEqual((self.press(refused), self.press(gone)), (409, 409)); self.assertNotEqual(self.title(), '第%d' % n)
                with mock.patch.object(m, 'update_bots_apply', side_effect=m.update_bots_apply) as made: self.assertEqual((self.press(card), self.press(card)), (200, 409))
                self.assertEqual((made.call_count, self.title()), (1, '第%d' % n))
        self.assertEqual(self.send('DELETE', '/api/groups/g1'), 200)

    def send(self, method, path):
        req = urllib.request.Request('http://127.0.0.1:%d%s' % (self.app.server_port, path), None, {'Authorization': 'Bearer local-token'}, method=method)
        try: return urllib.request.urlopen(req, timeout=10).status
        except urllib.error.HTTPError as exc: return exc.code

    def test_the_bot_goes_on_at_once_and_the_change_is_made_after_its_reply_ended(self):
        args = {'bots': [{'bot_name': n, 'jobTitle': '新'} for n in self.names()]}
        self.assertGreater(len(args['bots']), 10)  # more than ten fit on one card
        started = time.monotonic(); said = self.ask(args)
        self.assertLess(time.monotonic() - started, 5); self.assertFalse(said.get('isError'))
        self.assertIn('還沒有修改', said['content'][0]['text']); self.assertEqual(self.title(), '舊')
        card = self.job['approvals'][0]; self.end()
        self.assertEqual(card['status'], 'pending')
        with self.store.lock:
            self.assertEqual([a['id'] for a in m.mobile_bot(self.store, self.admin)['approvals']], [card['id']])  # on the phone too
            self.assertEqual(len(m.activity_waiting(self.store)), 1)
        self.assertEqual(self.press(card), 200)
        self.assertEqual({self.title(b['id']) for b in self.store.data['bots'] if not b.get('isAdmin')}, {'新'})
        self.assertIn('已照你核准的卡片修改 %d 個 Bot' % len(args['bots']), self.admin['messages'][-1]['content'])
        self.assertEqual((card['status'], self.job['toolCalls'][0]['status']), ('approved', 'completed'))
        self.assertEqual(self.press(card), 409)  # once only

    def test_refused(self):
        self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}); self.end(); card = self.job['approvals'][0]
        self.assertEqual(self.press(card, 'deny'), 200)
        self.assertEqual((self.title(), card['status'], self.job['toolCalls'][0]['status']), ('舊', 'denied', 'denied'))

    def test_survives_a_restart_and_slimming(self):
        self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}); self.end()
        with self.store.lock:
            for _ in range(200): self.store.data['jobs'].append(dict(id=m.ID(), botId=self.admin['id'], messageId='', status='completed', createdAt=m.NOW(), toolCalls=[], approvals=[]))
            m.trim_jobs(self.store); self.store.save()
        again = m.Store(Path(self.temp.name) / 'data')
        self.assertEqual(again.find('jobs', self.job['id'])['approvals'][0]['status'], 'pending')

    def test_stopping_the_reply_takes_the_card_down(self):
        self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]})
        with self.store.lock: self.app.cancel_job(self.job)
        self.assertEqual((self.job['approvals'][0]['status'], self.job['toolCalls'][0]['status']), ('expired', 'denied'))
        self.assertEqual(self.press(self.job['approvals'][0]), 409); self.assertEqual(self.title(), '舊')

    def test_a_stop_cut_short_by_a_crash_still_ends_the_card(self):
        self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]})
        with self.store.lock: self.job['status'] = 'cancelled'; self.store.save()
        self.assertEqual(self.press(self.job['approvals'][0]), 409); self.assertEqual(self.title(), '舊')
        self.assertEqual(m.Store(Path(self.temp.name) / 'data').find('jobs', self.job['id'])['approvals'][0]['status'], 'expired')
        self.assertEqual(m.Store(Path(self.temp.name) / 'data').find('jobs', self.job['id'])['toolCalls'][0]['status'], 'denied')

    def test_a_deleted_conversation_takes_its_card_along(self):
        self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}); self.end()
        req = urllib.request.Request('http://127.0.0.1:%d/api/bots/%s/chats/%s' % (self.app.server_port, self.admin['id'], self.admin['chatId']), method='DELETE', headers={'Authorization': 'Bearer local-token'})
        self.assertEqual(urllib.request.urlopen(req, timeout=10).status, 200)
        self.assertEqual(self.press(self.job['approvals'][0]), 409); self.assertEqual(self.title(), '舊')

    def delete(self, path):
        req = urllib.request.Request('http://127.0.0.1:%d/api/%s' % (self.app.server_port, path), method='DELETE', headers={'Authorization': 'Bearer local-token'})
        return urllib.request.urlopen(req, timeout=10).status

    def test_a_deleted_group_or_bot_takes_its_card_along(self):
        with self.store.lock: self.store.data['groups'].append(dict(id='g', name='群', botIds=[self.admin['id'], self.writer_id], messages=[], status='idle'))
        self.job.update(groupId='g', chatId=None); self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}); self.end()
        own = self.reply(); self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '另一個'}]}, own); own['status'] = 'completed'
        self.assertEqual(self.delete('groups/g'), 200)
        self.assertEqual((self.job['approvals'][0]['status'], own['approvals'][0]['status']), ('expired', 'pending'))
        self.assertEqual(self.delete('bots/' + self.admin['id']), 200); self.assertEqual(own['approvals'][0]['status'], 'expired')

    def test_the_same_bot_edited_meanwhile_is_not_overwritten(self):
        self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}); self.end()
        with self.store.lock: self.store.find('bots', self.writer_id)['jobTitle'] = '使用者改的'
        self.press(self.job['approvals'][0]); self.assertEqual(self.title(), '使用者改的')
        self.assertIn('沒有修改任何 Bot', self.admin['messages'][-1]['content'])

    def test_the_card_is_settled_in_the_same_save_as_the_change(self):
        self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}); self.end(); seen = []; save = self.store.save
        with mock.patch.object(self.store, 'save', lambda *a, **k: (seen.append((self.title(), self.job['approvals'][0]['status'])), save(*a, **k))[1]): self.press(self.job['approvals'][0])
        self.assertNotIn(('新', 'pending'), seen); self.assertIn(('新', 'approved'), seen)

    def test_a_failed_save_changes_nothing(self):
        self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}); self.end(); card = self.job['approvals'][0]
        with self.store.lock, mock.patch.object(self.store, 'save', side_effect=OSError('disk')): m.kept_decide(self.app, self.job, card, True)
        self.assertEqual((self.title(), card['status']), ('舊', 'expired'))

    def test_the_phone_shows_new_instructions_in_full(self):
        self.ask({'bots': [{'bot_name': '文案', 'instructions': '第一行\n' + '長' * 3000 + '尾'}]}); self.end()
        with self.store.lock: self.assertIn('長' * 3000 + '尾', m.mobile_bot(self.store, self.admin)['approvals'][0]['text'])

    def test_said_in_the_group_it_was_asked_in(self):
        with self.store.lock: self.store.data['groups'].append(dict(id='g', name='群', botIds=[self.admin['id'], self.writer_id], messages=[], status='idle'))
        self.job.update(groupId='g', chatId=None); self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}); self.end()
        self.press(self.job['approvals'][0])
        self.assertEqual((self.title(), self.store.find('groups', 'g')['messages'][-1]['role']), ('新', 'system'))

    def test_what_changed_since_is_not_overwritten(self):
        self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}); self.end(); card = self.job['approvals'][0]
        with self.store.lock:
            self.store.data['bots'] = [b for b in self.store.data['bots'] if b['id'] != self.writer_id] + [dict(self.store.find('bots', 'b0'), id='impostor', name='文案', jobTitle='別人', messages=[], chats=[])]
        self.assertEqual(self.press(card), 200)
        self.assertEqual((self.title('impostor'), card['status']), ('別人', 'expired'))
        self.assertIn('沒有修改任何 Bot', self.admin['messages'][-1]['content'])

    def test_an_asker_no_longer_admin_changes_nothing(self):
        self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}); self.end()
        with self.store.lock: self.admin['isAdmin'] = False
        self.press(self.job['approvals'][0]); self.assertEqual(self.title(), '舊')

    def test_no_card_for_what_cannot_be_done_or_shown(self):
        self.assertTrue(self.ask({'bots': [{'bot_name': '沒有這個人', 'jobTitle': '新'}]}).get('isError'))
        self.assertTrue(self.ask({'bots': [{'bot_name': '文案', 'instructions': 'https://u:secretpw@example.com/x'}]}).get('isError'))  # the card would hide part of it
        self.assertEqual(self.job['approvals'], [])
        plan = self.reply(plan=True)
        self.assertTrue(self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}, plan).get('isError'))  # 先規劃
        self.assertEqual([a['status'] for a in plan['approvals']], ['denied'])

    def test_asked_twice_is_one_card_and_a_few_at_most(self):
        for _ in range(3): self.assertFalse(self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新'}]}).get('isError'))
        self.assertEqual(len(self.job['approvals']), 1)
        self.assertEqual([c['status'] for c in self.job['toolCalls']], ['waiting_approval', 'completed', 'completed'])
        for i in range(m.KEPT_PER_BOT - 1): self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '新%d' % i}]})
        self.assertTrue(self.ask({'bots': [{'bot_name': '文案', 'jobTitle': '太多'}]}).get('isError'))


if __name__ == '__main__':
    unittest.main()
