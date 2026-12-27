# -*- coding: utf-8 -*-
"""What a reply that was stopped, failed, was cut short or did not fit leaves for the next step (backend/zook/carry.py): the model is
told what may be done already, nothing is done twice by itself, and what was written is not lost."""
import http.client, importlib.util, json, os, signal, subprocess, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
# One fake for every CLI: call number n of a CLI prints bin/<name>.<n>.json, {out: [lines], err, code, wait}; the last one is used again.
FAKE = r'''#!/usr/bin/env python3
import json, os, sys, time
a = sys.argv[1:]; here = os.path.dirname(os.path.abspath(sys.argv[0])); name = os.path.basename(sys.argv[0])
if a[:2] == ['auth', 'status']: print(json.dumps({'loggedIn': True, 'authMethod': 'claude.ai'})); sys.exit(0)
if '--help' in a or '--version' in a or a in (['models'], ['login', 'status']): print('--json --prompt-file --output-format'); sys.exit(0)
prompt = open(a[a.index('--prompt-file') + 1]).read() if '--prompt-file' in a else sys.stdin.read()
log = os.path.join(here, name + '.log')
open(log, 'a').write(prompt + '\n=====\n')
n = open(log).read().count('\n=====\n')
while n > 1 and not os.path.exists(os.path.join(here, '%s.%d.json' % (name, n))): n -= 1
plan = json.load(open(os.path.join(here, '%s.%d.json' % (name, n))))
for line in plan['out']: print(line if isinstance(line, str) else json.dumps(line, ensure_ascii=False), flush=True)
if plan.get('wait'): open(os.path.join(here, 'waiting'), 'w').write(name); time.sleep(60)
sys.stderr.write(plan.get('err') or ''); sys.exit(plan.get('code') or 0)
'''
SHORT = '完整報告：第一章營收成長 12%，第二章成本下降，第三章建議先補貨。'
LONG = '分析結果：' + '第一季成長，第二季持平。' * 30
QUOTA, TOO_LONG = 'You have hit your usage limit.', 'context_length_exceeded: input is too long'


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_unfinished', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


M = load()


