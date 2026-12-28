# -*- coding: utf-8 -*-
"""L8: a paired phone confirms the host's plan, answers a decision and presses 繼續, each only for what its screen shows.
Everything else about a group's work stays on the Mac. It also sees the questions already answered on the Mac."""
import base64, http.client, importlib.util, json, os, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location('zook_mobile_decide', Path(__file__).resolve().parents[1] / 'backend/server.py'); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
PHONE, OTHER = 'a' * 32, 'b' * 32


class MobileDecide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); keys = Path(self.tmp.name) / 'keys'; keys.mkdir()
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1', 'ZOOK_SECRETS_DIR': str(keys), 'ZOOK_SKIP_UPDATE_CHECK': '1'}); env.start(); self.addCleanup(env.stop)
        self.store = m.Store(Path(self.tmp.name) / 'data'); self.app = m.App(('127.0.0.1', 0), self.store, self.tmp.name, 'mac'); self.app.bridge_token = 'bridge'
        threading.Thread(target=self.app.serve_forever, daemon=True).start(); self.addCleanup(self.app.server_close); self.addCleanup(self.app.shutdown)
        self.poked = []; p = mock.patch.object(self.app, 'task_poke', side_effect=self.poked.append); p.start(); self.addCleanup(p.stop)
        self.started = []; p = mock.patch.object(self.app, 'start_group', side_effect=lambda group, *a: self.started.append(group['id']) or 'new-run'); p.start(); self.addCleanup(p.stop)
        self.bot = self.store.data['bots'][0]; self.store.data['remoteDevices'] = [dict(id=x, name='iPhone', createdAt=m.NOW(), lastSeenAt=m.NOW()) for x in (PHONE, OTHER)]
        self.group = dict(id='g1', name='企劃組', botIds=[b['id'] for b in self.store.data['bots'][:2]], messages=[], status='running', runId='r1', createdAt=m.NOW()); self.store.data['groups'].append(self.group)
        self.run = m.task_new_run('做一份企劃', self.bot['id'], 'user'); self.run.update(groupRunId='r1', awaitingConfirm=True); self.group['taskRun'] = self.run
        self.run['tasks'] = [self.task(1), self.task(2, changes='external', spec='字' * 6000)]

    def task(self, n, **more):
        return dict(dict(id='t%d' % n, n=n, title='工作 %d' % n, spec='寫好第 %d 段' % n, doneWhen='有三個重點', assignee=self.bot['id'], deps=[], status='ready', attempts=[], changes='files', confirmed=False), **more)

    def gate(self, **more):
        item = dict(dict(id='q1', question='用哪個方案？', options=['A 方案', 'B 方案'], tasks=[1], status='pending', createdAt=m.NOW(), since=9e9), **more)
        self.run['gates'] = [item]; return item

    def pause(self, **more):
        self.group.update(status='idle', runId=None); self.group.pop('taskRun'); self.group['paused'] = dict(dict(kind='steps', steps=[], runId='r1'), **more)

    def req(self, path, body, device=PHONE, raw=None, method='POST'):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=10)
        conn.request(method, path, None if method == 'GET' else raw if raw is not None else json.dumps(body).encode(), {'Authorization': 'Bearer bridge', 'X-Zook-Device': device} if device else {'Authorization': 'Bearer mac'})
        resp = conn.getresponse(); out = json.loads(resp.read()); conn.close(); return resp.status, out

    def view(self): return self.req('/api/mobile/groups/g1', None, method='GET')[1]['awaiting']
    def answer(self, option, device=PHONE, **more): return self.req('/api/groups/g1/gates/q1', dict(dict(answer=option, mark=m.mobile_gate(self.run['gates'][0])['mark']), **more), device=device)
    def confirm(self, **more): plan = self.view()['plan']; return self.req('/api/groups/g1/tasks/confirm', dict(dict(tasks=[t['id'] for t in plan['tasks']], mark=plan['mark']), **more))

    def test_only_three_more_paths(self):
        for path in ('/api/groups/g/tasks/confirm', '/api/groups/g/gates/q', '/api/groups/g/continue'):
            self.assertTrue(m.device_may('POST', path), path)
            for method in ('GET', 'PATCH', 'DELETE'): self.assertFalse(m.device_may(method, path), (method, path))
        for path in ('/api/groups/g/tasks/t/retry', '/api/groups/g/tasks/t/accept', '/api/groups/g/tasks/t', '/api/groups/g/tasks/confirm/', '/api/groups/g/tasks/confirm/retry', '/api/groups/g/gates/q/x', '/api/groups/g/gates', '/api/groups/g/continue/x', '/api/groups/g/files', '/api/chat/resume'):
            self.assertFalse(m.device_may('POST', path), path)
        for path in ('/api/groups/g1/tasks/t1/retry', '/api/groups/g1/tasks/t1/accept'): self.assertEqual(self.req(path, {})[0], 403, path)
        self.assertEqual(self.req('/api/groups/g1', {'name': 'x'}, method='PATCH')[0], 403)

    def test_the_plan_is_shown_and_confirmed(self):
        plan = self.view()['plan']; first, second = plan['tasks']
        self.assertEqual((first['title'], first['who'], first['does'], first['spec'], first['doneWhen'], first['cut']), ('工作 1', self.bot['name'], '會改檔案', '寫好第 1 段', '有三個重點', False))
        self.assertEqual(second['does'], '會對外動作'); self.assertFalse(second['cut']); self.assertEqual(second['spec'], '字' * 6000); self.assertIsNone(plan['blocked'])
        self.assertEqual(self.confirm(), (200, {'ok': True})); self.assertTrue(all(t['confirmed'] for t in self.run['tasks'])); self.assertEqual(self.poked, ['g1'])
        self.assertIsNone(self.view()['plan']); self.assertEqual(self.req('/api/groups/g1/tasks/confirm', dict(tasks=['t1', 't2'], mark=plan['mark']))[0], 409)  # sent again

    def test_a_plan_changed_since_is_not_confirmed(self):
        plan = self.view()['plan']; body = dict(tasks=['t1', 't2'], mark=plan['mark'])
        self.run['tasks'][1]['spec'] = '字' * 5999 + '改'  # the same tasks, other words
        self.assertEqual(self.req('/api/groups/g1/tasks/confirm', body)[0], 409)
        self.run['tasks'].append(self.task(3)); self.assertEqual(self.req('/api/groups/g1/tasks/confirm', dict(body, mark=self.view()['plan']['mark']))[0], 409)
        for mark in (None, '', 5): self.assertEqual(self.req('/api/groups/g1/tasks/confirm', dict(tasks=['t1', 't2', 't3'], mark=mark))[0], 409, mark)
        self.assertFalse(any(t['confirmed'] for t in self.run['tasks'])); self.assertEqual(self.req('/api/groups/g1/tasks/confirm', dict(tasks=['t1', 't2', 't3']), device=None)[0], 200)  # the Mac's own page names no mark

    def test_a_plan_not_shown_whole_is_confirmed_only_on_the_mac(self):
        for name, tasks in (('one long task', [self.task(1, spec='字' * 6001)]), ('long together', [self.task(n, spec='字' * 6000) for n in range(1, 7)]), ('a long condition', [self.task(1, doneWhen='字' * 6001)]), ('a long title', [self.task(1, title='字' * 40000)])):
            self.run.update(tasks=tasks, awaitingConfirm=True); plan = self.view()['plan']; self.assertEqual(plan['blocked'], '內容較長，請到 Mac 上看完再確認。', name)
            self.assertLessEqual(sum(len(str(v)) for t in plan['tasks'] for v in t.values()), m.MOBILE_PLAN + 100 * len(tasks), name)
            status, out = self.confirm(); self.assertEqual((status, '請到 Mac 上' in out['error']), (409, True), name); self.assertFalse(any(t['confirmed'] for t in self.run['tasks']), name)
            self.assertEqual(self.req('/api/groups/g1/tasks/confirm', dict(tasks=[t['id'] for t in tasks]), device=None)[0], 200, name)

    def test_every_word_and_field_of_the_plan_is_in_its_mark(self):
        first = self.view()['plan']; body = dict(tasks=['t1', 't2'], mark=first['mark']); was = self.bot['name']; self.bot['name'] = '新名字'
        self.assertEqual(self.req('/api/groups/g1/tasks/confirm', body)[0], 409); self.assertEqual(self.view()['plan']['tasks'][0]['who'], '新名字'); self.bot['name'] = was
        self.assertEqual(self.view()['plan']['mark'], first['mark']); t = self.run['tasks'][0]
        for k, v in dict(kind='code', changes='none', deps=[2], gate='q9', check=True, parent=2, depth=2, decisions=[['選哪個', 'A']], redo='重寫').items():
            before = dict(t); t[k] = v; self.assertEqual(self.req('/api/groups/g1/tasks/confirm', body)[0], 409, k); t.clear(); t.update(before)
        t['status'] = 'pending'; self.assertEqual(self.req('/api/groups/g1/tasks/confirm', body)[0], 200)  # only its turn in the line

    def test_what_cannot_be_told_is_confirmed_only_on_the_mac(self):
        for changes in ('teleport', '', None, ['files'], 'missing'):
            t = self.run['tasks'][0]; t['changes'] = changes
            if changes == 'missing': del t['changes']
            plan = self.view()['plan']; self.assertEqual((plan['tasks'][0]['does'], plan['blocked']), ('看不出會做什麼', '看不出會做什麼，請到 Mac 上確認。'), changes)
            self.assertEqual(self.confirm()[0], 409, changes); self.assertFalse(any(x['confirmed'] for x in self.run['tasks']))
        self.assertEqual(self.req('/api/groups/g1/stop', {'mark': plan['mark']})[0], 200); self.assertEqual(self.group['status'], 'idle')

    def test_the_plans_stop_ends_only_the_plan_shown(self):
        self.run['tasks'][0]['spec'] = '字' * 7000; mark = self.view()['plan']['mark']; stop = lambda body, device=PHONE: self.req('/api/groups/g1/stop', body, device=device)[0]
        for wrong in ('0' * 32, None, ''): self.assertEqual(stop({'mark': wrong}), 409, wrong)
        self.run['id'] = 'next'; self.assertEqual(stop({'mark': mark}), 409); self.assertEqual((self.group['status'], self.run['status']), ('running', 'running'))  # a later round
        self.run['awaitingConfirm'] = False; self.assertEqual(stop({'mark': mark}), 409); self.assertEqual(self.group['status'], 'running'); self.run['awaitingConfirm'] = True
        now = self.view()['plan']['mark']; real = m.remote_device
        def once(*a): found = real(*a); self.store.data['remoteDevices'] = [d for d in self.store.data['remoteDevices'] if d['id'] != PHONE]; return found
        with mock.patch.object(m, 'remote_device', side_effect=once): self.assertEqual(stop({'mark': now}), 401)
        self.assertEqual(self.group['status'], 'running'); self.assertEqual(stop({'mark': now}, OTHER), 200); self.assertEqual((self.group['status'], self.run['status']), ('idle', 'stopped'))  # a long plan too

    def test_an_older_phones_stop_is_as_before(self):
        self.assertEqual(self.req('/api/groups/g1/stop', {})[0], 200); self.assertEqual(self.group['status'], 'idle')

    def once(self):
        """Revoked after the first check of a request, before the change it asks for."""
        real = m.remote_device
        def looked(*a): found = real(*a); self.store.data['remoteDevices'] = [d for d in self.store.data['remoteDevices'] if d['id'] != PHONE]; return found
        return mock.patch.object(m, 'remote_device', side_effect=looked)

    def test_a_plain_stop_from_a_phone_revoked_meanwhile_is_refused(self):
        for raw in (b'{}', b''):
            self.store.data['remoteDevices'] = [dict(id=PHONE, name='iPhone', createdAt=m.NOW(), lastSeenAt=m.NOW())]
            with self.once(): self.assertEqual(self.req('/api/groups/g1/stop', None, raw=raw)[0], 401, raw)
            self.assertEqual((self.group['status'], self.run['status']), ('running', 'running'), raw)
        self.assertEqual(self.req('/api/groups/g1/stop', None, raw=b'', device=OTHER)[0], 401); self.store.data['remoteDevices'] = [dict(id=OTHER, name='iPhone', createdAt=m.NOW(), lastSeenAt=m.NOW())]
        self.assertEqual(self.req('/api/groups/g1/stop', None, raw=b'', device=OTHER)[0], 200); self.assertEqual(self.group['status'], 'idle')

    def test_nothing_a_phone_does_outlives_its_pairing(self):
        # Every change a phone may ask for, revoked while it waited for the lock: 401, and Zook's data is as it was.
        bot = self.bot; self.store.data['schedules'] = [dict(id='s1', name='x', content='x', botId=bot['id'], on=True, kind='daily', time='09:00')]
        job = dict(id='j1', botId=bot['id'], status='running', messageId='m1', approvals=[dict(id='ap', name='shell', status='pending', text='x')], questions=[dict(id='qu', question='?', status='pending')], toolCalls=[]); self.store.data['jobs'].append(job)
        bot['queue'] = [dict(id='w1', content='x', createdAt=m.NOW())]; m.ensure_chats(bot); chat = bot['chatId']; bots = len(self.store.data['bots'])
        asks = [('POST', '/api/jobs/j1/cancel', {}), ('POST', '/api/approvals/ap', {'decision': 'approve'}), ('POST', '/api/questions/qu', {'answer': 'x'}), ('POST', '/api/chat', {'botId': bot['id'], 'content': '嗨'}),
                ('DELETE', '/api/bots/%s/queue/w1' % bot['id'], None), ('POST', '/api/groups/g1/messages', {'content': '嗨'}), ('POST', '/api/groups/g1/stop', {}), ('POST', '/api/stop-all', {}), ('POST', '/api/quota/auto', {'every': 15}),
                ('POST', '/api/mobile/bots', {'name': '新的'}), ('POST', '/api/mobile/schedules/s1', {'action': 'delete'}), ('POST', '/api/mobile/photos', {'data': '/9j/'}), ('POST', '/api/mobile/bots/%s/chats' % bot['id'], {'new': True}),
                ('POST', '/api/groups/g1/tasks/confirm', {}), ('POST', '/api/groups/g1/gates/q1', {}), ('POST', '/api/groups/g1/continue', {})]
        changing = [pattern for method, pattern in m.DEVICE_ALLOWED if method != 'GET']
        self.assertEqual([p for p in changing if not any(m.re.fullmatch(p, path) for method, path, _ in asks)], [], 'a new one belongs here too')
        said = len(bot['messages'])
        for method, path, body in asks:
            self.store.data['remoteDevices'] = [dict(id=PHONE, name='iPhone', createdAt=m.NOW(), lastSeenAt=m.NOW())]
            with self.once(): self.assertEqual(self.req(path, body, method=method)[0], 401, path)
        self.assertEqual((job['status'], job['approvals'][0]['status'], job['questions'][0]['status']), ('running', 'pending', 'pending')); self.assertEqual(self.group['status'], 'running'); self.assertEqual(self.group['messages'], [])
        self.assertEqual((len(bot['messages']), len(bot['queue']), bot['chatId'], len(self.store.data['bots']), len(self.store.data['schedules'])), (said, 1, chat, bots, 1)); self.assertFalse((self.store.dir / 'uploads').exists() and list((self.store.dir / 'uploads').iterdir()))

    def late(self, meanwhile, **patches):
        """A phone's message that has heard 202 and still waits for its turn; `meanwhile` happens, then it goes on to its end."""
        go, over, real = threading.Event(), threading.Event(), m.chat_take
        def take(*a):
            try: real(*a)
            finally: over.set()
        m.ensure_chats(self.bot); held = [mock.patch.object(m, 'SEND_ANSWER_WAIT', 0.05), mock.patch.object(m, 'chat_take', take), mock.patch.object(m, 'send_order_wait', lambda *a: go.wait(10))] + [mock.patch.object(m, k, v) for k, v in patches.items()]
        for p in held: p.start()
        try:
            self.assertEqual(self.req('/api/chat', {'botId': self.bot['id'], 'content': '晚到的訊息'}), (202, {'accepted': True})); before = json.dumps(self.bot, ensure_ascii=False)
            with self.store.lock: meanwhile()
            go.set(); self.assertTrue(over.wait(10)); return before, json.dumps(self.bot, ensure_ascii=False)
        finally:
            go.set()
            for p in held: p.stop()

    def revoke(self): self.store.data['remoteDevices'] = [d for d in self.store.data['remoteDevices'] if d['id'] != PHONE]

    def test_a_message_told_accepted_leaves_nothing_once_the_phone_is_revoked(self):
        def broken(*a, **k): raise RuntimeError('x')
        def both(): self.revoke(); m.stop_all(self.app, self.store)
        for name, meanwhile, patches in (('revoked', self.revoke, {}), ('revoked and everything stopped', both, {}), ('revoked, and it failed before its turn', self.revoke, {'inventory_for': broken})):
            self.store.data['remoteDevices'] = [dict(id=PHONE, name='iPhone', createdAt=m.NOW(), lastSeenAt=m.NOW())]
            with mock.patch('traceback.print_exc'): before, after = self.late(meanwhile, **patches)
            self.assertEqual(before, after, name)
        self.store.data['remoteDevices'] = [dict(id=PHONE, name='iPhone', createdAt=m.NOW(), lastSeenAt=m.NOW())]
        after = self.late(lambda: m.stop_all(self.app, self.store))[1]; self.assertIn('晚到的訊息', after); self.assertIn('這則訊息沒有送出', after)  # still paired: it hears why, as before

    def test_a_photo_is_kept_only_while_its_phone_is_paired(self):
        photo = {'data': base64.b64encode(b'\xff\xd8\xff' + b'x' * 50).decode()}; real = m.mobile_photo; root = self.store.dir / 'uploads'
        kept = lambda: sorted(p.name for p in root.iterdir()) if root.exists() else []
        def late(*a): self.revoke(); return real(*a)  # after every check made before it
        with mock.patch.object(m, 'mobile_photo', late): self.assertEqual(self.req('/api/mobile/photos', photo)[0], 401)
        self.assertEqual(kept(), [])
        with mock.patch.object(m.os, 'rename', side_effect=OSError('full')): self.assertEqual(self.req('/api/mobile/photos', photo, device=OTHER)[0], 500)
        self.assertEqual(kept(), []); self.assertEqual(self.req('/api/mobile/photos', {'data': 'eA=='}, device=OTHER)[0], 400); self.assertEqual(kept(), [])
        status, out = self.req('/api/mobile/photos', photo, device=OTHER); self.assertEqual((status, kept()), (201, [out['id']])); self.assertEqual(m.upload_meta(self.store, out['id'])['size'], 53)

    def test_a_phone_slow_to_take_its_answer_holds_up_nothing(self):
        self.store.data['schedules'] = [dict(id='s1', name='x', content='x', botId=self.bot['id'], on=True, kind='daily', time='09:00')]; m.ensure_chats(self.bot); real = m.Handler.respond
        for path, body in (('/api/mobile/schedules/s1', {'action': 'pause'}), ('/api/mobile/bots/%s/chats' % self.bot['id'], {'new': True}), ('/api/quota/auto', {'every': 15})):
            writing, read, said = threading.Event(), threading.Event(), []
            def slow(handler, *a, **k): writing.set(); read.wait(10); return real(handler, *a, **k)
            with mock.patch.object(m.Handler, 'respond', slow):
                phone = threading.Thread(target=lambda: said.append(self.req(path, body)[0])); phone.start()
                try:
                    self.assertTrue(writing.wait(10), path); self.assertTrue(self.lock_free(), path)
                finally: read.set(); phone.join(10)
            self.assertEqual(said, [200], path)
        self.assertFalse(self.store.data['schedules'][0]['on'])

    def lock_free(self):
        """The Mac's own work gets Zook's data within a second."""
        got = threading.Event()
        def take():
            with self.store.lock: got.set()
        threading.Thread(target=take, daemon=True).start(); return got.wait(1)

    def test_a_decision_opened_again_is_not_answered_from_an_old_screen(self):
        item = self.gate(); old = self.view()['gates'][0]['mark']; self.assertEqual(len(old), 32); self.assertEqual(self.view()['gates'][0]['mark'], old)
        item.update(status='timeout'); item.update(status='pending', since=9e9 + 1)  # 重試 on the Mac: the same id, asked again (taskcheck.py)
        self.assertNotEqual(self.view()['gates'][0]['mark'], old); status, out = self.answer('A 方案', mark=old); self.assertEqual((status, '請重新整理' in out['error']), (409, True)); self.assertEqual(item['status'], 'pending')
        for more in (dict(question='換一題？'), dict(options=['A 方案', 'C 方案']), dict(tasks=[1, 2])):
            now = self.view()['gates'][0]['mark']; before = dict(item); item.update(more); self.assertEqual(self.answer('A 方案', mark=now)[0], 409, more); item.clear(); item.update(before)
        for mark in (None, '', 5): self.assertEqual(self.answer('A 方案', mark=mark)[0], 409, mark)
        self.assertEqual(self.req('/api/groups/g1/gates/q1', {'answer': 'A 方案'})[0], 409); self.assertEqual(item['status'], 'pending')  # none named: no app without it has the buttons
        self.assertEqual(self.answer('A 方案')[0], 200); self.assertEqual(item['answer'], 'A 方案')
        again = self.gate(); self.assertEqual(self.req('/api/groups/g1/gates/q1', {'answer': 'A 方案'}, device=None)[0], 200); self.assertEqual(again['status'], 'answered')  # the Mac's own page names none

    def test_a_pause_says_why(self):
        self.pause(why='主持人 小美 一直在其他對話中工作，討論先停在這裡；等它有空，在 Mac 或手機上按「繼續」再往下做。')
        self.assertEqual(self.view()['resume']['text'], '主持人 小美 一直在其他對話中工作，討論先停在這裡。'); self.assertEqual(self.req('/api/groups/g1/continue', {'runId': 'r1'})[0], 202)
        self.group['paused'] = dict(runId='r1'); self.assertIn('回合上限', self.view()['resume']['text'])

    def test_a_decision_is_made_from_its_options(self):
        item = self.gate(); shown = self.view()['gates']; self.assertEqual([(g['id'], g['question'], g['options'], g['note']) for g in shown], [('q1', '用哪個方案？', ['A 方案', 'B 方案'], '等這個決定的工作：1')])
        self.assertEqual(self.answer('都不要')[0], 400); self.assertEqual(item['status'], 'pending')
        self.assertEqual(self.answer('B 方案')[0], 200); self.assertEqual((item['status'], item['answer']), ('answered', 'B 方案'))
        self.assertEqual(self.answer('A 方案')[0], 409); self.assertEqual(item['answer'], 'B 方案'); self.assertEqual(self.view()['gates'], [])

    def test_go_on_after_ten_rounds(self):
        self.gate(kind='checkpoint', options=[m.TASK_GO_ON, m.TASK_ENOUGH], tasks=[]); self.run['checkpoint'] = dict(state='asked', gate='q1')
        shown = self.view()['gates'][0]; self.assertEqual(shown['options'], [m.TASK_GO_ON]); self.assertIn('要結束請到 Mac 上選', shown['note'])
        for answer in (m.TASK_ENOUGH, '別的', None): self.assertEqual(self.answer(answer)[0], 403, answer)  # it ends the run: on the Mac only
        self.assertEqual((self.run['gates'][0]['status'], self.run['checkpoint']['state']), ('pending', 'asked')); self.assertIn('手機上可以選「繼續」', m.task_board_text(self.store, self.run))
        self.assertEqual(self.answer(m.TASK_GO_ON)[0], 200); self.assertEqual(self.run['checkpoint']['state'], 'going')

    def test_continue_only_what_is_on_the_screen(self):
        self.pause(); self.assertEqual(self.view()['resume']['runId'], 'r1')
        for body in ({'runId': 'r0'}, {'runId': None}, {}): self.assertEqual(self.req('/api/groups/g1/continue', body)[0], 409, body)
        for body in ({'discard': True}, {'runId': 'r1', 'discard': True}, {'runId': 'r1', 'discard': False}): self.assertEqual(self.req('/api/groups/g1/continue', body)[0], 403, body)
        self.assertIn('paused', self.group); self.assertEqual(self.started, [])
        self.assertEqual(self.req('/api/groups/g1/continue', {'runId': 'r1'}), (202, {'runId': 'new-run'})); self.assertEqual(self.started, ['g1'])
        self.assertIsNone(self.view()['resume']); self.assertEqual(self.req('/api/groups/g1/continue', {'runId': 'r1'})[0], 409); self.assertEqual(self.started, ['g1'])

    def test_a_revoked_phone_and_a_stranger_change_nothing(self):
        item = self.gate(); plan = self.view()['plan']; self.store.data['remoteDevices'] = [d for d in self.store.data['remoteDevices'] if d['id'] != PHONE]
        for device in (PHONE, 'c' * 32):
            self.assertEqual(self.req('/api/groups/g1/tasks/confirm', dict(tasks=['t1', 't2'], mark=plan['mark']), device=device)[0], 401)
            self.assertEqual(self.answer('A 方案', device=device)[0], 401)
            self.assertEqual(self.req('/api/groups/g1/continue', {'runId': 'r1'}, device=device)[0], 401)
        self.assertEqual(item['status'], 'pending'); self.assertFalse(any(t['confirmed'] for t in self.run['tasks']))
        self.assertEqual(self.answer('A 方案', device=OTHER)[0], 200)  # the phone still paired

    def test_revoked_while_its_request_waits(self):
        item = self.gate(); real = m.remote_device
        def once(*a): found = real(*a); self.store.data['remoteDevices'] = []; return found  # revoked after the first check, before the change
        with mock.patch.object(m, 'remote_device', side_effect=once): status = self.answer('A 方案')[0]
        self.assertEqual((status, item['status'], self.store.data['remoteDevices']), (401, 'pending', []))

    def test_too_large_a_request_is_refused(self):
        item = self.gate(); big = json.dumps({'answer': 'A 方案', 'x': 'y' * m.MOBILE_ACTION_BYTES}).encode()
        self.assertEqual(self.req('/api/groups/g1/gates/q1', None, raw=big)[0], 400); self.assertEqual(item['status'], 'pending')
        self.assertEqual(self.req('/api/groups/g1/gates/q1', None, raw=b'[1]')[0], 400)

    def test_nothing_waits_in_a_run_that_is_over(self):
        self.gate(); self.run['status'] = 'stopped'; self.assertEqual(self.view(), dict(plan=None, gates=[], resume=None))
        self.group.pop('taskRun'); self.assertEqual(self.view(), dict(plan=None, gates=[], resume=None))
        self.group['paused'] = dict(runId='r1'); self.assertIsNone(self.view()['resume'])  # still running

    def test_a_question_answered_on_the_mac_is_seen(self):
        asked = [dict(id='k%d' % i, question='問' * 500, answer='答' * 2000) for i in range(12)]; one = dict(id='m1', role='assistant', content='好', createdAt=m.NOW(), status='completed', botId=self.bot['id'])
        out = m.mobile_message(dict(one, asked=asked), {}); self.assertEqual(len(out['asked']), m.MAX_QUESTIONS)
        self.assertTrue(all(len(q['question']) <= 500 and len(q['answer']) <= 600 for q in out['asked'])); self.assertTrue(out['asked'][-1]['answer'].endswith('…'))
        self.assertEqual(m.mobile_message(dict(one, asked=[dict(id='k', question='幾點？', answer='三點', by='x')]), {})['asked'], [dict(id='k', question='幾點？', answer='三點')])
        self.assertNotIn('asked', m.mobile_message(one, {}))
        for broken in ('x', {}, [None, 5, dict(id='k'), dict(id=1, question='a', answer='b'), dict(id='k', question='a', answer='')]): self.assertNotIn('asked', m.mobile_message(dict(one, asked=broken), {}), broken)

    def test_the_words_say_the_phone_can(self):
        self.gate(); text = m.task_board_text(self.store, self.run); self.assertEqual(text.count('在 Mac 或手機上'), 2)
        self.assertIn('在 Mac 或手機上按「繼續」', m.round_pause_text(self.group, 4))


if __name__ == '__main__': unittest.main()
