# -*- coding: utf-8 -*-
"""#103: no dropdown lists the same choice twice (「標準（預設）」 and 「標準」), and 思考強度 has 中."""
import importlib.util, json, re, shutil, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
spec = importlib.util.spec_from_file_location('zook_dropdowns', SERVER); server = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(server)
JS = {p.name: p.read_text(encoding='utf-8') for p in (ROOT / 'frontend/js').glob('*.js')}


def snippet(name, pattern):
    found = re.search(pattern, JS[name], re.S)
    if not found: raise AssertionError('not found in %s: %s' % (name, pattern))
    return found.group(0)


def run_js(code):
    out = subprocess.run(['node', '-e', code], capture_output=True, text=True, timeout=30)
    if out.returncode: raise AssertionError(out.stderr)
    return json.loads(out.stdout)


class Medium(unittest.TestCase):
    def test_medium_reaches_every_cli_that_takes_a_level(self):
        self.assertIn('medium', server.EFFORTS)
        self.assertEqual(server.effort_args('codex', 'medium'), ['-c', 'model_reasoning_effort="medium"'])
        self.assertEqual(server.effort_args('claude', 'medium'), ['--effort', 'medium'])
        self.assertEqual(server.effort_args('grok', 'medium'), ['--reasoning-effort', 'medium'])
        self.assertEqual(server.effort_args('antigravity', 'medium'), ['--effort', 'medium'])
        self.assertEqual(server.effort_args('codex', 'standard'), [])  # 標準 still leaves the CLI's own default
        self.assertEqual(server.pick_effort('medium'), 'medium')
        self.assertEqual(server.TOOL_EFFORTS['中'], 'medium')
        self.assertEqual(server.TOOL_EFFORTS['medium'], 'medium')

    def test_form_lists_medium(self):
        self.assertIn(('medium', '中', '比快速仔細，用量比深入少'), server.EFFORT_CHOICES)  # #246: the words come from the CLI table (clitable.py)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class NoDuplicates(unittest.TestCase):
    def with_default(self, options, current, own, label=None, keep=False):
        fn = snippet('20-models.js', r'const withDefault = .*?\n')
        return run_js(fn + 'console.log(JSON.stringify(withDefault(%s, %s, %s, %s, %s)))' % (json.dumps(options), json.dumps(current), json.dumps(own), json.dumps(label), json.dumps(keep)))

    def names(self, items): return [x['name'] for x in items]

    def test_effort_default_is_one_line(self):
        efforts = [{'id': 'standard', 'name': '標準'}, {'id': 'fast', 'name': '快速'}, {'id': 'medium', 'name': '中'}, {'id': 'deep', 'name': '深入'}]
        got = self.with_default(efforts, 'standard', '')
        self.assertEqual(got[0]['id'], '')  # following the default still saves as ''
        self.assertEqual(self.names(got), ['預設（目前是 標準）', '快速', '中', '深入'])
        kept = self.with_default(efforts, 'standard', 'standard')  # a Bot that set 標準 itself keeps it, said differently
        self.assertEqual([x['id'] for x in kept], ['', 'standard', 'fast', 'medium', 'deep'])
        self.assertEqual(len(set(self.names(kept))), 5)
        self.assertNotIn('標準', self.names(kept))

    def test_access_and_switches(self):
        access = [{'id': 'full', 'name': '整台 Mac'}, {'id': 'folder', 'name': '指定資料夾'}]
        self.assertEqual(self.names(self.with_default(access, 'full', '')), ['預設（目前是 整台 Mac）', '指定資料夾'])
        onoff = [{'id': 'on', 'name': '開啟'}, {'id': 'off', 'name': '關閉'}]
        self.assertEqual(self.names(self.with_default(onoff, 'off', '')), ['預設（目前是 關閉）', '開啟'])

    def test_chain_default_hides_nothing(self):
        got = self.with_default([{'id': '__none', 'name': '不自動換'}, {'id': 'claude', 'name': 'Claude'}], None, '', 'Claude → Grok')
        self.assertEqual(self.names(got), ['預設（目前是 Claude → Grok）', '不自動換', 'Claude'])

    def test_backup_default_cli_can_be_picked_with_another_model(self):  # #429
        options = [{'id': '__none', 'name': '不自動換'}, {'id': 'claude', 'name': 'Claude'}, {'id': 'grok', 'name': 'Grok'}]
        for own in ('__none', 'grok', '', 'claude'):  # 'claude': opened again after saving it
            got = self.with_default(options, 'claude', own, 'Claude · Sonnet', True)
            self.assertEqual([x['id'] for x in got], ['', '__none', 'claude', 'grok'])
            self.assertEqual(got[2]['name'], 'Claude（固定）')
        self.assertIn("fallbackValue, fallbackDefault, (st.fallbacks || []).length === 1)", JS['20-models.js'])  # only one backup in 設定 names a CLI to keep
        self.assertEqual(self.names(self.with_default([{'id': 'on', 'name': '開啟'}, {'id': 'off', 'name': '關閉'}], 'on', '')), ['預設（目前是 開啟）', '關閉'])  # other settings unchanged

    def test_backup_picked_starts_from_the_settings_model_and_saves_it(self):  # #429: 設定 runs Claude · Opus; the Bot picks Claude（固定）
        stubs = """const state = {data: {settings: {provider: 'codex', fallbacks: ['claude'], fallbackModels: {claude: 'opus'}}}, modelLists: {claude: {models: [{id: 'sonnet', name: 'Sonnet'}, {id: 'opus', name: 'Opus'}, {id: 'haiku', name: 'Haiku'}]}}, modelNames: {}};
const esc = x => String(x), modelWords = m => m, providerShort = p => p, dropdown = (name, value) => '<dd ' + name + '=' + value + '>';
let handler; const document = {addEventListener: (k, f) => { if (k === 'change') handler = f; }};
"""
        drawn = run_js(stubs + JS['38f-backupmodel.js'] + """
let html = ''; const box = {set outerHTML(v) { html = v; }}, form = {querySelector: () => box};
handler({target: {name: 'fallbackChoice', value: 'claude', closest: s => s === '#bot-form' ? form : null}}).then(() => console.log(JSON.stringify([html, backupModelOptions('claude', 'opus').map(o => o.id)])));""")
        self.assertIn('<dd fallbackModel=opus>', drawn[0])
        self.assertEqual(drawn[1], ['', 'opus', 'haiku'])  # Sonnet (Claude's backup default), Opus, Haiku: any of them can be picked
        lines = [snippet('50-forms.js', r'const firstFallback = .*?\n'), snippet('50-forms.js', r"if \(d\.has\('fallbackChoice'\).*?\n"), snippet('50-forms.js', r"if \(d\.has\('fallbackModel'\).*?\n")]
        def save(base, fields):
            return run_js('const form = {botBase: %s}, f = %s, d = {has: k => k in f, get: k => f[k]}, data = {};\n%sconsole.log(JSON.stringify(data))' % (json.dumps(base), json.dumps(fields), ''.join(lines)))
        self.assertEqual(save({'fallbacks': ['grok']}, {'fallbackChoice': 'claude', 'fallbackModel': 'opus'}), {'fallbacks': ['claude'], 'fallbackModels': {'claude': 'opus'}})
        self.assertEqual(save({'fallbacks': ['grok']}, {'fallbackChoice': 'claude', 'fallbackModel': ''}), {'fallbacks': ['claude'], 'fallbackModels': {}})  # Sonnet: Claude's backup default
        self.assertEqual(save({'fallbacks': ['claude'], 'fallbackModels': {'claude': 'opus'}}, {'fallbackChoice': 'claude', 'fallbackModel': 'opus'}), {})
        self.assertEqual(save({'fallbacks': ['grok']}, {'fallbackChoice': 'grok', 'fallbackModel': ''}), {})  # saved Bots left as they were
        self.assertEqual(save({'fallbacks': None}, {}), {})

    def provider_choice(self, provider, account, accounts, main=None):
        fn = snippet('10-chat.js', r'const choiceOptions = .*?\n  \};\n')
        stub = ('const esc = s => String(s); const levelMark = () => ""; const accountLevel = () => 0;'
                'const mainAccountName = id => (%s)[id] || "";' % json.dumps(main or {}) +
                'const state = {data: {settings: {provider: "codex"}}, providers: [{id: "codex", name: "Codex", accounts: %s}, {id: "claude", name: "Claude", accounts: []}]};' % json.dumps(accounts))
        html = run_js(stub + fn + 'console.log(JSON.stringify(choiceOptions(%s, %s)))' % (json.dumps(provider), json.dumps(account)))
        return re.findall(r'<option value="([^"]*)"[^>]*>([^<]*)</option>', html)

    def test_main_account_is_named(self):  # #281③ #333⑥: the CLI's own sign-in by name, not only 預設
        got = self.provider_choice('', '', [{'id': 'w', 'name': 'Waifdance'}], {'codex': 'sean', 'claude': 'amy'})
        self.assertEqual(got, [('', '預設帳號・sean'), ('::w', 'Waifdance')])  # #391: 帳號 only; the CLI is picked with its model
        got = self.provider_choice('claude', '', [], {'codex': 'sean', 'claude': 'amy'})
        self.assertEqual(got, [('claude', '預設帳號・amy')])

    def test_accounts_of_the_chosen_cli(self):
        got = self.provider_choice('codex', 'w', [{'id': 'w', 'name': 'Waifdance'}])
        self.assertEqual([x[0] for x in got], ['codex', 'codex::w'])
        self.assertEqual(len({x[1] for x in got}), len(got))

    def test_model_default_not_twice(self):
        code = JS['20-models.js']
        self.assertIn("'預設（目前是 ' + providerShort(dp) + ' · '", code)  # #391: 預設 once, above the groups
        self.assertNotIn("+ '（預設）' : '各家建議的型號'", code)

if __name__ == '__main__': unittest.main()
