# -*- coding: utf-8 -*-
"""#377: a new Bot's first message introduces itself and asks one key question with 2-4 options; made once, never again."""
import http.client, importlib.util, json, os, subprocess, sys, tempfile, threading, time, unittest
from unittest import mock
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
CLI = '''#!/usr/bin/env python3
import json, os, sys
if 'login' in sys.argv: print('Logged in using ChatGPT'); sys.exit(0)
if set(sys.argv) & {'--help', '--version', 'models', 'app-server'}: sys.exit(0)
prompt = sys.stdin.read()
if '第一次見到使用者' in prompt and os.environ.get('INTRO_SLOW'): import time; time.sleep(3)
if '第一次見到使用者' not in prompt:
    print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': '一般回覆'}}, ensure_ascii=False)); sys.exit(0)
open(os.environ['INTRO_LOG'], 'a').write(json.dumps(sys.argv[1:]) + '\\n' + prompt + '\\n=====\\n')
said = '嗨，我是硬碟空間管理員 👋 我可以幫你找出是什麼在吃硬碟空間，刪除前一定會先問過你。\\n要先從哪台電腦開始看？\\n\\n【選項】\\n- Mac mini\\n- 筆電\\n- 兩台都要'
print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': said}}, ensure_ascii=False))  # as Codex reports a reply
'''


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_intro', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


class IntroParseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.m = load()

    def test_never_on_api_billing_a_used_up_budget_or_limit(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store = self.m.Store(Path(temp.name) / 'data'); self.m._active['data'] = store.data
        store.data['accounts'] = [dict(id='k' * 32, provider='codex', name='API', type='key')]
        store.data['autoStatus'] = {'codex': dict(signedIn=True, billed=False, checkedAt=time.time()), 'claude': dict(signedIn=True, billed=True, checkedAt=time.time())}  # checked just now
        bot = dict(id='b', name='x')
        self.assertEqual(self.m.intro_blocked(store, bot, 'codex', ''), '')
        self.assertEqual(self.m.intro_blocked(store, bot, 'codex', 'k' * 32), 'API 計費')
        self.assertTrue(self.m.intro_blocked(store, bot, 'claude', ''))  # billed: not a subscription
        self.assertTrue(self.m.intro_blocked(store, bot, 'grok', ''))  # its tools cannot all be switched off
        store.data['quota'] = {'codex': {'windows': [{'label': '5 小時', 'usedPercent': 100, 'resetsAt': time.time() + 3600}]}}
        self.assertEqual(self.m.intro_blocked(store, bot, 'codex', ''), '額度已用完')

    def test_not_while_preparing_and_on_the_bots_own_model(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store = self.m.Store(Path(temp.name) / 'data'); self.m._active['data'] = store.data
        store.data['autoStatus'] = {'codex': dict(signedIn=True, billed=False, checkedAt=time.time())}
        bot = dict(id='b', name='x', provider='codex', model='gpt-own', preparing=True, messages=[]); store.data['bots'] = [bot]
        app = type('App', (self.m.Intros,), {})(); app.store = store
        app.make_intro('b')  # still being prepared (#374): nothing made, no error
        self.assertNotIn('greeted', bot)
        bot.pop('preparing')
        self.assertEqual(app._intro_choice(bot)[0], ('codex', 'gpt-own', ''))

    def test_two_requests_at_once_run_the_model_once(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store = self.m.Store(Path(temp.name) / 'data'); self.m._active['data'] = store.data
        store.data['autoStatus'] = {'codex': dict(signedIn=True, billed=False, checkedAt=time.time())}
        store.data['bots'] = [dict(id='b', name='x', provider='codex', messages=[])]
        runs = []
        class App(self.m.Intros):
            def __init__(s): s.store = store
            def _intro_tmp(s): return Path(temp.name)
            def _intro_run(s, *a, **k): runs.append(1); time.sleep(.5); return dict(content='嗨，我是 x。')
        app = App()
        with mock.patch.object(self.m, 'find_cli', return_value='/bin/true'):
            threads = [threading.Thread(target=app.make_intro, args=('b',)) for _ in range(2)]
            for t in threads: t.start()
            for t in threads: t.join()
        self.assertEqual(len(runs), 1); self.assertEqual(len(store.data['bots'][0]['messages']), 1)

    def test_on_the_default_account_the_greeting_uses_the_chosen_default(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store = self.m.Store(Path(temp.name) / 'data'); self.m._active['data'] = store.data
        a, b = 'a' * 32, 'b' * 32
        store.data['accounts'] = [dict(id=a, provider='codex', name='個人', type='login'), dict(id=b, provider='codex', name='工作', type='login')]
        store.data['settings']['defaultAccounts'] = {'codex': a}  # #386
        store.data['autoStatus'] = {k: dict(signedIn=True, billed=False, checkedAt=time.time()) for k in ('codex', 'codex@' + a, 'codex@' + b)}
        app = type('App', (self.m.Intros,), {})(); app.store = store
        on_default, own = dict(id='x', name='x', provider='codex', account=''), dict(id='y', name='y', provider='codex', account=b)
        self.assertEqual(app._intro_choice(on_default)[0][2], a); self.assertEqual(self.m.intro_keys(store, on_default), ['codex@' + a])
        self.assertEqual(app._intro_choice(own)[0][2], b)  # an account of its own: that one

    def test_a_default_removed_while_the_greeting_is_checked_stops_it(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store = self.m.Store(Path(temp.name) / 'data'); self.m._active['data'] = store.data
        a = 'a' * 32
        store.data['accounts'] = [dict(id=a, provider='codex', name='個人', type='login')]
        store.data['settings']['defaultAccounts'] = {'codex': a}
        store.data['autoStatus'] = {k: dict(signedIn=True, billed=False, checkedAt=time.time()) for k in ('codex', 'codex@' + a)}
        store.data['bots'] = [dict(id='b', name='x', provider='codex', account='', messages=[])]
        runs, seen = [], []
        class App(self.m.Intros):
            def __init__(s): s.store = store
            def _intro_tmp(s): return Path(temp.name)
            def _intro_run(s, *args, **k): runs.append(args); return dict(content='嗨，我是 x。', usage={'input': 1})
        app = App()
        def removed(store_, keys):  # between the two locks: the removal check sees the greeting, then the account goes anyway
            with store.lock: seen.append(dict(app.intro_ran)); store.data['accounts'] = []
        with mock.patch.object(self.m, 'find_cli', return_value='/bin/true'), mock.patch.object(self.m, 'auto_recheck', removed), mock.patch.object(self.m, 'budget_add') as spent:
            app.make_intro('b')
        self.assertEqual(seen, [{'b': a}]); self.assertEqual(runs, []); spent.assert_not_called()  # never on the CLI's own sign-in, nothing counted
        self.assertNotIn('greeted', store.data['bots'][0]); self.assertEqual(app.intro_ran, {})

    def test_an_api_key_the_user_chose_is_used_for_the_greeting(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store = self.m.Store(Path(temp.name) / 'data'); self.m._active['data'] = store.data
        k = 'c' * 32
        store.data['accounts'] = [dict(id=k, provider='codex', name='金鑰', type='key')]
        store.data['autoStatus'] = {'codex': dict(signedIn=True, billed=True, checkedAt=time.time())}  # the CLI's own sign-in is billed
        app = type('App', (self.m.Intros,), {})(); app.store = store
        on_default, own = dict(id='x', name='x', provider='codex', account=''), dict(id='y', name='y', provider='codex', account=k)
        self.assertTrue(app._intro_choice(on_default)[1])  # not the user's choice and billed per use: still blocked
        self.assertEqual(self.m.intro_blocked(store, {}, 'codex', k), 'API 計費')  # one Zook would pick itself (prepare.py): still blocked
        self.assertEqual(app._intro_choice(own), (('codex', '', k), ''))  # the Bot's own API key: the user agreed to pay per use
        store.data['settings']['defaultAccounts'] = {'codex': k}
        self.assertEqual(app._intro_choice(on_default), (('codex', '', k), ''))  # the 預設 the user chose
        with mock.patch.object(self.m, 'secret_get', return_value='sk-test'):
            env = self.m.intro_env('codex', store.data['accounts'][0])
        self.assertEqual((env.get('CODEX_API_KEY'), env.get('OPENAI_API_KEY')), ('sk-test', 'sk-test'))  # runs on that key, never the CLI's own sign-in
        self.assertNotIn('ANTHROPIC_API_KEY', env)

    def test_options_are_read_from_the_end_and_taken_out_of_the_text(self):
        made = self.m.parse_intro('嗨，我是小香。\n要先看哪一款？\n\n【選項】\n- 體香膏\n- 香水')
        self.assertEqual(made, dict(greeting='嗨，我是小香。\n要先看哪一款？', options=['體香膏', '香水']))
        broken = self.m.parse_intro('嗨，我是小香。要先看哪一款？\n【選項】\n體香膏')  # not as asked: the text only, never an error
        self.assertEqual(broken, dict(greeting='嗨，我是小香。要先看哪一款？', options=[]))
        self.assertEqual(self.m.parse_intro('/goal 嗨\u202e')['greeting'], 'goal 嗨')  # never a slash command or a hidden character
        self.assertIsNone(self.m.parse_intro('   '))
        self.assertLessEqual(len(self.m.parse_intro('嗨' * 900)['greeting']), 401)

    def test_the_models_own_notes_above_the_message_are_not_shown(self):
        made = self.m.parse_intro('General assistant; memory has no user name/稱呼. So no name greeting.\n\n<<<開場白>>>\n你好，我是小香。要先看哪一款？\n【選項】\n- 體香膏\n- 香水')
        self.assertEqual(made, dict(greeting='你好，我是小香。要先看哪一款？', options=['體香膏', '香水']))  # #401
        self.assertIsNone(self.m.parse_intro('notes only\n<<<開場白>>>\n'))
        self.assertEqual(self.m.parse_intro('note ' * 5000 + '\n<<<開場白>>>\n你好')['greeting'], '你好')  # however long the notes are
        self.assertEqual(self.m.parse_intro('notes\n<<<開場白>>>你好')['greeting'], '你好')
        for mark in ('**<<<開場白>>>**', '## <<<開場白>>>', '<<<開場白>>>：', '**<<<開場白>>>：**', '**<<<開場白>>>**:', '`<<<開場白>>>`', '> <<<開場白>>>'):
            for gap in ('\n', '\r\n', ''): self.assertEqual(self.m.parse_intro('notes\n' + mark + gap + '你好')['greeting'], '你好', mark)
        for gap in ('\n', ''): self.assertEqual(self.m.parse_intro('notes\n<<<開場白>>>' + gap + '**你好**')['greeting'], '**你好**')  # the message's own bold stays
        for notes in ('General assistant; memory has no user name.', "Don't use memories. "):  # #403: the mark at the end of the notes' line
            for gap in ('\n', '\n\n', ''): self.assertEqual(self.m.parse_intro(notes + '<<<開場白>>>' + gap + '你好')['greeting'], '你好')
        self.assertEqual(self.m.parse_intro('notes\n<<<開場白>>>\n你好\n<<<開場白>>>\n')['greeting'], '你好')  # used as a closing mark too
        self.assertEqual(self.m.parse_intro('notes<<<開場白>>>你好<<<開場白>>>補充內部筆記')['greeting'], '你好')
        self.assertEqual(self.m.parse_intro('I write <<<開場白>>> first.\n<<<開場白>>>\n你好\n【選項】\n- 甲\n- 乙\n<<<開場白>>>\nnotes'), dict(greeting='你好', options=['甲', '乙']))
        M = '<<<開場白>>>'
        for text in ('n\n' + M + '\n你好\n' + M + '\n不要用【選項】',  # the word alone is not an option block
                     'I will write ' + M + ' now.\n' + M + '\n你好', 'n\n' + M + '\n \n' + M + '\n你好',
                     'n\n** ' + M + ' **\n你好', 'n\n```\n' + M + '\n```\n你好', 'n\n```' + M + '```\n你好', 'n\n*' + M + '*\n你好', 'n\n***' + M + '***\n你好'):
            self.assertEqual(self.m.parse_intro(text)['greeting'], '你好', text)
        self.assertEqual(self.m.parse_intro('**notes**\n' + M + '\n**你好**')['greeting'], '**你好**')
        self.assertEqual(self.m.parse_intro('notes. ' + M + '\n你好\n' + M + '\n以上是開場白。')['greeting'], '你好')
        named = '你好，我是【訊息】小幫手，負責整理通知。'  # the Bot's own words stay
        for text in (named, 'notes\n<<<開場白>>>\n' + named): self.assertEqual(self.m.parse_intro(text)['greeting'], named)
        self.assertEqual(self.m.parse_intro('要先做哪個？\n【選項】\n- 整理【訊息】\n- 乙'), dict(greeting='要先做哪個？', options=['整理【訊息】', '乙']))

    def test_memory_that_has_nothing_to_do_with_the_bot_is_not_to_be_used(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store = self.m.Store(Path(temp.name) / 'data'); self.m._active['data'] = store.data
        store.data['memories'] = [dict(id='1', content='每天 10:00 收到郵件總覽')]
        for prompt in (self.m.intro_prompt(dict(name='測-甲'), store), self.m.prep_prompt(store, dict(name='測-甲'))):  # #400
            self.assertIn('直接有關的', prompt); self.assertIn('一般助理', prompt); self.assertIn('無關的不要用', prompt)
        self.assertIn('<<<開場白>>>', self.m.intro_prompt(dict(name='測-甲'), store))

    def test_the_users_own_memory_is_given_as_reference(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store = self.m.Store(Path(temp.name) / 'data'); self.m._active['data'] = store.data
        store.data['memories'] = [dict(id='1', content='我叫 Sean，有 Mac mini 和筆電'), dict(id='2', content='Bot 寫的', origin='bot')]
        prompt = self.m.intro_prompt(dict(name='硬碟空間管理員'), store)
        self.assertIn('我叫 Sean', prompt); self.assertNotIn('Bot 寫的', prompt)

    def test_source_follows_what_the_bot_is(self):
        a = dict(name='研發', jobTitle='研發', persona='細心', instructions='配方', color='#000')
        self.assertEqual(self.m.intro_source(a), self.m.intro_source(dict(a, color='#fff')))  # looks do not matter
        self.assertNotEqual(self.m.intro_source(a), self.m.intro_source(dict(a, persona='直接')))


class IntroServerTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name); self.log = self.root / 'intro.log'
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        cli = self.root / 'bin/codex'; cli.write_text(CLI); cli.chmod(0o755)
        env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='0', INTRO_LOG=str(self.log), ZOOK_SECRETS_DIR=str(self.root / 'secrets'))
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def bot_of(self, bot_id):
        return next(b for b in self.req('GET', '/api/state')[1]['bots'] if b['id'] == bot_id)

    def greeting_of(self, bot_id):
        for _ in range(150):
            bot = self.bot_of(bot_id)
            if bot.get('greeted'): return bot
            time.sleep(.1)
        self.fail('no greeting was made')

    def test_first_message_with_options_made_once(self):
        bot = self.req('POST', '/api/bots', {'name': '硬碟空間管理員', 'provider': 'codex', 'persona': '細心', 'permissionMode': 'bypass'})[1]
        msgs = self.greeting_of(bot['id'])['messages']
        self.assertEqual(len(msgs), 1); self.assertEqual(msgs[0]['role'], 'assistant'); self.assertEqual(msgs[0]['status'], 'completed')
        self.assertTrue(msgs[0]['content'].startswith('嗨，我是硬碟空間管理員')); self.assertNotIn('【選項】', msgs[0]['content'])
        self.assertEqual(msgs[0]['options'], ['Mac mini', '筆電', '兩台都要']); self.assertTrue(msgs[0].get('greeting'))
        log = self.log.read_text()
        self.assertIn('"--sandbox", "read-only"', log); self.assertIn('"--disable", "shell_tool"', log)  # no tools, as before
        self.req('PATCH', '/api/bots/' + bot['id'], {'name': '新名字', 'persona': '直接'})
        self.req('POST', '/api/bots/%s/intro' % bot['id'], {}); time.sleep(.5)
        self.assertEqual(self.log.read_text().count('====='), 1); self.assertEqual(len(self.bot_of(bot['id'])['messages']), 1)  # once only: no second run, no second message
        status, job = self.req('POST', '/api/chat', {'botId': bot['id'], 'content': '兩台都要'})  # a picked option is sent as if typed
        self.assertEqual(status, 202, job)
        for _ in range(100):
            if self.req('GET', '/api/jobs/' + job['jobId'])[1]['status'] != 'running': break
            time.sleep(.1)
        self.assertEqual(self.req('GET', '/api/jobs/' + job['jobId'])[1]['content'], '一般回覆')

    def test_an_older_bot_with_an_empty_conversation_is_greeted_when_opened(self):
        bot = next(b for b in self.req('GET', '/api/state')[1]['bots'] if not b.get('messages'))  # a starter Bot
        self.req('PATCH', '/api/bots/' + bot['id'], {'provider': 'codex'})
        self.assertEqual(self.req('POST', '/api/bots/%s/intro' % bot['id'], {})[0], 202)
        self.assertEqual(len(self.greeting_of(bot['id'])['messages']), 1)

    def test_a_conversation_already_started_is_not_greeted(self):
        self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close()
        env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='0', INTRO_LOG=str(self.log), ZOOK_SECRETS_DIR=str(self.root / 'secrets'), INTRO_SLOW='1')
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']
        bot = self.req('POST', '/api/bots', {'name': '香氛研發', 'provider': 'codex', 'persona': 'x'})[1]
        time.sleep(.5)
        status, job = self.req('POST', '/api/chat', {'botId': bot['id'], 'content': '你好'})
        self.assertEqual(status, 202, job)  # not 「已有執行中的工作」, and not queued behind the greeting
        for _ in range(100):
            if self.req('GET', '/api/jobs/' + job['jobId'])[1]['status'] != 'running': break
            time.sleep(.1)
        self.assertEqual(self.req('GET', '/api/jobs/' + job['jobId'])[1]['content'], '一般回覆')
        msgs = self.greeting_of(bot['id'])['messages']
        self.assertEqual([m['role'] for m in msgs], ['user', 'assistant'])  # the greeting came too late: not put in


if __name__ == '__main__': unittest.main()
