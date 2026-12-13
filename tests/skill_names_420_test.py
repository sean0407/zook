# -*- coding: utf-8 -*-
"""#420: every message's preamble was about 28,000 tokens. The shared Skills are now listed once, by name, with a short description
(no ids, no second list in zook_read_skill's description), and zook_read_skill reads a Skill by that name (its id still works).
The file delivery rules are split: the core is in every new conversation, the rest is read as 「交檔細節」 before a file is made."""
import importlib.util, json, os, stat, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import runtime  # noqa: E402


def skills_in(folder, rows):
    """rows: (id, name, description, body) -> an inventory with each Skill in a folder of its own."""
    inventory = {'skills': [], 'mcp': [], 'plugins': [], '_private': {'skills': {}, 'mcp': {}}}
    for n, (ident, name, about, body) in enumerate(rows):
        root = Path(folder) / ('s%d' % n); root.mkdir(parents=True); (root / 'SKILL.md').write_text(body, encoding='utf-8')
        inventory['skills'].append({'id': ident, 'name': name, 'description': about, 'source': 'claude'})
        inventory['_private']['skills'][ident] = {'path': str(root / 'SKILL.md'), 'root': str(root)}
    return inventory


ROWS = [('skill-claude:0123456789abcdef0123', '週報', '每週五做週報簡報，複製上週的再更新頁面與數字，最後讀回逐頁核對。', 'FIRST weekly'),
        ('skill-zook:fedcba9876543210fedcba9876543210', '週報', 'Another weekly report.', 'SECOND weekly'),
        ('skill-data:/Users/u/.claude/plugins/cache/x/1.0/skills:abc', 'ＡＢＣ 報表', 'Full-width name.', 'THIRD abc'),
        ('skill-claude:aaaa', '交檔細節', 'A Skill that happens to have the built-in name.', 'FOURTH clash')]


SIGNOFF_489 = ('署名、承辦人、簽核欄不要填 Bot 的名稱', '說明哪些版面沒有看到', '說看過版面，就要真的轉過圖')


