# -*- coding: utf-8 -*-
"""#391: 家＋型號 in one menu (編輯 Bot, 設定的預設模型); 帳號 stays its own menu; a typed model name is under 設定 → 進階.
- Each CLI is a group whose first choice is its 建議的型號; the value is 「CLI::model」, so what is saved (provider, model) is unchanged.
- A Bot saved before (model empty, or a model the list does not have) shows as it is."""
import json, re, shutil, subprocess, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = {p.name: p.read_text(encoding='utf-8') for p in (ROOT / 'frontend/js').glob('*.js')}
ALL = ''.join(JS[k] for k in sorted(JS))


def run_js(code):
    out = subprocess.run(['node', '-e', code], capture_output=True, text=True, timeout=30)
    if out.returncode: raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class OneMenu(unittest.TestCase):
    def menu(self, lists, current, head='', claude=None):
        fn = re.search(r'  function modelMenu\(.*?\n  }\n', JS['20-models.js'], re.S)
        self.assertIsNotNone(fn)
        stub = ('const esc = s => String(s); const providerShort = id => ({codex: "Codex", claude: "Claude"})[id];'
                'const cliRow = () => ({}); const modelWords = () => "";')
        html = run_js(stub + fn.group(0) + 'console.log(JSON.stringify(modelMenu([{id: "codex"}, %s], %s, %s, %s)))'
                      % (json.dumps(claude or {'id': 'claude'}), json.dumps(lists), json.dumps(current), json.dumps(head)))
        groups = re.findall(r'<optgroup label="([^"]*)">(.*?)</optgroup>', html)
        return html, [(g, re.findall(r'<option value="([^"]*)">([^<]*)</option>', body)) for g, body in groups]

    def test_each_cli_a_group_with_its_suggested_model_first(self):
        lists = {'codex': {'models': [{'id': 'gpt-6', 'name': 'GPT-6'}]}, 'claude': {'models': [{'id': 'opus', 'name': 'Opus'}]}}
        _, groups = self.menu(lists, 'claude::opus')
        self.assertEqual([g for g, _ in groups], ['Codex', 'Claude'])
        self.assertEqual(groups[0][1], [('codex::', 'Codex · 建議的型號'), ('codex::gpt-6', 'Codex · GPT-6')])
        self.assertEqual(groups[1][1][0], ('claude::', 'Claude · 建議的型號'))

    def test_saved_values_still_show(self):
        lists = {'codex': {'models': [{'id': 'gpt-6', 'name': 'GPT-6'}]}, 'claude': {'models': []}}
        _, groups = self.menu(lists, 'codex::old-model')  # a model the list no longer has stays, said
        self.assertIn(('codex::old-model', 'Codex · old-model（不在這一家的清單裡，可能無法回覆）'), groups[0][1])
        html, _ = self.menu({}, 'claude::', '<option value="">預設</option>')  # lists not read yet: model empty is 建議的型號
        self.assertTrue(html.startswith('<option value="">預設</option>'))
        self.assertIn('<option value="claude::">Claude · 建議的型號</option>', html)

    def test_a_cli_not_installed_is_still_listed(self):
        _, groups = self.menu({}, 'codex::', claude={'id': 'claude', 'installed': False})
        self.assertEqual([g for g, _ in groups], ['Codex', 'Claude（未安裝）'])


class Wiring(unittest.TestCase):
    def test_bot_form_has_one_model_menu_and_an_account_menu(self):
        start = ALL.index("modal('編輯 Bot'")
        form = ALL[start:ALL.index('</form>', start)]
        self.assertIn("${modelPicker(b.model || '')}", form)
        self.assertIn('帳號<select name="providerChoice">${choiceOptions(b.provider || \'\', b.account || \'\')}', form)
        self.assertNotIn('模型與帳號', form)

    def test_settings_one_menu_and_typed_name_under_advanced(self):
        code = JS['38c-settings.js']
        self.assertNotIn('預設用哪家 AI', code)
        self.assertIn('<strong>預設模型</strong>', code)
        self.assertIn("settingsFold('model-typed'", code)
        self.assertIn('class="relay-input" name="modelCustom" form="settings-form"', code)
        self.assertNotIn('__custom__', ALL)

    def test_picking_sets_provider_and_model(self):
        code = JS['50-forms.js']
        self.assertIn("form.elements.provider.value = provider; form.elements.model.value = cut < 0 ? '' : v.slice(cut + 2);", code)


if __name__ == '__main__': unittest.main()
