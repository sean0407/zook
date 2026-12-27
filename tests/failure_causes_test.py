# -*- coding: utf-8 -*-
"""Why a reply failed: a code the CLI gives comes before its words, limits are read per account and per model, a reply whose backups
failed too says what was wrong with each, and a message that could not be saved leaves nothing behind."""
import copy, datetime, http.client, importlib.util, json, os, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_failure_causes', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


M = load()


def iso(seconds_ago=0): return datetime.datetime.fromtimestamp(time.time() - seconds_ago, datetime.timezone.utc).isoformat()
def lines(*events): return '\n'.join(json.dumps(e) for e in events)


class WordsTest(unittest.TestCase):
    def test_a_rate_or_context_limit_is_not_a_used_up_plan(self):
        for text, kind in {
            'Error: Rate limit reached for gpt-x on tokens per min (TPM). Please try again in 1.2s.': 'rate',
            'Error: Context limit reached. Start a new conversation.': 'context',
            'Context window limit reached': 'context',
            '5-hour limit reached, resets 3pm': 'quota', 'Claude usage limit reached.': 'quota', 'Weekly limit reached': 'quota',
            'rate limit reached: insufficient_quota': 'quota',
        }.items(): self.assertEqual(M.classify_error(text), kind, text)

    def test_cursor_asks_to_wait_only_when_it_is_too_many_requests(self):
        self.assertEqual(M.cursor_error('API error: 429 too many requests, rate limit'), '')  # left to the shared sorting
        self.assertEqual(M.cli_failure('cursor', 'API error: 429 too many requests, rate limit')[0], 'rate')
        self.assertIn('額度用完', M.cursor_error("You've hit your usage limit"))
        self.assertIn('額度用完', M.cursor_error('out of requests this month'))
        self.assertIn('還沒登入', M.cursor_error('Error: Not logged in'))


class CodesTest(unittest.TestCase):
    def test_the_code_comes_before_the_words(self):
        cases = [
            ('codex', lines({'type': 'turn.failed', 'error': {'message': 'usage limit', 'codexErrorInfo': 'contextWindowExceeded'}}), 'context'),
            ('codex', lines({'type': 'error', 'message': json.dumps({'error': {'type': 'invalid_request_error', 'code': 'context_length_exceeded', 'message': 'x'}})}), 'context'),
            ('codex', lines({'type': 'error', 'message': json.dumps({'error': {'type': 'rate_limit_exceeded', 'message': 'limit reached'}})}), 'rate'),
            ('claude', lines({'type': 'assistant', 'error': 'authentication_failed', 'message': {'content': []}}, {'type': 'result', 'is_error': True, 'result': 'hm'}), 'auth'),
            ('claude', lines({'type': 'result', 'is_error': True, 'api_error_status': 529, 'result': 'hm'}), 'busy'),
            ('claude', lines({'type': 'assistant', 'error': 'rate_limit', 'message': {'content': []}}, {'type': 'result', 'is_error': True, 'result': 'hm'}), 'rate'),
            # Claude gives the same code for both; whether the plan's limit refused it is in its limit event
            ('claude', lines({'type': 'rate_limit_event', 'rate_limit_info': {'status': 'rejected'}}, {'type': 'assistant', 'error': 'rate_limit', 'message': {'content': []}}, {'type': 'result', 'is_error': True, 'result': 'hm'}), 'quota'),
        ]
        for kind, output, expected in cases: self.assertEqual(M.reported_kind(kind, output, ''), expected, output)

    def test_what_the_bot_or_its_tools_wrote_is_not_a_code(self):
        output = lines({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': '{"error":{"code":"insufficient_quota"}}'}, 'code': 'insufficient_quota'},
                       {'type': 'user', 'error': 'billing_error', 'message': {'content': []}},
                       {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'authentication_failed'}]}},
                       {'type': 'turn.failed', 'error': {'message': 'something went sideways'}})
        self.assertEqual(M.reported_kind('codex', output, ''), '')
        self.assertEqual(M.reported_kind('gemini', lines({'type': 'error', 'code': 'insufficient_quota'}), ''), '')  # its output is the reply itself
        for odd in ('', '[1]', '{"type":"error","error":[1],"message":5}', '{"type":"error","code":{"a":1}}', '{"type":"error","message":"{\\"error\\":3}"}'):
            self.assertEqual(M.reported_kind('codex', odd, ''), '', odd)


