# -*- coding: utf-8 -*-
"""#358 #359 (使用者 2026-11-27，合規): Zook no longer switches to another account of the same CLI when one runs out, and no longer picks a
model or account for each message. 自動配 runs once when a Bot is made and the Bot stays on that CLI, account and model. The backup list
the user set (other CLIs, subscriptions only) stays. Old Bots on 自動選擇 are fixed at start, and the old 自動選用 switches are ignored."""
import datetime, importlib.util, json, os, shutil, sys, tempfile, time, unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_no_auto_pick', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


def iso(seconds_ago=0): return datetime.datetime.fromtimestamp(time.time() - seconds_ago, datetime.timezone.utc).isoformat()


SUB = dict(signedIn=True, billed=False)


class NoAutoPickTest(unittest.TestCase):
    def setUp(self):
        self.m = load(); self.temp = tempfile.TemporaryDirectory(); self.store = self.m.Store(Path(self.temp.name) / 'data')
        self.store.data['settings'].update(addedProviders=['codex', 'claude', 'grok'], provider='codex')
        self.store.data['accounts'] = [dict(id='w1', provider='codex', name='Waifdance', type='login')]
        self.store.data['autoStatus'] = {k: dict(SUB, checkedAt=time.time(), signIn=self.m.auth_fingerprint(k)) for k in ('codex', 'claude', 'grok', 'codex@w1')}
        self.cli = mock.patch.object(self.m, 'find_cli', return_value='/bin/true'); self.cli.start()  # no AI CLI needs to be installed

    def tearDown(self): self.cli.stop(); self.temp.cleanup()

    def used_up(self, key):
        self.store.data.setdefault('quota', {})[key] = dict(windows=[dict(label='5 小時', usedPercent=100, resetsAt=time.time() + 3600)], updatedAt=iso(30))

    # ---- #358: never another account of the same CLI
    def test_a_used_up_account_never_switches_to_another_account_of_the_same_cli(self):
        self.used_up('codex')
        bot = dict(id='b1', name='寫手', provider='codex', model='', fallbacks=[])
        with self.store.lock:
            chain = self.m.provider_chain(self.store, bot, 'codex', '')
            self.assertEqual([tuple(x[:2]) for x in chain], [('codex', '')])  # Waifdance is not tried
            self.assertEqual(self.m.next_backup(self.store, bot), '')
        bot['fallbacks'] = ['claude']
        with self.store.lock:
            self.assertEqual([x[0] for x in self.m.provider_chain(self.store, bot, 'codex', '')], ['codex', 'claude'])
            self.assertEqual(self.m.next_backup(self.store, bot), 'Claude · sonnet')

    def test_a_bot_matched_automatically_has_no_backups_of_its_own_making(self):
        bot = dict(id='b1', name='工程師', jobTitle='工程師', provider='codex', model='', autoAssigned=True, autoReason='寫程式多，配 Codex', fallbacks=[])
        with self.store.lock:
            self.assertEqual([x[0] for x in self.m.provider_chain(self.store, bot, 'codex', '')], ['codex'])
            self.assertEqual(self.m.next_backup(self.store, bot), '')

    def test_the_backup_list_goes_in_the_order_the_user_set(self):
        self.store.data['settings']['fallbacks'] = ['grok', 'claude']
        self.store.data['quota'] = {'claude': dict(windows=[dict(label='每週', usedPercent=5, resetsAt=time.time() + 86400)], updatedAt=iso(30)),
                                    'grok': dict(windows=[dict(label='每週', usedPercent=60, resetsAt=time.time() + 86400)], updatedAt=iso(30))}
        with self.store.lock:
            self.assertEqual([x[0] for x in self.m.provider_chain(self.store, dict(id='b', provider='codex'), 'codex', '')], ['codex', 'grok', 'claude'])

    def test_a_backup_on_api_billing_is_still_skipped(self):
        self.store.data['autoStatus']['claude'] = dict(signedIn=True, billed=True)
        bot = dict(id='b1', name='寫手', provider='codex', model='', fallbacks=['claude'])
        with self.store.lock:
            self.assertTrue(self.m.run_problem(self.store, bot, 'claude', None))

    # ---- #359: no picking per message
    def test_the_per_message_picking_is_gone(self):
        for name in ('group_round_models', 'pick_auto', 'auto_candidates', 'auto_choices', 'auto_ready', 'auto_allowed', 'auto_account_on', 'auto_choice_problem',
                     'auto_backups', 'same_cli_backups', 'auto_quick_effort', 'refresh_auto', 'auto_retry', 'auto_rematch', 'sync_old_match'):
            self.assertFalse(hasattr(self.m, name), name)

    def test_making_a_bot_on_auto_fixes_its_model_once(self):
        bot = dict(id='b1', name='工程師', jobTitle='軟體工程師', provider='auto', model='')
        with self.store.lock: reason = self.m.auto_on_create(self.store, bot, grant=True)
        self.assertEqual((bot['provider'], bot['account']), ('codex', ''))
        self.assertTrue(bot['autoAssigned']); self.assertEqual(reason, '寫程式多，配 Codex')

    def test_a_sign_in_not_checked_lately_is_not_matched(self):  # review #358 r1: checked again before a Bot is made
        self.store.data['settings']['provider'] = 'grok'
        for state in self.store.data['autoStatus'].values(): state['checkedAt'] = time.time() - 3600
        with self.store.lock: self.assertTrue(self.m.match_stale(self.store))
        bot = dict(id='b1', name='工程師', jobTitle='軟體工程師', provider='auto', model='')
        with self.store.lock: reason = self.m.auto_on_create(self.store, bot)
        self.assertEqual(bot['provider'], 'grok'); self.assertIn('預設', reason)

    def test_a_check_without_a_fingerprint_is_not_matched(self):  # review r2: an old copy
        for k, state in self.store.data['autoStatus'].items(): state.pop('signIn')
        with self.store.lock: self.assertTrue(self.m.match_stale(self.store)); self.assertEqual(self.m.match_choices(self.store, 'code'), [])
        with mock.patch.object(self.m, 'refresh_auto_status'): self.m.auto_migrate(self.store)
        self.assertTrue(all('checkedAt' not in s for s in self.store.data['autoStatus'].values()))  # asked again before any use

    def test_a_bot_made_by_a_bot_on_a_named_model_is_held_to_a_subscription(self):
        self.assertIn("new.update({} if new.get('autoAssigned') else dict(syncedModel=True))", (ROOT / 'backend/zook/app.py').read_text(encoding='utf-8'))

    def test_choosing_only_the_model_here_ends_the_check_for_a_model_set_elsewhere(self):  # review r3
        before = dict(id='b', provider='codex', account='k1', model='gpt-5', syncedModel=True); after = dict(before, model='gpt-6')
        self.m.local_choice(before, after, dict(model='gpt-6'))
        self.assertNotIn('syncedModel', after)

    def test_old_bots_are_fixed_before_anything_can_reply(self):
        code = (ROOT / 'backend/zook/handler.py').read_text(encoding='utf-8')
        self.assertLess(code.index('auto_migrate(app.store)  # before'), code.index('threading.Thread(target=app.schedule_loop'))

    def test_a_group_summary_on_a_matched_model_is_held_to_a_subscription(self):
        self.assertIn("billing_still_ok(store, helper['id'], bot, provider, None, bool(bot.get('autoAssigned') or bot.get('syncedModel') or bot.get('provider') == AUTO)) and self._run_attempt(",
                      (ROOT / 'backend/zook/groups.py').read_text(encoding='utf-8'))

    def test_a_bot_made_before_sign_ins_are_known_gets_the_default_model_not_auto(self):
        del self.store.data['autoStatus']
        self.store.data['settings']['provider'] = 'claude'
        bot = dict(id='b1', name='助理', provider='auto', model='')
        with self.store.lock: reason = self.m.auto_on_create(self.store, bot, grant=True)
        self.assertEqual(bot['provider'], 'claude'); self.assertTrue(bot['autoAssigned']); self.assertIn('預設', reason)

    def test_a_bot_made_on_the_phone_on_auto_is_fixed_too(self):
        with self.store.lock: bot = self.m.mobile_create_bot(self.store, dict(name='手機 Bot', provider='auto'))
        self.assertNotEqual(bot['provider'], 'auto'); self.assertTrue(bot['provider'])

    def test_a_reply_never_picks_a_model_for_an_old_auto_bot(self):
        bot = dict(id='b1', name='舊', provider='auto', model='')
        self.assertEqual(self.m.bot_model(self.store, bot)[0], 'codex')  # the default, never a pick

    def test_old_auto_bots_are_fixed_at_start_from_their_last_reply(self):
        self.store.data['bots'] = [dict(id='b1', name='用過的', provider='auto', model='', messages=[]), dict(id='b2', name='沒用過', provider='auto', model='', messages=[])]
        self.store.data['jobs'] = [dict(id='j1', botId='b1', status='completed', finishedAt=iso(60), ran=['codex', 'gpt-x', 'w1']),
                                   dict(id='j0', botId='b1', status='completed', finishedAt=iso(600), ran=['claude', '', ''])]
        self.store.data['settings'].update(provider='grok', autoModels=['codex'], autoAccounts={'w1': True}, autoFixed=True, autoByWork=True)
        with mock.patch.object(self.m, 'refresh_auto_status'): self.m.auto_migrate(self.store)
        b1, b2 = self.store.data['bots']
        self.assertEqual((b1['provider'], b1['account'], b1['model']), ('codex', 'w1', 'gpt-x'))
        self.assertEqual(b2['provider'], 'grok')
        for key in ('autoModels', 'autoAccounts'): self.assertNotIn(key, self.store.data['settings'])
        lines = [json.loads(l)['text'] for l in self.m.activity_path(self.store).read_text(encoding='utf-8').splitlines()]
        self.assertTrue(any('用過的' in l and 'Codex（Waifdance）' in l for l in lines), lines)
        self.assertTrue(any('沒用過' in l and '預設' in l for l in lines), lines)

    def test_old_switch_values_are_ignored_without_an_error(self):
        with self.store.lock:
            self.m.update(self.store.data['settings'], dict(autoModels=['codex'], autoAccounts={'nope': True}), 'settings')
        self.assertNotIn('autoModels', self.store.data['settings']); self.assertNotIn('autoAccounts', self.store.data['settings'])

    def test_editing_the_work_of_a_matched_bot_does_not_match_it_again(self):
        before = dict(id='b1', name='寫手', provider='claude', account='', model='', autoAssigned=True, autoReason='一般問答和文書為主，配 Claude')
        after = dict(before, jobTitle='軟體工程師', persona='寫程式')
        with self.store.lock: note = self.m.auto_on_edit(self.store, before, after, dict(jobTitle='軟體工程師'))
        self.assertEqual((after['provider'], note), ('claude', ''))

    # ---- the window
    def test_the_window_has_no_switch_or_same_cli_words(self):
        js = ''.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'frontend/js').glob('*.js')))
        for words in ('data-auto-account', 'data-auto-model', 'autoAccounts', 'autoModels', 'autoOn', '同一家其他帳號', '只換這家的其他帳號', '每則訊息自己挑', '「自動選用」', "'自動選用')"):
            self.assertFalse(words in js, words)


if __name__ == '__main__':
    unittest.main()
