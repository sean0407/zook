# -*- coding: utf-8 -*-
"""#386 (使用者 2026-11-30): each CLI's 預設 account is the one the user sets on the usage page. Bots on 預設帳號, Bots whose account is
removed, and 自動配 (subscriptions only) use it; without the setting, the CLI's own sign-in stays the default. No AI CLI needs to be
installed: a fake Grok CLI in a temp folder."""
import http.client, importlib.util, json, os, subprocess, sys, tempfile, time, unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
GROK = r'''#!/usr/bin/env python3
import os, sys
a = sys.argv[1:]
if a == ['models']: print('Default model: grok-4.6\n\nAvailable models:\n  * grok-4.6 (default)'); sys.exit(0)
if '--prompt-file' in a:
    open(os.environ['FAKE_HOME'] + '/grok.env', 'w').write(os.environ.get('GROK_HOME', '')); print('ok'); sys.exit(0)
sys.exit(2)
'''


class DefaultAccountServerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        f = self.root / 'bin/grok'; f.write_text(GROK); f.chmod(0o755)
        env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', FAKE_HOME=str(self.root), ZOOK_CLI_DIRS=str(self.root / 'bin'), ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', ZOOK_SECRETS_DIR=str(self.root))
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close(); self.proc.stderr.close(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def home(self, bot_id):
        """The GROK_HOME the Bot's reply ran with ('' for the CLI's own sign-in)."""
        job_id = self.req('POST', '/api/chat', {'botId': bot_id, 'content': 'hello'})[1]['jobId']
        for _ in range(100):
            if self.req('GET', '/api/jobs/' + job_id)[1]['status'] != 'running': return (self.root / 'grok.env').read_text()
            time.sleep(0.1)
        self.fail('job did not finish')

    def test_bots_on_default_and_after_removal_use_the_chosen_default(self):
        key = self.req('POST', '/api/accounts/grok/profiles', {'name': '工作', 'type': 'key', 'key': 'xai-test-key-0001'})[1]
        login = self.req('POST', '/api/accounts/grok/profiles', {'name': '個人', 'type': 'login'})[1]
        bot = self.req('GET', '/api/state')[1]['bots'][0]
        self.assertEqual(self.req('PATCH', '/api/bots/' + bot['id'], {'provider': 'grok', 'model': '', 'account': ''})[0], 200)
        self.assertEqual(self.home(bot['id']), '')  # no setting yet: the CLI's own sign-in, as before
        self.assertEqual(self.req('PATCH', '/api/settings', {'defaultAccounts': {'grok': 'nope'}})[0], 400)
        self.assertEqual(self.req('PATCH', '/api/settings', {'defaultAccounts': {'grok': key['id']}})[0], 200)  # an API key account may be chosen
        self.assertTrue(self.home(bot['id']).endswith(key['id']))  # 預設帳號 now runs on it
        self.req('PATCH', '/api/bots/' + bot['id'], {'account': login['id']})
        self.assertEqual(self.req('POST', '/api/accounts/grok/profiles/delete', {'account': login['id']})[0], 200)
        self.assertTrue(self.home(bot['id']).endswith(key['id']))  # its account removed: the chosen default
        self.assertEqual(self.req('PATCH', '/api/settings', {'defaultAccounts': {'grok': ''}})[0], 200)
        self.assertEqual(self.home(bot['id']), '')  # set back to the CLI's own sign-in
        self.req('PATCH', '/api/settings', {'defaultAccounts': {'grok': key['id']}})
        self.assertEqual(self.req('POST', '/api/accounts/grok/profiles/delete', {'account': key['id']})[0], 200)
        self.assertEqual(self.home(bot['id']), '')  # the default itself removed: the CLI's own sign-in again


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_default_account', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


class DefaultAccountMatchTest(unittest.TestCase):
    def setUp(self):
        self.m = load(); self.temp = tempfile.TemporaryDirectory(); self.store = self.m.Store(Path(self.temp.name) / 'data')
        self.store.data['settings'].update(addedProviders=['codex', 'claude', 'grok'], provider='codex')
        self.store.data['accounts'] = [dict(id='w1', provider='codex', name='Waifdance', type='login'), dict(id='k1', provider='codex', name='金鑰', type='key')]
        self.store.data['autoStatus'] = {k: dict(signedIn=True, billed=False, checkedAt=time.time(), signIn=self.m.auth_fingerprint(k)) for k in ('codex', 'claude', 'grok', 'codex@w1')}
        self.cli = mock.patch.object(self.m, 'find_cli', return_value='/bin/true'); self.cli.start()

    def tearDown(self): self.cli.stop(); self.temp.cleanup()

    def test_auto_match_puts_a_chosen_subscription_default_first_and_skips_one_that_is_not(self):
        with self.store.lock: self.assertEqual(self.m.match_choices(self.store, 'code')[:2], [('codex', ''), ('codex', 'w1')])  # no setting: as before
        self.store.data['settings']['defaultAccounts'] = {'codex': 'w1'}
        with self.store.lock: self.assertEqual([x for x in self.m.match_choices(self.store, 'code') if x[0] == 'codex'], [('codex', 'w1')])
        self.store.data['settings']['defaultAccounts'] = {'codex': 'k1'}  # an API key: never matched, nor '' that would run on it
        with self.store.lock: self.assertEqual([x for x in self.m.match_choices(self.store, 'code') if x[0] == 'codex'], [('codex', 'w1')])


    def test_an_account_removed_after_the_reply_started_never_runs_on_the_clis_own_sign_in(self):
        m, store = self.m, self.store
        bot = dict(id='a', name='分析師', provider='codex', account='w1', model='', allowCommands=[], messages=[dict(id='m1', role='assistant', content='', status='running')], chats=[])
        store.data['bots'].append(bot); store.data['jobs'].append(dict(id='j', botId='a', messageId='m1', status='running', createdAt=m.NOW()))
        started = dict(bot)  # the reply took the Bot as it was
        store.data['accounts'] = [a for a in store.data['accounts'] if a['id'] != 'w1']; bot['account'] = ''  # then w1 is removed (handler.py)
        app = m.App(('127.0.0.1', 0), store, self.temp.name, 'local-token'); ran = []
        real = app._run_attempt
        def attempt(job_id, prompt, p, model, run_bot, inventory, final): ran.append(run_bot.get('account')); real(job_id, prompt, p, model, run_bot, inventory, final)
        try:
            with mock.patch.object(m, 'auto_recheck_live'), mock.patch.object(m, 'auto_recheck'), mock.patch.object(app, '_run_attempt', side_effect=attempt), \
                    mock.patch.object(m.subprocess, 'Popen', side_effect=AssertionError('the CLI must not start')):
                app._run_job('j', 'hi', 'codex', '', bot=started)
        finally: app.server_close()
        self.assertEqual(ran, ['w1'])  # still the removed account: never '' (the CLI's own sign-in)
        job = store.find('jobs', 'j'); self.assertEqual(job['status'], 'failed'); self.assertIn('已被移除', job['error'])

    def test_a_group_summary_checks_and_runs_on_the_same_pinned_account(self):
        m, store = self.m, self.store
        store.data['settings'].update(defaultAccounts={'codex': 'w1'}, autoCompact=True)
        bot = dict(id='a', name='主持', provider='codex', account='', model='', autoAssigned=True, allowCommands=[], messages=[], chats=[])
        store.data['bots'].append(bot)
        store.data['groups'].append(dict(id='g1', name='g', botIds=['a'], messages=[dict(id='m%d' % i, role='user', content='話 %d' % i) for i in range(200)], status='idle', runId='r', activeJobId=None))
        app = m.App(('127.0.0.1', 0), store, self.temp.name, 'local-token'); seen = []
        def check(store_, job_id, run_bot, p, a, fixed):
            with store.lock: seen.append(('check', (m.bot_account(run_bot, p) or {}).get('id'))); store.data['settings']['defaultAccounts'] = {'codex': 'k1'}  # the default changes right after the check
            return True
        def attempt(job_id, prompt, p, model, run_bot, inventory, final):
            with store.lock: seen.append(('run', (m.bot_account(run_bot, p) or {}).get('id'))); seen.append(('ran', store.find('jobs', job_id)['ran'][2]))
        try:
            with mock.patch.object(m, 'billing_still_ok', check), mock.patch.object(app, '_run_attempt', side_effect=attempt), mock.patch.object(m, 'group_closer', lambda s, g: 'a'), mock.patch.object(m, 'inventory_for', lambda s: {}):
                app.compact_group('g1', 'r')
        finally: app.server_close()
        self.assertEqual(seen, [('check', 'w1'), ('run', 'w1'), ('ran', 'w1')])  # never the API key the default became meanwhile

    def test_a_team_draft_fixes_its_account_before_the_lock_is_let_go(self):
        m, store = self.m, self.store
        store.data['accounts'].append(dict(id='w2', provider='codex', name='另一個', type='login'))
        store.data['settings']['defaultAccounts'] = {'codex': 'w1'}
        store.data['bots'].append(dict(id='c', name='管理員', isAdmin=True, provider='codex', account='w2', model='', allowCommands=[], messages=[], chats=[]))  # its own account is not the one used
        app = m.App(('127.0.0.1', 0), store, self.temp.name, 'local-token'); seen = []
        def attempt(job_id, prompt, p, model, run_bot, inventory, final):
            with store.lock: seen.append((store.find('jobs', job_id).get('ran', [''] * 3)[2], run_bot['account'], run_bot.get('pinnedAccount')))
        try:
            with mock.patch.object(app, '_run_attempt', side_effect=attempt), self.assertRaises(RuntimeError): app.draft_team('寫一份行銷企劃', {})
        finally: app.server_close()
        self.assertEqual(seen, [('w1', 'w1', True)])  # removing w1 now sees the draft using it

    def test_a_default_removed_while_a_reply_was_on_its_way_stops_it(self):
        m, store = self.m, self.store
        store.data['settings']['defaultAccounts'] = {'codex': 'w1'}
        store.data['accounts'] = [a for a in store.data['accounts'] if a['id'] != 'w1']  # gone, the setting not yet cleared
        with store.lock: self.assertEqual(m.pinned_bot(dict(id='a', account=''), 'codex')['account'], 'w1')  # named, so the try stops (app.py): never ''
        with store.lock: self.assertEqual(m.pinned_bot(dict(id='a', account='', pinnedAccount=True), 'codex')['account'], '')  # already fixed to the CLI's own sign-in

if __name__ == '__main__': unittest.main()