class CardTest(unittest.TestCase):
    def info(self, error, **more): return M.failure_info(dict(status='failed', error=error, **more))

    def test_the_closing_words_about_billing_are_not_a_used_up_limit(self):
        for text in ('自動配的 Codex 現在不能用（還沒確認是訂閱帳號）。Zook 只用訂閱額度，請到「各模型使用量」確認，或在編輯 Bot 換模型。',
                     'Codex 沒有回覆（無法回覆（CLI 回報錯誤））；備用的 Claude 沒有改用：還沒確認是訂閱帳號。Zook 只用訂閱額度，不用 API 計費。'):
            self.assertNotEqual(self.info(text)['kind'], 'quota', text)
        self.assertEqual(self.info('Codex 沒有回覆（額度已用完）；備用的 Claude 沒有改用：還沒確認是訂閱帳號。Zook 只用訂閱額度，不用 API 計費。')['kind'], 'quota')

    def test_a_reported_kind_is_not_overruled_by_a_word_in_the_sentence(self):
        self.assertEqual(self.info('Codex 額度已用完；Grok 現在收到太多請求。', errorKind='rate')['kind'], 'busy')

    def test_the_time_shown_belongs_to_the_model_on_the_card(self):
        with tempfile.TemporaryDirectory() as d:
            store = M.Store(Path(d)); bot = store.data['bots'][0]; other = '2099-01-01T00:00:00Z'
            tries = [('codex', '', '', '額度已用完'), ('claude', '', '', '額度已用完')]
            def after_both(message, **last):  # the backup before the last one was used up as well, and its own time was noted
                job = dict(status='failed', quotaResetAt=other); M.failed_before(store, bot, job, tries); job.update(last)
                job['error'] = M.failed_after(job, message); return M.failure_info(job)
            unknown = M.ERROR_MESSAGES['unknown'] % 'Gemini'
            self.assertNotIn('resetAt', after_both(unknown))  # not known for the first one: no time at all
            store.data['quota'] = {'codex': dict(windows=[dict(label='每週', usedPercent=100, resetsAt=time.time() + 3600)], updatedAt=iso(10))}
            self.assertEqual(after_both(unknown)['resetAt'], M.quota_reset_at(store, 'codex', ''))
            used_up = M.ERROR_MESSAGES['quota'] % 'Cursor'
            self.assertNotIn('resetAt', after_both(used_up, errorKind='quota'))  # the last one gave no time of its own
            self.assertEqual(after_both(used_up, errorKind='quota', quotaResetAt='2098-01-01T00:00:00Z')['resetAt'], '2098-01-01T00:00:00Z')