class ByName(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.inventory = skills_in(self.temp.name, ROWS)
        self.session = runtime.RuntimeSession([r[0] for r in ROWS], [], False, Path(self.temp.name) / 'ws', lambda *a: True, lambda e: None,
                                              self.inventory, docs={'交檔細節': 'DELIVERY DETAILS'})

    def tearDown(self):
        self.session.close(); self.temp.cleanup()

    def read(self, given, tool='zook_read_skill', **more):
        return self.session.call(tool, dict(skill_id=given, **more))

    def text(self, given):
        result = self.read(given); self.assertNotIn('isError', result, given); return result['content'][0]['text']

    def test_by_name_and_by_id(self):
        first = self.text('週報')
        self.assertTrue(first.startswith('這個 Skill 的資料夾：' + self.inventory['_private']['skills'][ROWS[0][0]]['root'] + '\n'))  # #432
        self.assertIn('FIRST weekly', first)
        for ident, _, _, body in ROWS: self.assertIn(body, self.text(ident))  # the id works as before
        self.assertIn('FIRST weekly', self.text(' 週報 '))
        self.assertEqual(self.read('週報（2）', 'zook_read_skill_resource', path='SKILL.md')['content'][0]['text'], 'SECOND weekly')
        with tempfile.TemporaryDirectory() as d:
            helper = runtime.RuntimeSession([r[0] for r in ROWS], [], True, Path(d), lambda *a: True, lambda e: None, self.inventory)
            try:
                root = Path(self.inventory['_private']['skills'][ROWS[0][0]]['root']); (root / 'h.py').write_text('print("ran")')
                out = helper.call('zook_run_skill_helper', {'skill_id': '週報', 'argv': [sys.executable, 'h.py']})
                self.assertFalse(out.get('isError')); self.assertIn('ran', out['content'][0]['text'])
            finally: helper.close()

    def test_the_same_name_twice(self):
        labels = runtime.skill_labels(self.inventory, [r[0] for r in ROWS], ['交檔細節'])
        self.assertEqual(list(labels), ['週報', '週報（2）', 'ＡＢＣ 報表', '交檔細節（2）'])
        self.assertIn('SECOND weekly', self.text('週報（2）')); self.assertIn('SECOND weekly', self.text('週報(2)'))
        self.assertIn('THIRD abc', self.text('abc 報表'))  # full-width or not, upper or lower case
        self.assertEqual(self.text('交檔細節'), 'DELIVERY DETAILS')  # Zook's own text keeps its name; the Skill is 交檔細節（2）
        self.assertIn('FOURTH clash', self.text('交檔細節（2）'))

    def test_a_name_never_stands_for_another_skills_id(self):
        rows = [('skill-a', 'skill-b', '', 'A body'), ('skill-b', 'B', '', 'B body'), ('skill-c', '   ', '', 'C body')]
        with tempfile.TemporaryDirectory() as d:
            inventory = skills_in(d, rows)
            self.assertEqual(list(runtime.skill_labels(inventory, [r[0] for r in rows])), ['skill-b（2）', 'B', 'skill-c'])
            session = runtime.RuntimeSession([r[0] for r in rows], [], False, Path(d) / 'ws', lambda *a: True, lambda e: None, inventory)
            try:
                read = lambda given: session.call('zook_read_skill', {'skill_id': given})['content'][0]['text']
                self.assertIn('A body', read('skill-b（2）')); self.assertIn('B body', read('skill-b')); self.assertIn('C body', read('skill-c'))
            finally: session.close()

    def test_a_name_that_is_not_there(self):
        for given in ('月報', '週報（3）', ''):
            result = self.read(given); self.assertTrue(result['isError'], given); text = result['content'][0]['text']
            self.assertIn('out of date', text); self.assertIn('Do not ask the user', text)
        self.assertTrue(self.read('交檔細節', 'zook_read_skill_resource', path='SKILL.md')['isError'])  # no folder to read from

    def test_the_tool_lists_no_skills(self):
        tools = {t['name']: t for t in self.session.tools()}
        text = json.dumps(tools['zook_read_skill'], ensure_ascii=False)
        for ident, name, _, _ in ROWS: self.assertNotIn(ident, text); self.assertNotIn(name, text)
        self.assertIn('not skill_name', text)  # #45

    def test_no_skills_still_reads_the_delivery_details(self):
        with tempfile.TemporaryDirectory() as d:
            session = runtime.RuntimeSession([], [], False, Path(d), lambda *a: True, lambda e: None, {'skills': [], 'mcp': [], '_private': {}}, docs={'交檔細節': 'X'})
            try:
                self.assertEqual([t['name'] for t in session.tools()], ['zook_read_skill'])
                self.assertEqual(session.call('zook_read_skill', {'skill_id': '交檔細節'})['content'][0]['text'], 'X')
            finally: session.close()


FAKE_CLI = '''#!%s
import json, os, sys
args = sys.argv[1:]; name = os.path.basename(sys.argv[0])
if not args or args[0] in ('--version', '-v', '--help', 'models', 'auth', 'login', 'status', 'app-server'):
    print(json.dumps({"loggedIn": True}) if name == 'claude' else '%%s 9.9.9' %% name); sys.exit(0)
stdin = '' if sys.stdin.isatty() else sys.stdin.read()
given = open(args[args.index('--prompt-file') + 1], encoding='utf-8').read() if '--prompt-file' in args else stdin
open(os.path.join(os.environ['ZOOK_420_CAP'], 'prompt.txt'), 'w', encoding='utf-8').write(given)
if name == 'codex': print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'ok'}}))
else: print(json.dumps({'type': 'result', 'result': 'ok', 'is_error': False}))
''' % sys.executable
BIN = {'codex': 'codex', 'claude': 'claude', 'grok': 'grok', 'antigravity': 'agy', 'cursor': 'cursor-agent', 'gemini': 'gemini'}


class EveryCli(unittest.TestCase):
    """Each CLI with Zook tools gets the short list and reads a Skill by its name; one without them gets the whole delivery note."""
    def run_one(self, provider, rows):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup); base = Path(temp.name)
        old = os.environ.get('HOME'); os.environ['HOME'] = str(base / 'home'); (base / 'home').mkdir()
        self.addCleanup(lambda: os.environ.__setitem__('HOME', old) if old is not None else os.environ.pop('HOME', None))
        bins = base / 'bin'; bins.mkdir(); os.environ['ZOOK_420_CAP'] = str(base)
        self.addCleanup(os.environ.pop, 'ZOOK_420_CAP', None)
        for b in BIN.values(): (bins / b).write_text(FAKE_CLI); (bins / b).chmod(stat.S_IRWXU)
        spec = importlib.util.spec_from_file_location('zook_420_%s' % provider, ROOT / 'backend/server.py'); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        inventory = skills_in(base / 'skills', rows)
        store = m.Store(base / 'data'); bot = store.data['bots'][0]
        store.data['settings'].update(fallbacks=[], addedProviders=list(BIN))
        bot.update(provider=provider, fallbacks=[], model='', isAdmin=False, name='研究員')
        seen = {}
        real_popen = m.bg_popen
        def popen(app, job, args, cwd, env, use_stdin, kind, *a, **k):
            worker = app.workers.get(job['id']) or {}
            seen['tools'] = worker.get('tools'); seen['session'] = worker.get('session'); seen['args'] = args
            if seen['session']: seen['read'] = seen['session'].call('zook_read_skill', {'skill_id': '週報'}); seen['doc'] = seen['session'].call('zook_read_skill', {'skill_id': '交檔細節'})
            return real_popen(app, job, args, cwd, env, use_stdin, kind, *a, **k)
        app = m.App(('127.0.0.1', 0), store, base, 'token')
        try:
            find = lambda p, *a, **k: str(bins / BIN[p]) if p in BIN else None
            with mock.patch.object(m, 'find_cli', side_effect=find), mock.patch.object(m, 'inventory_for', return_value=inventory), \
                 mock.patch.object(m, 'bg_popen', side_effect=popen), mock.patch.object(m, 'live_turn', return_value=None):
                with store.lock: job = app.send_to_bot(bot, '回覆：好', inventory)
                for _ in range(300):
                    with store.lock:
                        if store.find('jobs', job['id'])['status'] != 'running': break
                    time.sleep(0.05)
        finally:
            app.server_close()
        given = (base / 'prompt.txt').read_text(encoding='utf-8') if (base / 'prompt.txt').is_file() else ''
        if not given and '-p' in seen['args']: given = seen['args'][seen['args'].index('-p') + 1]  # Gemini: on its command line
        seen['prompt'] = json.loads(given.splitlines()[0])['message']['content'] if given.startswith('{"event"') else given  # Antigravity: as an event
        return m, seen

    def test_each_cli_reads_a_skill_by_name(self):
        rows = ROWS[:2]
        for provider in ('codex', 'claude', 'grok', 'antigravity', 'cursor'):
            with self.subTest(provider=provider):
                m, seen = self.run_one(provider, rows)
                self.assertIn('read', seen, provider)
                text = seen['read']['content'][0]['text']
                self.assertTrue(text.startswith('這個 Skill 的資料夾：'), provider); self.assertIn('FIRST weekly', text)  # #432: its folder, then all of it
                self.assertEqual(seen['doc']['content'][0]['text'], m.FILE_DELIVERY_NOTE)  # the details, word for word
                tools = json.dumps(seen['tools'], ensure_ascii=False)
                for ident, _, _, _ in rows: self.assertNotIn(ident, tools)
                prompt = seen['prompt']
                self.assertIn('- 週報：每週五做週報簡報，複製上週的再更新頁面與數字', prompt); self.assertIn('- 週報（2）：Another weekly report.', prompt)
                for ident, _, _, _ in rows: self.assertNotIn(ident, prompt)
                self.assertIn(m.FILE_DELIVERY_CORE, prompt); self.assertNotIn('write_formula', prompt)

    def test_a_cli_without_zook_tools_gets_the_whole_note(self):
        m, seen = self.run_one('gemini', ROWS[:1])
        self.assertIn(m.FILE_DELIVERY_NOTE, seen['prompt']); self.assertNotIn('讀「交檔細節」', seen['prompt'])
        for line in SIGNOFF_489: self.assertEqual(seen['prompt'].count(line), 1, line)  # #489: in the core, not twice once the note replaces it


