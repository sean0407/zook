# -*- coding: utf-8 -*-
"""自動配 matches a Bot by its work only, never by the quota left (2026-11-22), once when it is made (#359, 2026-11-27): it is never
matched again later, never moves to another account of its CLI, and Bots older versions left on 自動選擇 get a fixed model."""
import importlib.util, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
OLD = '分析和寫報告多，配 Codex（Claude 額度不足）'


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_auto_work', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


class AutoWorkTest(unittest.TestCase):
    def setUp(self):
        self.m = load(); self.temp = tempfile.TemporaryDirectory()
        self.store = self.m.Store(Path(self.temp.name) / 'data'); self.store.data['bots'].clear()
        self.store.data['settings'].update(autoModels=['codex', 'claude'], autoFixed=True, permissionMode='bypass', access='full')
        self.store.data['autoStatus'] = {p: dict(signedIn=True, billed=False, checkedAt=time.time(), signIn=self.m.auth_fingerprint(p)) for p in ('codex', 'claude')}
        self.store.data['quota'] = {'claude': dict(updatedAt=self.m.NOW(), windows=[dict(label='5 小時', usedPercent=97, resetsAt=time.time() + 3600)])}
        self.log = mock.MagicMock()
        self.patches = [mock.patch.object(self.m, 'find_cli', return_value='/bin/true'), mock.patch.object(self.m, 'ability_on', return_value=True),
                        mock.patch.object(self.m, 'codex_default_model', return_value=''), mock.patch.object(self.m, 'log_activity', self.log),
                        mock.patch.object(self.m, 'refresh_auto_status')]
        for p in self.patches: p.start()

    def tearDown(self):
        for p in self.patches: p.stop()
        self.temp.cleanup()

    def logged(self): return [c.args[2] for c in self.log.call_args_list]

    def test_analysis_bot_gets_claude_even_when_its_quota_is_low(self):
        bot = dict(id='a', name='分析師', provider='auto', persona='細心的分析師')
        reason = self.m.auto_on_create(self.store, bot, grant=True)
        self.assertEqual(bot['provider'], 'claude'); self.assertNotIn('額度不足', reason); self.assertTrue(bot['autoAssigned'])
        coder = dict(id='b', name='工程師', provider='auto', instructions='你是工程師')
        self.m.auto_on_create(self.store, coder)
        self.assertEqual(coder['provider'], 'codex')
        self.store.data['quota']['codex'] = dict(updatedAt=self.m.NOW(), windows=[dict(label='5 小時', usedPercent=99, resetsAt=time.time() + 3600)])
        both = dict(id='c', name='分析師二', provider='auto', persona='細心的分析師')
        self.assertTrue(self.m.auto_on_create(self.store, both))  # every quota low: still matched by the work
        self.assertEqual(both['provider'], 'claude')
        self.store.data['autoStatus'] = {}
        none = dict(id='d', name='分析師三', provider='auto', persona='細心的分析師')
        self.assertIn('預設', self.m.auto_on_create(self.store, none)); self.assertEqual(none['provider'], 'codex')  # nothing known: the default, never left on 自動

    def test_bots_matched_before_are_never_matched_again(self):
        m, store = self.m, self.store
        old = dict(id='a', name='分析師', provider='codex', account='', model='gpt-5.5', persona='細心的分析師', autoAssigned=True, autoReason=OLD, autoRematch=True, autoOldReason=OLD)
        store.data['bots'].append(old)
        m.auto_migrate(store)
        self.assertEqual((old['provider'], old['model'], old['autoReason']), ('codex', 'gpt-5.5', OLD))
        self.assertNotIn('autoRematch', old); self.assertNotIn('autoOldReason', old); self.assertEqual(self.logged(), [])

    def test_an_old_auto_bot_is_fixed_without_widening_access(self):
        m, store = self.m, self.store
        bot = dict(id='a', name='分析師', provider='auto', persona='細心的分析師', permissionMode='bypass', access='full')
        store.data['bots'].append(bot)
        m.auto_migrate(store)
        self.assertEqual((bot['provider'], bot['autoAssigned'], bot.get('gateFull')), ('codex', True, None))  # the default in 設定: no reply yet; never the whole Mac
        claude = dict(id='c', name='寫手', provider='auto', permissionMode='bypass', access='full')
        store.data['bots'].append(claude); store.data['jobs'].append(dict(id='j', botId='c', status='completed', finishedAt=m.NOW(), ran=['claude', '', '']))
        m.auto_migrate(store)
        self.assertEqual((claude['provider'], claude.get('gateFull'), claude['localLimit']), ('claude', None, True))  # lands on Claude: held in, not the gate
        self.assertIn('預設', self.logged()[0])

    def test_another_macs_choice_and_old_auto(self):
        m, store = self.m, self.store
        bot = dict(id='a', name='分析師', provider='codex', account='', persona='細心的分析師', autoAssigned=True, autoReason='分析和寫報告多，配 Codex', messages=[], chats=[])
        store.data['bots'].append(bot)
        self.assertTrue(m.sync_put(store, 'bots:a', m.sync_clean('bots:a', dict(name='分析師', provider='grok', model='', persona='細心的分析師'))))
        self.assertNotIn('autoAssigned', bot); self.assertNotIn('autoReason', bot)  # picked by hand on the other Mac
        self.assertTrue(m.sync_put(store, 'bots:a', m.sync_clean('bots:a', dict(name='分析師', provider='auto', model='', persona='細心的分析師'))))
        self.assertEqual(bot['provider'], 'grok')  # an older Mac still on 自動選擇: this Mac's model stays
        self.assertTrue(m.sync_put(store, 'bots:n', m.sync_clean('bots:n', dict(name='新的', provider='auto', model='', persona=''))))
        new = store.find('bots', 'n')
        self.assertEqual((new['provider'], new['autoAssigned'], new['localLimit']), ('codex', True, True))  # new here: fixed, held in

    def add_accounts(self):
        store, now = self.store, time.time()
        store.data['accounts'] = [dict(id='w1', provider='claude', name='Work', type='login'), dict(id='w2', provider='claude', name='Home', type='login')]
        for a in ('w1', 'w2'): store.data['autoStatus']['claude@' + a] = dict(signedIn=True, billed=False, checkedAt=now, signIn=self.m.auth_fingerprint('claude@' + a))
        store.data['quota'].update({'claude@w1': dict(updatedAt=self.m.NOW(), windows=[dict(label='5 小時', usedPercent=80, resetsAt=now + 3600)]),
                                    'claude@w2': dict(updatedAt=self.m.NOW(), windows=[dict(label='5 小時', usedPercent=20, resetsAt=now + 3600)])})

    def test_matching_takes_an_extra_account_only_when_made(self):
        m, store = self.m, self.store
        self.add_accounts()
        store.data['autoStatus']['claude']['signedIn'] = False  # the CLI's own sign-in is out: an extra account of it, the first listed
        made = dict(id='b', name='分析師二', provider='auto', persona='細心的分析師')
        m.auto_on_create(store, made)
        self.assertEqual((made['provider'], made['account']), ('claude', 'w1'))

    def test_a_used_up_match_never_moves_to_another_account(self):
        m, store = self.m, self.store
        self.add_accounts()
        store.data['quota']['claude'] = dict(updatedAt=m.NOW(), windows=[dict(label='5 小時', usedPercent=100, resetsAt=time.time() + 3600)])
        bot = dict(id='a', name='分析師', provider='claude', account='', model='', persona='細心的分析師', autoAssigned=True, autoReason='分析和寫報告多，配 Claude',
                   messages=[dict(id='m1', role='assistant', content='', status='running')], chats=[])
        store.data['bots'].append(bot)
        store.data['jobs'].append(dict(id='j', botId='a', messageId='m1', status='running', createdAt=m.NOW()))
        app = m.App(('127.0.0.1', 0), store, self.temp.name, 'local-token'); ran = []
        def attempt(job_id, prompt, p, model, run_bot, inventory, final):
            ran.append((p, run_bot.get('account') or ''))
            with store.lock: store.find('jobs', job_id)['status'] = 'completed'
        try:
            with mock.patch.object(m, 'auto_recheck_live'), mock.patch.object(m, 'auto_recheck'), mock.patch.object(app, '_run_attempt', side_effect=attempt):
                app._run_job('j', 'hi', 'claude', '', bot=dict(bot))
        finally: app.server_close()
        self.assertEqual(ran, [('claude', '')])  # no Home, no Work, no Codex: nothing in its backup list
        store.data['settings']['fallbacks'] = ['codex']; ran.clear()
        store.data['jobs'].append(dict(id='j2', botId='a', messageId='m1', status='running', createdAt=m.NOW()))
        bot['messages'][0]['status'] = 'running'
        app = m.App(('127.0.0.1', 0), store, self.temp.name, 'local-token')
        try:
            with mock.patch.object(m, 'auto_recheck_live'), mock.patch.object(m, 'auto_recheck'), mock.patch.object(app, '_run_attempt', side_effect=attempt):
                app._run_job('j2', 'hi', 'claude', '', bot=dict(bot))
        finally: app.server_close()
        self.assertEqual(ran, [('codex', '')])  # the list the user set: another CLI


if __name__ == '__main__':
    unittest.main()