class PhoneTest(unittest.TestCase):
    def test_a_failed_reply_says_why_and_what_to_do(self):
        with tempfile.TemporaryDirectory() as d:
            store = M.Store(Path(d)); bot = store.data['bots'][0]
            for kind, words in (('quota', '額度'), ('auth', '登入'), ('busy', '太忙')):
                store.data['jobs'] = [dict(id='j', botId=bot['id'], messageId='m1', status='failed', error=M.ERROR_MESSAGES[kind] % 'Codex', errorKind=kind)]
                bot['messages'] = [dict(id='m1', role='assistant', content='', status='failed', createdAt='t')]
                sent = M.mobile_bot(store, bot)['messages'][0]
                self.assertEqual(sent['status'], 'failed'); self.assertIn(words, sent['content']); self.assertIn('下一步', sent['content'])
                self.assertEqual(bot['messages'][0]['content'], '')  # only what the phone is sent
            store.data['jobs'] = []
            self.assertEqual(M.mobile_bot(store, bot)['messages'][0]['content'], '')  # its record is gone: the App has its own sentence

    def test_an_older_failed_reply_keeps_its_reason_and_next_step(self):
        with tempfile.TemporaryDirectory() as d:
            store = M.Store(Path(d)); bot = store.data['bots'][0]; busy = M.ERROR_MESSAGES['rate'] % 'Gemini'
            before = ''.join('Claude（%s） 額度已用完；' % ('很長的帳號名稱' * 5) for _ in range(7))
            old = dict(id='old', botId=bot['id'], messageId='m1', status='failed', createdAt=iso(60), error=before + busy, errorKind='rate', failureKind='busy', failureCard='gemini')
            done = [dict(id='j%d' % n, botId=bot['id'], messageId='n%d' % n, status='completed', createdAt=iso(30)) for n in range(M.JOBS_FULL_PER_BOT)]
            store.data['jobs'] = [old] + done; whole = M.failure_info(old), M.failure_for_phone('m1')
            self.assertTrue(M.trim_jobs(store)); self.assertTrue(old['slim'])
            self.assertEqual((M.failure_info(old), M.failure_for_phone('m1')), whole)


class ModelLimitTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.store = M.Store(Path(self.temp.name) / 'data')
        soon = time.time() + 86400; row = lambda label, used: dict(label=label, usedPercent=used, resetsAt=soon)
        self.store.data['quota'] = {'claude': dict(windows=[row('5 小時', 20), row('每週', 40), row('每週（Opus）', 100), row('每週（Sonnet）', 10)], updatedAt=iso(10))}

    def test_only_the_limits_of_the_model_in_use_count(self):
        out = lambda model: M.quota_exhausted(self.store, 'claude', model)
        self.assertFalse(out('sonnet')); self.assertFalse(out('claude-sonnet-4-5')); self.assertFalse(out('haiku'))
        self.assertTrue(out('opus')); self.assertTrue(out('claude-opus-4-5[1m]'))
        self.assertTrue(out('')); self.assertTrue(out('opusplan'))  # not known which one it will use
        self.assertFalse(M.backup_low(self.store, 'claude', '', 'sonnet')); self.assertTrue(M.backup_low(self.store, 'claude', '', 'opus'))
        self.assertEqual(M.quota_reset_at(self.store, 'claude', '', 'sonnet'), ''); self.assertTrue(M.quota_reset_at(self.store, 'claude', '', 'opus'))

    def test_a_limit_shared_by_every_model_still_counts(self):
        self.store.data['quota']['claude']['windows'][1]['usedPercent'] = 100
        self.assertTrue(M.quota_exhausted(self.store, 'claude', 'sonnet'))

    def test_the_cards_still_show_every_limit(self):
        self.assertEqual(len(M.quota_view(self.store, 'claude')['windows']), 4)