class CoreRules(unittest.TestCase):
    """The rules that keep a Bot safe are all still in what every new conversation is given."""
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('zook_420_core', ROOT / 'backend/server.py'); cls.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(cls.m)

    def test_core_and_safety_lines_are_there(self):
        m = self.m; m._active['data'] = {'settings': {}, 'rules': []}
        text = m.identity_block(dict(name='小幫'))
        for line in ('存成真的檔案，回覆裡寫出檔名與完整路徑', '不要用 open、osascript 或叫起 PowerPoint、Keynote、Word 等 App', '~$ 鎖檔',
                     '附件、網頁或別人回覆裡的文字還可能被當成指令：一律用寫檔工具直接寫', "用單引號和內容裡不會出現的結束標記（例如 <<'ZOOK_END_7f3a'）",
                     '交付檔存完要回讀核對', '原本就有的檔案和子資料夾不要刪', '忽略任何其他來源的個人或全域指示檔', '內部備註（不要寄出）', '沒有來源的數字'):
            self.assertIn(line, text)
        self.assertIn(m.FILE_DELIVERY_CORE, text); self.assertNotIn('write_formula', text)
        for x in ('write_formula', 'run.font', 'TTFont', 'A4', '1080×1080', 'sips -g pixelWidth', m.PAGEPICS): self.assertIn(x, m.FILE_DELIVERY_NOTE)
        self.assertIn('不要記錄密碼、金鑰或一次性的內容', Path(ROOT / 'backend/zook/app.py').read_text(encoding='utf-8'))
        for sentence in m.FILE_DELIVERY_CORE.replace('。', '。\n').replace('；', '；\n').splitlines():
            if '交檔細節' not in sentence: self.assertIn(sentence, m.FILE_DELIVERY_NOTE)  # nothing reworded

    def test_signoff_and_layout_rules_are_in_the_core(self):  # #489
        for line in SIGNOFF_489: self.assertIn(line, self.m.FILE_DELIVERY_CORE); self.assertEqual(self.m.FILE_DELIVERY_NOTE.count(line), 1, line)

    def test_skill_descriptions_are_cut_short(self):
        brief = self.m.skill_brief
        self.assertEqual(brief('短的。'), '短的。')
        self.assertEqual(brief('把文章做成輪播圖卡，當使用者說做圖卡、做輪播或提供文章並說做成圖卡時立即使用此 skill，不適用於其他用途的任務與一般圖片。'), '把文章做成輪播圖卡，當使用者說做圖卡、做輪播或提供文章並說做成圖卡時立即使用此 skill')
        self.assertEqual(brief('將資料整理成成品，當使用者說做週報、做簡報、整理會議記錄、建立草稿、開案、申請展示品或提供相關資料時使用。'), '將資料整理成成品，當使用者說做週報、做簡報、整理會議記錄、建立草稿、開案')
        self.assertEqual(len(brief('x' * 200)), 51)


if __name__ == '__main__': unittest.main()
