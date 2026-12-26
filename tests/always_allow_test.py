# -*- coding: utf-8 -*-
"""#411: 「總是同意」 on a card. It answers, for that Bot only, the cards that are not 高風險 and the safety gate's cards that could only
tell it cannot see what a program does. Deleting, sending out, keys, installing and system changes are asked every time. It is set on
this Mac only (never from a phone, a sync or a backup), shows in 編輯 Bot and can be switched back there."""
import copy, http.client, importlib.util, json, os, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


m = load('zook_server_for_always', ROOT / 'backend/server.py')
runtime = load('zook_runtime_for_always', ROOT / 'backend/runtime.py')
UNCLEAR = {'kind': 'unclear', 'title': '執行程式 build.py（看不出會做什麼）'}
DELETE = {'kind': 'delete', 'title': '刪除檔案 ~/Documents/a.xlsx'}


class AlwaysAllowTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = m.Store(Path(self.temp.name) / 'data')
        self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'local-token'); self.app.bridge_token = 'bridge-token'
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        self.addCleanup(self.app.server_close); self.addCleanup(self.app.shutdown)
        self.store.data['autoStatus'] = {'codex': dict(signedIn=True, billed=False, checkedAt=time.time())}
        for p in (mock.patch.object(m, 'find_cli', return_value='/bin/true'), mock.patch.object(m, 'refresh_auto_status', lambda store, wait=False: None)):
            p.start(); self.addCleanup(p.stop)
        with self.store.lock:
            self.bot = next(b for b in self.store.data['bots'] if not b.get('isAdmin')); m.ensure_chats(self.bot)
            self.other = next(b for b in self.store.data['bots'] if b.get('isAdmin'))

    def job(self, bot=None, **extra):
        bot = bot or self.bot
        job = dict(dict(id=m.ID(), botId=bot['id'], chatId=bot.get('chatId'), messageId='x', status='running', createdAt=m.NOW(), toolCalls=[], approvals=[]), **extra)
        with self.store.lock: self.store.data['jobs'].append(job)
        return job

    def session(self, job, mode='bypass', extra=None):
        s = runtime.RuntimeSession([], ['builtin:workspace'], True, self.temp.name, lambda *a: self.app.approve(job['id'], *a), lambda e: self.app.record_event(job['id'], e),
                                   inventory={'skills': [], 'mcp': [], '_private': {'skills': {}, 'mcp': {}}}, extra_tools=extra or [], permission_mode=mode)
        self.addCleanup(s.close)
        return s

    def req(self, method, path, body=None, token='local-token', device=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=10)
        headers = {'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'}
        if device is not None: headers['X-Zook-Device'] = device
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, headers)
        resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def asked(self, job, call):
        """Runs call in a thread; returns (the card it waits on, a function giving the call's result once the card is answered)."""
        out = {}
        t = threading.Thread(target=lambda: out.setdefault('r', call()), daemon=True); t.start()
        for _ in range(200):
            if job['approvals'] or not t.is_alive(): break
            time.sleep(0.02)
        def result(): t.join(10); return out.get('r')
        return (job['approvals'][0] if job['approvals'] else None), result

    def test_which_cards_may_be_always_allowed(self):
        ok = m.always_ok
        for category in ('internal', 'external_read', 'code', 'quiet_write'):
            self.assertTrue(ok(dict(name='x', category=category)), category)
        for category in ('danger', 'external_write', '', None, 'read'):  # a connector's write may send out
            self.assertFalse(ok(dict(name='x', category=category)), category)
        self.assertTrue(ok(dict(name='zook_native_gate', category='danger', arguments={'actions': [UNCLEAR, UNCLEAR]})))
        self.assertFalse(ok(dict(name='zook_native_gate', category='danger', arguments={'actions': [UNCLEAR], 'merged': True})))  # #415
        for actions in ([DELETE], [UNCLEAR, DELETE], [], None, [dict(UNCLEAR, kind='send')], [dict(UNCLEAR, kind='secret')], ['unclear']):
            self.assertFalse(ok(dict(name='zook_native_gate', category='danger', arguments={'actions': actions})), actions)
        for name in ('zook_update_bot', 'zook_create_bot', 'zook_create_group', 'zook_start_group_discussion', 'zook_forget'):
            self.assertFalse(ok(dict(name=name, category='internal')), name)  # 管理員 changing who works: its own card every time
        self.assertFalse(ok(dict(name='x', category='internal', plan=True)))
        self.assertFalse(ok(dict(name='x', category='internal', kept=True)))

    def test_a_connectors_write_or_send_is_asked_every_time(self):
        s = self.session(self.job())
        s.routes = {'t%d' % i: ('mcp:x', n) for i, n in enumerate(('slack_post_message', 'post_message', 'create_event', 'submit_request', 'upload_file',
                                                                    'update_file', 'send_email', 'share_document', 'create_page'))}
        for name, (_, original) in s.routes.items():
            category = s.classify(name, {})
            self.assertIn(category, ('external_write', 'danger'), original)
            self.assertFalse(m.always_ok(dict(name=name, category=category)), original)
        s.routes['r'] = ('mcp:x', 'list_channels'); s.annotations['r'] = {'readOnlyHint': True}
        self.assertTrue(m.always_ok(dict(name='r', category=s.classify('r', {}))))

    def test_which_turns_it_answers_for(self):
        with self.store.lock: self.store.find('bots', self.bot['id'])['alwaysAllow'] = True
        for extra in (dict(origin='schedule'), dict(origin='user'), {}):
            job = self.job(**extra); self.assertTrue(self.session(job).gate({'actions': [UNCLEAR]}), extra); self.assertEqual(job['approvals'], [], extra)
        for extra in (dict(origin='trigger'), dict(origin='bot'), dict(origin='script'), dict(groupId='g1'), dict(plan=True)):
            job = self.job(**extra); s = self.session(job)
            card, result = self.asked(job, lambda: s.gate({'actions': [UNCLEAR]}))
            self.assertIsNotNone(card, extra)
            status, _ = self.req('POST', '/api/approvals/' + card['id'], {'decision': 'approve', 'always': True})  # nor set from its card
            if extra.get('plan'):  # a plan declines the change on its own card: never approved
                self.assertEqual(status, 409); self.assertEqual(card['status'], 'denied'); self.assertFalse(result()); continue
            self.assertEqual(status, 400, extra); self.assertEqual(card['status'], 'pending', extra)
            self.req('POST', '/api/approvals/' + card['id'], {'decision': 'deny'}); self.assertFalse(result(), extra)

    def test_answering_again_when_its_run_is_gone_is_not_a_schedule(self):
        for author, origin in (('本機腳本', 'bot'), ('排程', 'trigger'), ('別的 Bot', 'bot'), (None, 'user')):
            with self.store.lock:
                bot = self.store.find('bots', self.bot['id'])
                for j in self.store.data['jobs']: j['status'] = 'completed'
                bot['messages'][:] = [dict(dict(id=m.ID(), role='user', content='做一份表', createdAt=m.NOW()), **({'author': author} if author else {})),
                                      dict(id=m.ID(), role='assistant', content='好', createdAt=m.NOW())]  # its job is no longer kept
            with mock.patch.object(self.app, 'send_to_bot', return_value={'id': 'j'}) as sent:
                status, _ = self.req('POST', '/api/chat/redo', {'botId': self.bot['id'], 'mode': 'again'})
            self.assertEqual(status, 202, author); self.assertEqual(sent.call_args.kwargs['origin'], origin, author)
            self.assertEqual(m.always_turn(dict(origin=origin)), origin == 'user', author)

    def test_without_the_setting_the_gate_still_asks(self):
        job = self.job(); s = self.session(job)
        card, result = self.asked(job, lambda: s.gate({'actions': [UNCLEAR]}))
        self.assertIsNotNone(card); self.assertEqual(card['status'], 'pending')
        self.assertEqual(self.req('POST', '/api/approvals/' + card['id'], {'decision': 'deny'})[0], 200); self.assertFalse(result())

    def test_pressing_always_allows_this_card_and_the_bots_later_unclear_cards(self):
        job = self.job(); s = self.session(job)
        card, result = self.asked(job, lambda: s.gate({'actions': [UNCLEAR]}))
        status, body = self.req('POST', '/api/approvals/' + card['id'], {'decision': 'approve', 'always': True})
        self.assertEqual((status, body['status']), (200, 'approved')); self.assertTrue(result())
        self.assertIs(self.store.find('bots', self.bot['id'])['alwaysAllow'], True)
        self.assertFalse(self.store.find('bots', self.other['id']).get('alwaysAllow'))  # that Bot only
        later = self.job(); s2 = self.session(later)
        self.assertTrue(s2.gate({'actions': [UNCLEAR]})); self.assertEqual(later['approvals'], [])  # no card
        call = next(c for c in later['toolCalls'] if c['name'] == 'zook_native_gate')
        self.assertTrue(call['autoApproved']); self.assertEqual(call['status'], 'completed')
        # another Bot still asks
        job3 = self.job(self.other); s3 = self.session(job3)
        card, result = self.asked(job3, lambda: s3.gate({'actions': [UNCLEAR]}))
        self.assertIsNotNone(card); self.req('POST', '/api/approvals/' + card['id'], {'decision': 'deny'}); self.assertFalse(result())

    def test_high_risk_gate_cards_are_still_asked_and_cannot_be_always_allowed(self):
        with self.store.lock: self.store.find('bots', self.bot['id'])['alwaysAllow'] = True
        for actions in ([DELETE], [UNCLEAR, DELETE], [dict(kind='send', title='上傳到 example.com')], [dict(kind='secret', title='讀取 ~/.ssh/id_rsa')]):
            job = self.job(); s = self.session(job)
            card, result = self.asked(job, lambda: s.gate({'actions': actions}))
            self.assertIsNotNone(card, actions); self.assertEqual(card['status'], 'pending')
            status, _ = self.req('POST', '/api/approvals/' + card['id'], {'decision': 'approve', 'always': True})
            self.assertEqual(status, 400); self.assertEqual(card['status'], 'pending')  # refused, and nothing decided
            self.req('POST', '/api/approvals/' + card['id'], {'decision': 'deny'}); self.assertFalse(result())

    def test_a_program_left_open_for_typing_is_still_asked(self):
        with self.store.lock: self.store.find('bots', self.bot['id'])['alwaysAllow'] = True
        import cli_gate
        for origin in ('user', 'schedule'):
            job = self.job(origin=origin); s = self.session(job)
            def ask(actions, whole=False): return s.gate(dict({'actions': [{'kind': a[0], 'title': a[1]} for a in actions]}, **({'merged': True} if whole else {})))
            def call():
                tool, data, cwd, _ = cli_gate.read_event('codex', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'python3 -i'}, 'cwd': self.temp.name})
                return cli_gate.decide(tool, data, cwd)[0]
            with mock.patch.object(cli_gate.zook_gate, 'ask', ask):
                card, result = self.asked(job, call)
                self.assertIsNotNone(card, origin); self.assertEqual(card['status'], 'pending')
                self.assertEqual(self.req('POST', '/api/approvals/' + card['id'], {'decision': 'approve', 'always': True})[0], 400)
                self.req('POST', '/api/approvals/' + card['id'], {'decision': 'deny'}); self.assertFalse(result())

    def test_ordinary_cards_are_no_longer_asked_but_danger_ones_are(self):
        with self.store.lock: self.store.find('bots', self.bot['id'])['alwaysAllow'] = True
        tools = [({'name': 'zook_t_write', 'description': '', 'inputSchema': {'type': 'object', 'properties': {}, 'required': []}}, lambda a: 'wrote', True),
                 ({'name': 'zook_t_risky', 'description': '', 'inputSchema': {'type': 'object', 'properties': {}, 'required': []}}, lambda a: 'done', 'always')]
        job = self.job(); s = self.session(job, mode='manual', extra=tools)
        self.assertFalse(s.call('zook_t_write', {}).get('isError')); self.assertEqual(job['approvals'], [])
        card, result = self.asked(job, lambda: s.call('zook_t_risky', {}))
        self.assertIsNotNone(card); self.assertEqual(card['category'], 'danger')
        self.req('POST', '/api/approvals/' + card['id'], {'decision': 'deny'}); self.assertTrue(result().get('isError'))

    def test_a_local_script_or_a_plan_is_not_answered_by_it(self):
        with self.store.lock: self.store.find('bots', self.bot['id'])['alwaysAllow'] = True
        job = self.job(origin='script'); s = self.session(job)
        card, result = self.asked(job, lambda: s.gate({'actions': [UNCLEAR]}))
        self.assertIsNotNone(card); self.req('POST', '/api/approvals/' + card['id'], {'decision': 'deny'}); self.assertFalse(result())
        job = self.job(plan=True); job['toolCalls'].append(dict(id='c1', category='external_read', name='x_read'))  # a plan's outside read is still asked
        card, result = self.asked(job, lambda: self.app.approve(job['id'], 'c1', 'x_read', {}, 'mcp'))
        self.assertEqual(self.req('POST', '/api/approvals/' + card['id'], {'decision': 'approve', 'always': True})[0], 400)  # refused by Zook, not only hidden
        self.assertFalse(self.store.find('bots', self.other['id']).get('alwaysAllow'))
        self.assertIsNotNone(card); self.req('POST', '/api/approvals/' + card['id'], {'decision': 'deny'}); self.assertFalse(result())

    def test_only_on_this_mac(self):
        with self.store.lock:
            self.store.data.setdefault('remoteDevices', []).append(dict(id='dev1', name='iPhone'))
            job = self.job(); job['approvals'].append(dict(id='a1', name='zook_native_gate', category='danger', arguments={'actions': [UNCLEAR]}, status='pending'))
        status, _ = self.req('POST', '/api/approvals/a1', dict(decision='approve', always=True), token='bridge-token', device='dev1')
        self.assertEqual(status, 403); self.assertEqual(job['approvals'][0]['status'], 'pending'); self.assertFalse(self.store.find('bots', self.bot['id']).get('alwaysAllow'))
        for bad in (dict(decision='deny', always=True), dict(decision='approve', always='yes')):
            self.assertEqual(self.req('POST', '/api/approvals/a1', bad)[0], 400, bad)
        # 編輯 Bot from a phone does not turn it on; in this Mac's window it does, and back off
        status, _ = self.req('PATCH', '/api/bots/' + self.bot['id'], dict(alwaysAllow=True), token='bridge-token', device='dev1')
        self.assertFalse(self.store.find('bots', self.bot['id']).get('alwaysAllow'))
        self.assertEqual(self.req('PATCH', '/api/bots/' + self.bot['id'], dict(alwaysAllow=True))[0], 200)
        self.assertIs(self.store.find('bots', self.bot['id'])['alwaysAllow'], True)
        self.assertEqual(self.req('PATCH', '/api/bots/' + self.bot['id'], dict(alwaysAllow='on'))[0], 400)
        self.assertEqual(self.req('PATCH', '/api/bots/' + self.bot['id'], dict(alwaysAllow=False))[0], 200)
        self.assertIs(self.store.find('bots', self.bot['id'])['alwaysAllow'], False)

    def test_never_carried_by_a_backup_sync_or_another_bot(self):
        self.assertIn('alwaysAllow', m.LOCAL_GRANTS)
        bot = dict(self.bot, alwaysAllow=True); m.hold_scope(bot); self.assertNotIn('alwaysAllow', bot)  # held in by Zook: cleared
        claude = lambda: dict(self.bot, provider='claude', model='', gateFull=True, alwaysAllow=True)
        before, after = claude(), claude(); after['provider'] = 'codex'
        m.local_choice(before, after, {'provider': 'codex'}, local=False)  # sync, a phone or 管理員's card moved it: held in, and it ends
        self.assertEqual((after.get('localLimit'), after.get('alwaysAllow')), (True, None))
        before, after = claude(), claude(); after['provider'] = 'codex'
        m.local_choice(before, after, {'provider': 'codex'}, local=True)  # the user picked another CLI here: kept (user's decision)
        self.assertIs(after['alwaysAllow'], True); self.assertFalse(after.get('localLimit'))
        bot = claude(); bot['provider'] = 'codex'; m.set_access_after_match(bot, False, 'claude'); self.assertNotIn('alwaysAllow', bot)
        old = dict(settings={'provider': 'codex'}, bots=[claude()]); new = dict(settings={'provider': 'codex'}, bots=[dict(claude(), provider='codex')])
        m.restore_keep_access(old, new); self.assertNotIn('alwaysAllow', new['bots'][0])  # put back with another CLI than here
        # two CLIs with no gate: moved by sync, a phone or 管理員, or put back from a copy, it ends too
        codex = lambda: dict(self.bot, provider='codex', model='', alwaysAllow=True)
        before, after = codex(), codex(); after['provider'] = 'grok'
        m.local_choice(before, after, {'provider': 'grok'}, local=False); self.assertNotIn('alwaysAllow', after)
        before, after = codex(), codex(); after['provider'] = 'grok'
        m.local_choice(before, after, {'provider': 'grok'}, local=True); self.assertIs(after['alwaysAllow'], True)
        old = dict(settings={'provider': 'codex'}, bots=[codex()]); new = dict(settings={'provider': 'codex'}, bots=[dict(codex(), provider='grok')])
        m.restore_keep_access(old, new); self.assertNotIn('alwaysAllow', new['bots'][0])
        bot = dict(self.bot, alwaysAllow=True); m.hold_in(bot); self.assertNotIn('alwaysAllow', bot)  # never set up on this Mac: cleared
        before, after = dict(self.bot), dict(self.bot, alwaysAllow=True)
        m.local_choice(before, after, {'alwaysAllow': True}, local=False); self.assertNotIn('alwaysAllow', after)
        self.assertNotIn('alwaysAllow', m.SYNC_BOT_TEXT)
        # a backup put back: this Mac's own setting wins, either way; a Bot this Mac never had does not get it
        def restored(here, copied):
            old = dict(settings={}, bots=[dict(id='b1', name='a', provider='codex', **({'alwaysAllow': here} if here is not None else {}))])
            new = dict(settings={}, bots=[dict(id='b1', name='a', provider='codex', **({'alwaysAllow': copied} if copied is not None else {})),
                                          dict(id='new', name='b', provider='codex', alwaysAllow=True)])
            m.restore_keep_access(old, new); return new['bots'][0].get('alwaysAllow'), new['bots'][1].get('alwaysAllow')
        self.assertEqual(restored(None, True), (None, None)); self.assertEqual(restored(True, None), (True, None)); self.assertEqual(restored(False, True), (False, None))

    def test_the_page_offers_it_on_the_card_and_in_edit_bot(self):
        chat = (ROOT / 'frontend/js/10-chat.js').read_text(); actions = (ROOT / 'frontend/js/40-actions.js').read_text()
        models = (ROOT / 'frontend/js/20-models.js').read_text(); forms = (ROOT / 'frontend/js/50-forms.js').read_text()
        self.assertIn('data-action="approve-always"', chat); self.assertIn('總是同意', chat); self.assertIn('alwaysOk(a) ?', chat)
        self.assertIn("{decision: 'approve', always: true}", actions)
        self.assertIn("dropdown('alwaysAllow'", models); self.assertIn("data.alwaysAllow = d.get('alwaysAllow') === 'on'", forms)


if __name__ == '__main__':
    unittest.main()