class NotSavedTest(unittest.TestCase):
    """The disk is full just as a message is taken in."""
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = M.Store(Path(self.temp.name) / 'data'); self.app = M.App(('127.0.0.1', 0), self.store, self.temp.name, 'local-token')
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        self.addCleanup(self.app.server_close); self.addCleanup(self.app.shutdown)
        self.bot = self.store.data['bots'][0]; self.bot['provider'] = 'codex'; M.ensure_chats(self.bot)
        self.bot['messages'].extend([dict(id='u0', role='user', content='舊問題', createdAt='t'), dict(id='a0', role='assistant', content='舊回答', status='completed', createdAt='t')])
        self.started = []; start = mock.patch.object(M.App, 'start_job', lambda app, job, *a: self.started.append(job['id'])); start.start(); self.addCleanup(start.stop)

    def full(self): return mock.patch.object(self.store, 'save', side_effect=OSError(28, 'No space left on device'))

    def req(self, path, body):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=15)
        conn.request('POST', path, json.dumps(body).encode(), {'Authorization': 'Bearer local-token'})
        resp = conn.getresponse(); data = json.loads(resp.read()); conn.close()
        return resp.status, data

    def test_a_message_that_was_not_saved_leaves_no_reply_behind(self):
        before, chat = copy.deepcopy(self.bot['messages']), copy.deepcopy([{k: v for k, v in c.items() if k != 'messages'} for c in self.bot['chats']])
        with self.full(): status, out = self.req('/api/chat', {'botId': self.bot['id'], 'content': '新問題'})
        self.assertEqual(status, 500); self.assertIn('空間', out['error'])
        self.assertEqual(self.bot['messages'], before); self.assertEqual(self.store.data['jobs'], []); self.assertEqual(self.started, [])
        self.assertEqual([{k: v for k, v in c.items() if k != 'messages'} for c in self.bot['chats']], chat)
        self.assertEqual(self.req('/api/chat', {'botId': self.bot['id'], 'content': '新問題'})[0], 202)  # there is room again
        self.assertEqual(len(self.started), 1)

    def test_the_earlier_answer_is_kept_when_answering_again_was_not_saved(self):
        before = copy.deepcopy(self.bot['messages'])
        with self.full(): self.assertGreaterEqual(self.req('/api/chat/redo', {'botId': self.bot['id'], 'mode': 'again'})[0], 500)
        self.assertEqual(self.bot['messages'], before); self.assertEqual(self.store.data['jobs'], [])

    def test_a_waiting_message_stays_in_line(self):
        self.bot['queue'] = [dict(id='q1', chatId=self.bot['chatId'], content='排隊的', createdAt='t')]
        with self.full(): self.app.queue_drain(self.bot['id'])
        self.assertEqual([e['id'] for e in self.bot['queue']], ['q1']); self.assertEqual(len(self.bot['messages']), 2)
        self.app.queue_drain(self.bot['id'])
        self.assertEqual((self.bot['queue'], len(self.started)), ([], 1))

    def test_a_message_that_could_not_join_the_line_is_not_sent_later(self):
        with self.full(), self.assertRaises(OSError): M.queue_add(self.store, self.bot, dict(content='沒存到'))
        self.assertFalse(self.bot.get('queue'))


CLI = r'''#!/usr/bin/env python3
import json, os, sys
here = os.path.dirname(os.path.abspath(sys.argv[0])); name = os.path.basename(sys.argv[0]); a = sys.argv[1:]
def mode(key):
    try: return open(os.path.join(here, key + '.mode')).read().strip()
    except OSError: return ''
who = mode(name + '-who') or 'claude.ai'
if name == 'codex' and a[:2] == ['login', 'status']: print('Logged in using ChatGPT' if who != 'out' else 'Not logged in'); sys.exit(0 if who != 'out' else 1)
if a[:2] == ['auth', 'status']: print(json.dumps({'loggedIn': who != 'out', 'authMethod': who})); sys.exit(0)
if a[:2] in (['auth', 'login'], ['auth', 'logout']) or a[:1] in (['login'], ['logout']): sys.exit(0)
if '--version' in a: print('9.9.9'); sys.exit(0)
said = sys.stdin.read()
open(os.path.join(here, 'asked.log'), 'a').write(name + '\n')
def fail(text, code=1, out=''):
    if out: print(out, flush=True)
    sys.stderr.write(text + '\n'); sys.exit(code)
m = mode(name)
if m == 'quota': fail("You've hit your usage limit.")
if m == 'auth': fail('Error: Not logged in')
if m == 'rate': fail('Error: Rate limit reached. Please try again in 1.2s.')
if m == 'crash': fail('Segmentation fault', 139)
if m == 'words': fail('Segmentation fault', 139, '條款寫著 usage limit 為每月 100 次，若顯示 not logged in 請重新整理')
if m == 'stdout': fail('warning: an option is deprecated', 1, 'Error: Not logged in')
if m == 'partial': fail(' ', 1, '報告寫到一半，共有三個重點。')
if m == 'partial-error': fail('', 1, '報告寫到一半，共有三個重點。\nError: Rate limit reached')
if m == 'secrets': fail('', 1, '報告在 %s/報告.md\nkey=FAKEfake1234567890\nAuthorization: Bearer FAKEfake1234567890' % os.path.expanduser('~'))
if m in ('about', 'about-crash'): fail('', 1 if m == 'about' else 139, '條款寫著 usage limit 為每月 100 次，若顯示 not logged in 請重新整理')
if m in ('killed', 'shell-killed'):
    print('Error: Not logged in', flush=True)
    if m == 'killed': os.kill(os.getpid(), 9)
    sys.exit(137)
if m == 'badkey': fail('ApiError: API_KEY_INVALID')
if m == 'silent': print(json.dumps({'type': 'turn.completed', 'usage': {}})); sys.exit(0)
if name == 'codex': print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'codex 回答'}}))
elif name == 'claude': print(json.dumps({'type': 'result', 'result': 'claude 回答', 'is_error': False}))
else: print(name + ' 回答')
'''


class ReplyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); self.addCleanup(self.temp.cleanup)
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        for name in ('codex', 'claude', 'gemini'): cli = self.root / 'bin' / name; cli.write_text(CLI, encoding='utf-8'); cli.chmod(0o755)
        self.proc = None; self.start(); self.addCleanup(self.stop)
        self.bot = self.req('POST', '/api/bots', {'name': 'F', 'provider': 'codex'})[1]

    def start(self):
        env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_CLI_DIRS=str(self.root / 'bin'), ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1',
                   ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0', ZOOK_SECRETS_DIR=str(self.root / 'secrets'))
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def stop(self):
        if self.proc.poll() is None: self.proc.terminate(); self.proc.wait(timeout=10)
        self.proc.stdout.close()

    def edit(self, change):
        self.stop(); path = self.root / 'data/swarmr.json'; data = json.loads(path.read_text()); change(data); path.write_text(json.dumps(data)); self.start()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=20)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); data = resp.read(); conn.close()
        return resp.status, json.loads(data)

    def mode(self, **modes):
        for name, value in modes.items(): (self.root / 'bin' / (name.replace('_', '-') + '.mode')).write_text(value)

    def me(self): return next(b for b in self.req('GET', '/api/state')[1]['bots'] if b['id'] == self.bot['id'])

    def until(self, job_id):
        end = time.time() + 30
        while time.time() < end:
            job = self.req('GET', '/api/jobs/' + job_id)[1]
            if job['status'] != 'running': return job
            time.sleep(0.1)
        self.fail('no reply')

    def ask(self, text='hi', bot=None): return self.until(self.req('POST', '/api/chat', {'botId': (bot or self.bot)['id'], 'content': text})[1]['jobId'])

    def test_every_model_failed_says_what_was_wrong_with_each(self):
        self.req('PATCH', '/api/settings', {'fallbacks': ['claude']})
        self.mode(codex='quota', claude='crash')
        job = self.ask()
        self.assertEqual(job['status'], 'failed'); self.assertIn('Codex 額度已用完', job['error']); self.assertIn('Claude 沒有完成', job['error'])
        self.assertEqual((job['failure']['kind'], job['failure']['retry']), ('quota', False))
        self.assertEqual(next(a for a in job['failure']['actions'] if a['action'] == 'usage')['id'], 'codex')  # the card of the one that is used up
        self.assertNotIn('failedBefore', job)
        self.mode(claude='rate')
        job = self.ask()
        self.assertIn('Codex 額度已用完', job['error']); self.assertEqual(job['failure']['kind'], 'busy')  # the last one said it can be tried again
        self.mode(codex='crash', claude='')
        self.assertEqual(self.ask()['status'], 'completed')

    def test_a_backup_that_may_not_run_does_not_hide_why_the_first_failed(self):
        self.req('PATCH', '/api/settings', {'fallbacks': ['claude']})
        self.mode(codex='auth', claude_who='out')
        job = self.ask()
        self.assertEqual(job['status'], 'failed'); self.assertIn('備用的 Claude', job['error']); self.assertEqual(job['failure']['kind'], 'auth')

    def test_a_matched_model_that_is_missing_or_signed_out(self):
        def matched(data): next(b for b in data['bots'] if b['id'] == self.bot['id'])['autoAssigned'] = True
        self.mode(codex_who='out'); self.edit(matched)
        job = self.ask()
        self.assertEqual((job['status'], job['failure']['kind']), ('failed', 'auth'), job['error'])
        (self.root / 'bin/codex').rename(self.root / 'codex-away')
        job = self.ask()
        self.assertEqual((job['status'], job['failure']['kind']), ('failed', 'install'), job['error']); self.assertIn('請先安裝', job['error'])

    def test_what_a_plain_text_cli_wrote_before_it_crashed_is_not_the_reason(self):
        bot = self.req('POST', '/api/bots', {'name': 'G', 'provider': 'gemini'})[1]
        self.mode(gemini='words')
        self.assertEqual(self.ask(bot=bot)['errorKind'], 'unknown')
        self.mode(gemini='quota')
        self.assertEqual(self.ask(bot=bot)['errorKind'], 'quota')
        self.mode(gemini='badkey')
        job = self.ask(bot=bot)
        self.assertEqual((job['errorKind'], job['failure']['kind'], job['failure']['retry']), ('auth', 'auth', False)); self.assertIn('API 金鑰', job['error'])

    def test_a_custom_cli_may_say_why_in_its_ordinary_output(self):
        cli = self.root / 'bin/mine'; cli.write_text(CLI, encoding='utf-8'); cli.chmod(0o755)
        item = self.req('POST', '/api/accounts/custom', {'name': 'Mine', 'command': 'mine'})[1]
        bot = self.req('POST', '/api/bots', {'name': 'M', 'provider': item['id']})[1]
        self.mode(mine='stdout')
        self.assertEqual(self.ask(bot=bot)['errorKind'], 'auth')  # a warning beside it says nothing
        self.mode(mine='rate')
        self.assertEqual(self.ask(bot=bot)['errorKind'], 'rate')

    def test_a_cli_without_error_output_is_not_taken_for_signed_out(self):
        cli = self.root / 'bin/mine'; cli.write_text(CLI, encoding='utf-8'); cli.chmod(0o755)
        item = self.req('POST', '/api/accounts/custom', {'name': 'Mine', 'command': 'mine'})[1]
        for name, provider in (('gemini', 'gemini'), ('mine', item['id'])):
            bot = self.req('POST', '/api/bots', {'name': name, 'provider': provider})[1]
            words = '報告寫到一半，共有三個重點。'
            for mode, kind, kept in (('about', 'auth', ''), ('about-crash', 'unknown', '條款寫著 usage limit 為每月 100 次，若顯示 not logged in 請重新整理'), ('killed', 'auth', ''), ('shell-killed', 'auth', ''),
                                     ('partial', 'unknown', words), ('partial-error', 'rate', words)):
                with self.subTest(name=name, mode=mode):
                    self.mode(**{name: mode}); job = self.ask(bot=bot)
                    message = next(b for b in self.req('GET', '/api/state')[1]['bots'] if b['id'] == bot['id'])['messages'][-1]
                    self.assertEqual((job['status'], job['errorKind'], message['content']), ('failed', kind, kept)); self.assertEqual('尚未登入' in job['error'], kind == 'auth')
                    self.assertEqual(message.get('note'), '這則回覆可能沒有完成' if kept else None)

    def test_keys_in_what_is_kept_reach_neither_the_record_nor_the_phone(self):
        bot = self.req('POST', '/api/bots', {'name': 'G', 'provider': 'gemini'})[1]; self.mode(gemini='secrets'); job = self.ask(bot=bot)
        views = [json.dumps(job, ensure_ascii=False)] + [json.dumps(self.req('GET', path)[1], ensure_ascii=False) for path in ('/api/state', '/api/mobile/bots/' + bot['id'])]
        self.stop(); kept = [p.read_bytes().decode('utf-8', 'replace') for p in (self.root / 'data').rglob('*') if p.is_file()]; views.append(' '.join(kept))
        for view in views: self.assertNotIn('FAKEfake', view); self.assertNotIn(os.path.expanduser('~') + '/報告.md', view)
        self.assertIn('~/報告.md', views[1]); self.assertTrue(any('FAKE' not in x and '[redacted]' in x for x in kept))

    def test_an_empty_answer_is_said_in_plain_words(self):
        self.mode(codex='silent')
        job = self.ask()
        self.assertEqual(job['status'], 'failed'); self.assertNotIn('CLI', job['error']); self.assertIn('沒有回任何內容', job['error'])

    def test_waiting_messages_stay_until_the_sign_in_works(self):
        self.mode(codex='auth')
        def waiting(data):
            bot = next(b for b in data['bots'] if b['id'] == self.bot['id'])
            bot['queue'] = [dict(id='q%d' % n, chatId=bot['chatId'], content='第 %d 則' % n, createdAt='t') for n in (1, 2, 3)]
        self.edit(waiting)  # opening Zook sends the first one
        end = time.time() + 20
        while time.time() < end and not any(m.get('status') == 'failed' for m in self.me()['messages']): time.sleep(0.1)
        time.sleep(1.5); me = self.me()
        self.assertEqual([e['id'] for e in me['queue']], ['q2', 'q3']); self.assertEqual([m['content'] for m in me['messages'] if m['role'] == 'user'], ['第 1 則'])
        phone = [m for m in self.req('GET', '/api/mobile/bots/' + self.bot['id'])[1]['messages'] if m['status'] == 'queued']
        self.assertEqual([m['note'] for m in phone], ['排隊中，上一則重試成功後就會送出'] * 2)
        self.edit(lambda data: None); time.sleep(1.5); me = self.me()  # Zook opened again: still held
        self.assertEqual([e['id'] for e in me['queue']], ['q2', 'q3']); self.assertEqual([m['content'] for m in me['messages'] if m['role'] == 'user'], ['第 1 則'])
        self.mode(codex='')
        self.assertEqual(self.req('POST', '/api/chat/redo', {'botId': self.bot['id'], 'mode': 'again'})[0], 202)
        end = time.time() + 20
        while time.time() < end and (self.me().get('queue') or any(m.get('status') == 'running' for m in self.me()['messages'])): time.sleep(0.1)
        me = self.me(); self.assertFalse(me.get('queue'))
        self.assertEqual([(m['role'], m.get('status')) for m in me['messages']], [('user', None), ('assistant', 'completed')] * 3)

    def test_other_failures_do_not_hold_the_line(self):
        self.mode(codex='crash')
        def waiting(data):
            bot = next(b for b in data['bots'] if b['id'] == self.bot['id'])
            bot['queue'] = [dict(id='q%d' % n, chatId=bot['chatId'], content='第 %d 則' % n, createdAt='t') for n in (1, 2)]
        self.edit(waiting)
        end = time.time() + 20
        while time.time() < end and sum(m.get('status') == 'failed' for m in self.me()['messages']) < 2: time.sleep(0.1)
        self.assertFalse(self.me().get('queue'))

    def test_signing_in_with_another_account_forgets_the_old_limits(self):
        full = {'windows': [{'label': '5 小時', 'usedPercent': 100, 'resetsAt': time.time() + 3600}], 'updatedAt': iso()}
        self.edit(lambda data: data.update(quota={'claude': full, 'codex': full, 'claude@other': full}))
        kept = lambda: sorted((json.loads((self.root / 'data/swarmr.json').read_text()).get('quota') or {}))
        self.assertEqual(self.req('POST', '/api/accounts/claude/logout', {})[0], 200)
        self.assertEqual(kept(), ['claude@other', 'codex'])  # only that sign-in's own
        self.assertEqual(self.req('POST', '/api/accounts/codex/login', {})[0], 202)  # signed in anew without signing out first
        end = time.time() + 15
        login = lambda: (next(p for p in self.req('GET', '/api/accounts')[1]['providers'] if p['id'] == 'codex').get('login') or {}).get('state')
        while time.time() < end and login() == 'running': time.sleep(0.1)
        self.assertEqual((login(), kept()), ('succeeded', ['claude@other']))


if __name__ == '__main__': unittest.main()