def lines(*events): return '\n'.join(json.dumps(e, ensure_ascii=False) for e in events)
def codex_says(text): return {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': text}}
def codex_runs(state): return {'type': 'item.' + state, 'item': {'id': 'c1', 'type': 'command_execution', 'command': 'python3 make.py'}}
CODEX_DONE = {'type': 'turn.completed', 'usage': {'input_tokens': 5, 'output_tokens': 5}}
GROK_END = {'type': 'end', 'stopReason': 'end_turn', 'usage': {'input_tokens': 5, 'output_tokens': 5}}
def grok_says(text): return {'type': 'text', 'data': text}
def grok_uses(tool): return {'type': 'tool_call', 'toolName': tool, 'rawInput': {}}


class ReadingTest(unittest.TestCase):
    """What Zook reads from a CLI's output."""
    def test_a_long_answer_before_the_last_action_is_kept(self):
        outputs = {
            'codex': lines(codex_says(LONG), codex_runs('completed'), codex_says('已存檔。'), CODEX_DONE),
            'grok': lines(grok_says(LONG), grok_uses('write'), grok_says('已存檔。'), GROK_END),
            'claude': lines({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': LONG}, {'type': 'tool_use', 'id': 't', 'name': 'Write', 'input': {}}]}},
                            {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '已存檔。'}]}}, {'type': 'result', 'result': '已存檔。', 'is_error': False}),
            'cursor': lines({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': LONG}]}}, {'type': 'tool_call', 'subtype': 'started', 'call_id': 'c', 'tool_call': {'writeToolCall': {'args': {}}}},
                            {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': '已存檔。'}]}}, {'type': 'result', 'subtype': 'success', 'result': 'x'}),
            'antigravity': lines({'event': 'step_update', 'step_update': {'step_index': 1, 'step_type': 'agent_response', 'text_delta': LONG[:50]}},
                                 {'event': 'step_update', 'step_update': {'step_index': 1, 'step_type': 'agent_response', 'text_delta': LONG[50:]}},
                                 {'event': 'step_update', 'step_update': {'step_index': 2, 'step_type': 'tool', 'state': 'DONE', 'tool_name': 'write_to_file'}},
                                 {'event': 'result', 'result': {'status': 'SUCCESS', 'response': '已存檔。'}}),
        }
        for kind, text in outputs.items():
            with self.subTest(kind): self.assertEqual(M.whole_reply(M.parse_cli_output(kind, text)), (LONG + '\n\n已存檔。', False))

    def test_words_on_the_way_are_still_left_out(self):
        parsed = M.parse_cli_output('grok', lines(grok_says('我先看看檔案。'), grok_uses('read_file'), grok_says('答案是 42。'), GROK_END))
        self.assertEqual(M.whole_reply(parsed), ('答案是 42。', False))
        parsed = M.parse_cli_output('claude', lines({'type': 'assistant', 'parent_tool_use_id': 't', 'message': {'content': [{'type': 'text', 'text': LONG}, {'type': 'tool_use', 'id': 'x', 'name': 'Read', 'input': {}}]}},
                                                    {'type': 'result', 'result': '好了。', 'is_error': False}))
        self.assertEqual(M.whole_reply(parsed), ('好了。', False))  # what a helper it started said is not the reply

    def test_a_short_report_before_the_last_action_is_kept(self):
        def told(text, end='已記住。'):
            outputs = dict(
                codex=lines(codex_says(text), codex_runs('completed'), codex_says(end), CODEX_DONE), grok=lines(grok_says(text), grok_uses('write'), grok_says(end), GROK_END),
                claude=lines({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': text}, {'type': 'tool_use', 'id': 't', 'name': 'Write', 'input': {}}]}}, {'type': 'result', 'result': end, 'is_error': False}),
                cursor=lines({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': text}]}}, {'type': 'tool_call', 'subtype': 'started', 'call_id': 'c', 'tool_call': {'writeToolCall': {'args': {}}}},
                             {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': end}]}}, {'type': 'result', 'subtype': 'success', 'result': 'x'}),
                antigravity=lines({'event': 'step_update', 'step_update': {'step_index': 1, 'step_type': 'agent_response', 'text_delta': text}}, {'event': 'step_update', 'step_update': {'step_index': 2, 'step_type': 'tool', 'state': 'DONE', 'tool_name': 'write_to_file'}},
                                  {'event': 'result', 'result': {'status': 'SUCCESS', 'response': end}}))
            return {kind: M.whole_reply(M.parse_cli_output(kind, text)) for kind, text in outputs.items()}
        for text in (SHORT, SHORT + '我來幫你記住這份報告。', '先說結論：A 方案每月省 3,200 元，B 方案要多等兩週，建議選 A 方案並在月底前簽約。',
                     '立即停用舊版金鑰，馬上通知所有使用者改用新版，並請各部門回報完成狀況。', '再生能源占比持續提高，正在擴建的風場明年完工，供電會更穩定。', '檔案已經放在桌面。', '我來整理重點：營收成長，成本下降。', '我先說結論，建議選甲方案。',
                     '我會分兩步做。\n- 先備份\n- 再更新', 'Running costs fell in every region.', 'Revenue grew 12% in the first quarter, costs fell 4%, and stock runs out in May. Order two hundred units.'):
            for kind, said in told(text).items(): self.assertEqual(said, (text + '\n\n已記住。', False), (kind, text))
        for text in ('我來看一下專案的結構，然後我會讀設定檔，再確認測試有沒有通過。', '好的，讓我先查看資料夾裡的檔案，接著我會整理成表格給你。',
                     '沒問題，馬上幫你處理這份報告，處理完畢之後立刻回覆給你，請稍等一下。', 'Sure, I will check. Looking at the configuration files and the test output to see what fails.',
                     'Now checking the configuration files and the logs of the last three runs.', "I'll look at the files first, then check the configuration and run the tests.", 'Let me read the report. Now I will write the summary file.'):
            for kind, said in told(text).items(): self.assertEqual(said, ('已記住。', False), (kind, text))
        for said in told(SHORT, LONG).values(): self.assertEqual(said, (SHORT + '\n\n' + LONG, False))

    def test_the_error_at_the_end_of_plain_output_is_told_from_the_reply(self):
        for reply, error in ((SHORT, ''), (SHORT, 'Error: boom'), (SHORT + '\n\n第二段', 'Error: Not logged in\nRun mycli login to continue.'), ('', 'You have hit your usage limit.'),
                             (SHORT, 'Traceback (most recent call last):\n  File "x.py", line 1, in <module>\nValueError: boom'), ('', '{\n  "error": {\n    "message": "Rate limit reached"\n  }\n}'),
                             (SHORT + '\n條款寫著 usage limit 為每月 100 次，若顯示 not logged in 請重新整理', ''), (SHORT + '\nThe error was caused by a stale cache.', ''), ('Error handling was improved.\nErrors found: 3', ''),
                             (SHORT, 'Error: Not logged in\nOne.\nTwo.\nThree.\nFour.\nRun mycli login.'), (SHORT, 'Error: Not logged in\n請執行 mycli login'), (SHORT, '登入失敗：not logged in\n請重新登入'), (SHORT, 'Error: Not logged in\n' + 'Another line of help.\n' * 60 + 'Bye.'),
                             (SHORT, '2026-12-27T10:00:00.123Z ERROR could not reach the service'), (SHORT, '[10:00:00] [error] boom'), (SHORT, '[mycli] Error: boom'), (SHORT, 'npm ERR! boom'),
                             (SHORT, "/opt/app/main.js:12\n    throw new Error('boom');\n    ^\n\nError: boom\n    at run (/opt/app/main.js:12:9)\n\nNode.js v20.1.0"), (SHORT, 'mycli: error: connection refused')):
            said, failure = M.plain_parts((reply + '\n' + error).strip()); self.assertEqual((said, bool(failure)), (reply, bool(error)), (reply, error)); self.assertTrue(failure.endswith(error[-20:]))

    def test_every_reason_once_read_from_plain_output_still_is(self):
        said = [p for kind, phrases in M.ERROR_PHRASES for p in phrases]
        for phrase in said:
            for text in ('Error: %s', '%s', SHORT + '\nError: %s\nOne.\nTwo.\nThree.\nFour.\nFive.', 'Error: %s\n請執行 mycli login', '{"error": {"message": "%s"}}', '[x] 12:00:01 %s\n\n' + 'more\n' * 300, '發生錯誤，%s，請重新登入', 'long ' * 100 + '%s'):
                text = text.replace('%s', phrase)
                for code, stderr in ((1, ''), (1, 'warning: x'), (-9, 'warning: x')): self.assertEqual(M.plain_failure(text, code, stderr), text[-3000:], text[:200])

    def test_what_is_read_and_what_is_shown_are_decided_apart(self):
        about = '條款寫著 usage limit 為每月 100 次，若顯示 not logged in 請重新整理'
        for text, code, kind, shown in (  # (output, exit code, the reason, what stays on screen)
                ('服務回覆 429 too many requests', 1, 'rate', None), (SHORT + '\n請先 please log in', 1, 'auth', SHORT), (SHORT + '\n你 hit your limit 了', 1, 'quota', SHORT),
                (SHORT + '\nError: Not logged in\n請執行 mycli login', 1, 'auth', SHORT), (SHORT + '\nError: Not logged in\nA.\nB.\nC.\nD.', 1, 'auth', SHORT), (SHORT + '\nError: Not logged in', -9, 'auth', SHORT),
                (about, -11, 'unknown', about), (about, 139, 'unknown', about), (SHORT + '\nThe error was caused by a stale cache.', 1, 'unknown', None), (SHORT, 1, 'unknown', None)):
            why = M.plain_failure(text, code, ''); self.assertEqual((M.classify_error(why), M.plain_kept(text, why)), (kind, text if shown is None else shown), (text, code))

    def test_a_long_output_is_kept_from_its_end_and_quickly(self):
        line = '第一季成長，第二季持平。\n'; fake = 'FAKEfake1234567890'
        kept = M.plain_kept(line * 40000 + '結尾', ''); self.assertTrue(kept.startswith('（前面的內容太長，已省略）') and kept.endswith('結尾')); self.assertLess(len(kept), 20100)
        for pad in range(0, 60, 7): self.assertNotIn('FAKE', M.plain_kept('x' * 50 + ' api_key: ' + fake + ' ' + '字' * (21960 + pad), ''))  # a key where the kept part begins
        for word in ('token_', 'mysql ', 'mysql', 'key_', '?key_', 'eyJ-', 'a', '-', ' ', '=', 'token=', 'cookie: ', 'user: ', '--token', '-u ', '我', '[a] ', '"', "token='", '\\', '\n', 'bearer ', '://a:', 'sshpass -p '):
            took = []
            for size in (50000, 100000, 200000, 400000):
                text = (word * size)[:size]; began = time.time(); M.plain_kept(text, M.plain_failure(text, 1, '')); took.append(time.time() - began)
            self.assertLess(max(took), 1, (word, took))
            began = time.time(); M.hide_command_secrets((word * 100000)[:100000]); self.assertLess(time.time() - began, 2, word)  # the masking by itself

    def test_keys_and_the_home_folder_are_not_kept(self):
        fake = 'FAKEfake1234567890'; home = os.path.expanduser('~')
        text = '結果在 %s/報告.md\nkey=%s\napi_key: %s\nAuthorization: Bearer %s\nhttps://x.test/a?key=%s' % (home, fake, fake, fake, fake)
        job = dict(id='keys', chatId='c', messageId='m'); self.addCleanup(M.PARTIALS.pop, 'keys', None)
        M.keep_words(job, dict(M.parse_cli_output('plain', text), content=M.plain_kept(text, ''))); kept = M.PARTIALS['keys']['text']
        self.assertNotIn(fake, kept); self.assertNotIn(home, kept); self.assertIn('結果在 ~/報告.md', kept)

    def test_an_ending_without_words_uses_what_came_before(self):
        parsed = M.parse_cli_output('grok', lines(grok_says('答案是 42。'), grok_uses('write'), GROK_END))
        self.assertEqual(M.whole_reply(parsed), ('答案是 42。', True))
        parsed = M.parse_cli_output('grok', lines(grok_says(LONG), grok_uses('write'), GROK_END))
        self.assertEqual(M.whole_reply(parsed), (LONG, True))

    def test_every_long_part_is_kept_in_order(self):
        first, second, end = ('%s：' % name + name * 300 for name in '甲乙丙')
        parsed = M.parse_cli_output('grok', lines(grok_says(first), grok_uses('write'), grok_says('再看一下。'), grok_uses('write'), grok_says(second), grok_uses('write'), grok_says(first), grok_uses('write'), grok_says(end * 2), GROK_END))
        self.assertEqual(M.whole_reply(parsed), ('\n\n'.join((first, second, end * 2)), False))

    def test_output_that_stops_midway_is_not_a_whole_reply(self):
        parsed = M.parse_cli_output('grok', lines(grok_says('報告前半段，'), grok_says('後面還有')))
        self.assertTrue(parsed['isError']); self.assertEqual(parsed['content'], '報告前半段，後面還有')
        parsed = M.parse_cli_output('grok', lines({'type': 'status', 'phase': 'x'}))
        self.assertTrue(parsed['unparsable']); self.assertEqual(parsed['content'], '')
        self.assertEqual(M.parse_cli_output('grok', '純文字的回覆')['content'], '純文字的回覆')
        self.assertFalse(M.parse_cli_output('grok', json.dumps({'text': '舊格式', 'usage': {}}))['isError'])

    def test_a_reply_cut_short_is_marked(self):
        for reason in ('cancelled', 'max_tokens'):
            self.assertTrue(M.parse_cli_output('grok', lines(grok_says('一半'), dict(GROK_END, stopReason=reason)))['open'], reason)
        self.assertFalse(M.parse_cli_output('grok', lines(grok_says('全部'), GROK_END))['open'])
        self.assertTrue(M.parse_cli_output('codex', lines({'type': 'turn.started'}, codex_says('一半')))['open'])
        self.assertFalse(M.parse_cli_output('codex', lines({'type': 'turn.started'}, codex_says('全部'), CODEX_DONE))['open'])

    def test_unusual_line_separators_inside_the_words(self):
        for mark in ('\u2028', '\u2029', '\x85'):
            text = '第一段' + mark + '第二段'
            out = lines({'type': 'result', 'result': text, 'is_error': False, 'session_id': 'sess-1'})
            self.assertEqual(M.parse_cli_output('claude', out)['content'], text); self.assertEqual(M.cli_session('claude', out), 'sess-1')
            self.assertTrue(M.cli_used_tools('grok', lines(dict(grok_uses('write'), note=text))))

    def test_only_tools_known_to_look_do_not_count(self):
        cursor = lambda name: {'type': 'tool_call', 'subtype': 'started', 'tool_call': {name: {}}}
        agy = lambda name: {'event': 'step_update', 'step_update': {'step_type': 'tool', 'tool_name': name}}
        for kind, looks, acts in (('grok', grok_uses('read_file'), grok_uses('write')), ('cursor', cursor('readToolCall'), cursor('shellToolCall')), ('antigravity', agy('view_file'), agy('run_command')),
                                  ('codex', {'type': 'item.started', 'item': {'type': 'web_search'}}, codex_runs('started')), ('grok', grok_uses('list_dir'), grok_uses('something_new'))):
            self.assertFalse(M.native_acted(kind, lines(looks)), (kind, looks)); self.assertTrue(M.native_acted(kind, lines(looks, acts)), (kind, acts))
        self.assertFalse(M.native_acted('codex', lines({'type': 'item.started', 'item': {'type': 'mcp_tool_call', 'server': 'zook'}})))


class AgainTest(unittest.TestCase):
    """Answering again."""
    def test_everything_added_meanwhile_goes_with_it(self):
        added = [dict(id='a%d' % i, role='user', interjected=True, content='補充 %d' % i) for i in range(12)]
        store = type('S', (), {'save': lambda self: None})(); job, messages = {}, [dict(id='u', role='user', content='寫'), dict(id='r', role='assistant', content='')]
        M.redo_added(store, job, messages, [dict(id='u0', role='user', content='寫')] + added)
        self.assertEqual(job['addedText'], ['補充 %d' % i for i in range(12)]); self.assertEqual(len(messages), 14)
        self.assertNotIn('added', job)  # nothing was sent to a CLI at work, so nothing can have gone unread

    def test_the_window_is_told_when_to_ask_first(self):
        base = dict(id='j', status='failed', toolCalls=[], toolWatch=True, toolsOn=True)
        for more, ask in (({}, False), (dict(usedTools=True), True), (dict(mayHaveActed=True), True), (dict(toolWatch=False), True), (dict(toolWatch=False, toolsOn=False), False), (dict(status='cancelled', toolWatch=False), True),
                          (dict(status='completed', usedTools=True), False), (dict(status='running', usedTools=True), False), (dict(toolCalls=[dict(name='x', category='external_write', status='running')]), True)):
            self.assertEqual(bool(M.job_view(dict(base, **more)).get('mayRepeat')), ask, more)


class ContextTest(unittest.TestCase):
    """The saved conversation as a CLI that starts fresh is given it."""
    def test_long_messages_are_given_whole(self):
        said = [dict(id='1', role='user', content='寫報告'), dict(id='2', role='assistant', status='completed', content='長' * 9000 + '結尾記號')]
        cut = []; text = M.conversation_context(said, cut=cut)
        self.assertIn('結尾記號', text); self.assertEqual((text.count('長'), cut), (9000, []))

    def test_what_does_not_fit_keeps_its_ends_and_says_so(self):
        said = [dict(id='0', role='user', content='最早的要求'), dict(id='1', role='assistant', status='completed', content='開頭記號' + '長' * 90000 + '結尾記號'), dict(id='2', role='user', content='中' * 29990), dict(id='3', role='user', content='最新的話')]
        cut = []; text = M.conversation_context(said, cut=cut)
        for word in ('最新的話', '開頭記號', '結尾記號', '中間省略', '更早的對話太長'): self.assertIn(word, text)
        self.assertNotIn('最早的要求', text); self.assertLessEqual(len(text), M.MAX_CONTEXT + 100); self.assertTrue(cut)

    def test_a_reply_that_did_not_finish_says_what_may_be_done(self):
        for status, word in (('cancelled', '被使用者停止'), ('failed', '沒有成功完成')):
            said = [dict(id='u', role='user', content='改檔案'), dict(id='r', role='assistant', status=status, content='')]
            job = dict(id='j', messageId='r', toolWatch=True, usedTools=True, toolCalls=[dict(name='native_write', category='internal', status='completed', arguments={'path': '/x/報告.docx'})])
            text = M.conversation_context(said, [job])
            self.assertIn(word, text); self.assertIn('不要重複已經完成的動作', text); self.assertIn('報告.docx', text)
        clean = M.conversation_context(said, [dict(id='j', messageId='r', toolWatch=True, toolCalls=[])])
        self.assertIn('沒有成功完成', clean); self.assertNotIn('不要重複', clean)  # known to have done nothing

    def test_instructions_and_memories_are_given_whole(self):
        bot = dict(id='b', name='B', instructions='指' * 6000 + '指示結尾')
        self.assertIn('指示結尾', M.identity_block(bot))
        store = type('S', (), {})(); store.data = dict(memories=[dict(id='m%02d' % i, content='記' * 1500 + '記憶結尾%02d' % i) for i in range(20)])
        text = M.memory_block(store, bot)
        for i in range(20): self.assertIn('記憶結尾%02d' % i, text)  # what does not fit keeps its end too
        self.assertIn('中間省略', text); self.assertEqual(text.count('- [m'), 20); self.assertLess(len(text), 21000)

    def test_a_prompt_on_the_command_line_has_no_null_character(self):
        args, _ = M.P.command_args(M.P.spec({}, 'gemini'), '/x/p.txt', '前\x00後', '', binary='/x/gemini')
        self.assertIn('前後', args)


class ReplyTest(unittest.TestCase):
    """Whole replies through a running Zook."""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        for name in ('codex', 'claude', 'grok'):
            cli = self.root / 'bin' / name; cli.write_text(FAKE); cli.chmod(0o755)
            self.plan(name, dict(out=[{'type': 'result', 'result': 'claude 回答', 'is_error': False}] if name == 'claude' else [codex_says('codex 回答'), CODEX_DONE] if name == 'codex' else [grok_says('grok 回答'), GROK_END]))
        env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_CLI_DIRS=str(self.root / 'bin'), ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0')
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']
        self.req('PATCH', '/api/settings', {'keepCli': False, 'permissionMode': 'auto', 'fallbacks': ['claude']})

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(timeout=10); self.proc.stdout.close(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); data = resp.read(); conn.close()
        return resp.status, json.loads(data)

    def plan(self, name, *calls):
        for n, call in enumerate(calls): (self.root / 'bin' / ('%s.%d.json' % (name, len(self.prompts(name)) + n + 1))).write_text(json.dumps(call, ensure_ascii=False))

    def prompts(self, name):
        path = self.root / 'bin' / (name + '.log')
        return path.read_text().split('\n=====\n')[:-1] if path.exists() else []

    def bot(self, provider): return self.req('POST', '/api/bots', {'name': 'B-' + provider, 'provider': provider})[1]

    def send(self, bot, text): status, out = self.req('POST', '/api/chat', {'botId': bot['id'], 'content': text}); self.assertEqual(status, 202, out); return out['jobId']

    def done(self, job_id):
        end = time.time() + 30
        while time.time() < end:
            job = self.req('GET', '/api/jobs/' + job_id)[1]
            if job['status'] != 'running' and not job.get('stopping'):
                time.sleep(0.3); return self.req('GET', '/api/jobs/' + job_id)[1]
            time.sleep(0.1)
        self.fail('no reply')

    def ask(self, bot, text): job = self.done(self.send(bot, text)); return self.last(bot), job
    def messages(self, bot): return next(b for b in self.req('GET', '/api/state')[1]['bots'] if b['id'] == bot['id'])['messages']
    def last(self, bot): return self.messages(bot)[-1]

    def waiting(self):
        end = time.time() + 20
        while time.time() < end and not (self.root / 'bin/waiting').exists(): time.sleep(0.05)
        self.assertTrue((self.root / 'bin/waiting').exists()); (self.root / 'bin/waiting').unlink()

    def test_a_command_that_only_started_is_not_run_again_by_the_backup(self):
        bot = self.bot('codex'); self.plan('codex', dict(out=[codex_runs('started')], err=QUOTA, code=1))
        message, job = self.ask(bot, '改檔案')
        self.assertEqual((message['status'], self.prompts('claude')), ('failed', [])); self.assertIn('額度', job['error']); self.assertIn('沒有換備用模型', job['error'])
        self.assertEqual(job['failure']['kind'], 'quota')  # the added words do not change what kind of failure it is

    def test_a_command_that_only_started_is_not_run_again_when_the_conversation_is_gone(self):
        bot = self.bot('codex'); begun = {'type': 'thread.started', 'thread_id': 'th-1'}
        self.plan('codex', dict(out=[begun, codex_says('好'), CODEX_DONE]), dict(out=[codex_runs('started')], err='no rollout found for thread id th-1', code=1), dict(out=[codex_says('又做一次'), CODEX_DONE]))
        self.ask(bot, '你好'); message, job = self.ask(bot, '改檔案')
        self.assertTrue(job.get('resumeGone')); self.assertEqual((message['status'], len(self.prompts('codex')), self.prompts('claude')), ('failed', 2, []))
        state = next(j for j in self.req('GET', '/api/state')[1]['jobs'] if j['id'] == job['id']); self.assertTrue(state['mayRepeat'] and job['mayRepeat'])

    def test_after_only_looking_the_backup_answers(self):
        bot = self.bot('grok'); self.plan('grok', dict(out=[grok_uses('read_file')], err=QUOTA, code=1))
        message, job = self.ask(bot, '看檔案'); self.assertEqual((message['status'], message['content']), ('completed', 'claude 回答'))

    def test_a_conversation_too_long_after_acting_is_not_done_again(self):
        bot = self.bot('grok')
        for i in range(3): self.ask(bot, '第 %d 句' % i)
        before = len(self.prompts('grok')); self.plan('grok', dict(out=[grok_uses('write')], err=TOO_LONG, code=1))
        message, job = self.ask(bot, '改檔案')
        self.assertEqual((message['status'], len(self.prompts('grok')) - before, self.prompts('claude')), ('failed', 1, []))

    def test_the_next_message_is_told_about_a_stopped_reply(self):
        bot = self.bot('codex'); self.plan('codex', dict(out=[codex_runs('started'), codex_runs('completed')], wait=True), dict(out=[codex_says('好'), CODEX_DONE]))
        job_id = self.send(bot, '改檔案'); self.waiting(); self.req('POST', '/api/jobs/%s/cancel' % job_id, {}); self.done(job_id)
        self.ask(bot, '繼續')
        self.assertIn('被使用者停止', self.prompts('codex')[-1]); self.assertIn('不要重複已經完成的動作', self.prompts('codex')[-1])

    def test_answering_again_after_a_failure_is_told_too(self):
        bot = self.bot('codex'); self.plan('codex', dict(out=[codex_runs('completed')], err='boom', code=1), dict(out=[codex_says('好'), CODEX_DONE]))
        self.ask(bot, '改檔案'); self.done(self.req('POST', '/api/chat/redo', {'botId': bot['id'], 'mode': 'again'})[1]['jobId'])
        self.assertIn('這個要求上一次的回覆沒有成功完成', self.prompts('codex')[-1])

    def test_words_written_before_a_failure_stay(self):
        self.req('PATCH', '/api/settings', {'fallbacks': []})
        for stream in (True, False):
            self.req('PATCH', '/api/settings', {'streamReplies': stream}); bot = self.bot('codex')
            self.plan('codex', dict(out=[codex_says(LONG)], err='boom', code=1))
            message, job = self.ask(bot, '寫報告'); self.assertEqual((message['status'], message['content'], message['note']), ('failed', LONG, '這則回覆可能沒有完成'), stream); self.assertTrue(job['failure'])

    def test_the_reply_says_what_was_left_out_or_cut_short(self):
        bot = self.bot('grok'); self.plan('grok', dict(out=[grok_says('長' * 70000), GROK_END]), dict(out=[grok_says('一半'), dict(GROK_END, stopReason='max_tokens')]))
        first = self.ask(bot, '寫很長')[0]; self.assertNotIn('note', first)
        note = self.ask(bot, '繼續')[0]['note']; self.assertIn('較早的對話太長', note); self.assertIn('可能沒有完成', note)

    def test_an_edited_question_that_fails_is_given_back(self):
        self.req('PATCH', '/api/settings', {'fallbacks': []})
        bot = self.bot('codex'); self.ask(bot, '原本的問題'); self.plan('codex', dict(out=[], err='boom', code=1))
        job = self.done(self.req('POST', '/api/chat/redo', {'botId': bot['id'], 'mode': 'edit', 'content': '改寫的問題'})[1]['jobId'])
        self.assertEqual((job['status'], job.get('redoText')), ('failed', '改寫的問題')); self.assertEqual([m['content'] for m in self.messages(bot)], ['原本的問題', 'codex 回答'])
        job = self.done(self.req('POST', '/api/chat/redo', {'botId': bot['id'], 'mode': 'again'})[1]['jobId']); self.assertNotIn('redoText', job)

    def test_stopping_while_the_summary_is_made_frees_the_bot(self):
        bot = self.bot('codex')
        for i in range(3): self.ask(bot, '第 %d 句' % i)
        self.plan('codex', dict(out=[], err=TOO_LONG, code=1), dict(out=[], wait=True), dict(out=[codex_says('接著回答'), CODEX_DONE]))
        job_id = self.send(bot, '再問一句'); self.waiting()
        self.assertEqual(self.req('POST', '/api/jobs/%s/cancel' % job_id, {})[0], 200)
        self.assertEqual(self.ask(bot, '下一句')[0]['content'], '接著回答')


if __name__ == '__main__': unittest.main()
