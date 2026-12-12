# -*- coding: utf-8 -*-
"""#453 #457: every Bot's form has 備用模型 (預設 when it has no list of its own); going back to 預設 clears the models chosen for
its old list; the model menu lists a model once, even when the one chosen is the backup's default (設定: Claude · Sonnet)."""
import json, re, shutil, subprocess, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = {p.name: p.read_text(encoding='utf-8') for p in (ROOT / 'frontend/js').glob('*.js')}
SAVE = [r'const firstFallback = .*?\n', r"if \(d\.has\('fallbackChoice'\).*?\n", r'if \(data\.fallbacks === null\).*?\n', r"else if \(d\.has\('fallbackModel'\).*?\n"]


def snippet(name, pattern):
    found = re.search(pattern, JS[name], re.S)
    if not found: raise AssertionError('not found in %s: %s' % (name, pattern))
    return found.group(0)


class BackupRowTest(unittest.TestCase):  # read from the page code: no CLI and no node needed
    def test_every_bot_form_has_the_row(self):
        form = snippet('20-models.js', r"modal\('編輯 Bot'.*?\n")
        self.assertIn("<div data-fixed-model>${settingRow('備用模型'", form)
        self.assertNotIn('Array.isArray(b.fallbacks) ?', form)  # #374 drew it only for a Bot with its own list

    def test_save_steps_are_there(self):
        for pattern in SAVE: snippet('50-forms.js', pattern)
        self.assertIn("id: p === 'claude' && current === base ? current : ''", JS['38f-backupmodel.js'])


@unittest.skipUnless(shutil.which('node'), 'node is needed to run the page code')
class BackupRowPageTest(unittest.TestCase):
    def run_js(self, code):
        out = subprocess.run(['node', '-e', code], capture_output=True, text=True, timeout=30)
        if out.returncode: raise AssertionError(out.stderr)
        return json.loads(out.stdout)

    def save(self, base, fields):
        lines = ''.join(snippet('50-forms.js', p) for p in SAVE)
        return self.run_js('const form = {botBase: %s}, f = %s, d = {has: k => k in f, get: k => f[k]}, data = {};\n%sconsole.log(JSON.stringify(data))' % (json.dumps(base), json.dumps(fields), lines))

    def test_back_to_default_clears_the_models(self):  # #453②
        own = {'fallbacks': ['claude'], 'fallbackModels': {'claude': 'opus'}}
        self.assertEqual(self.save(own, {'fallbackChoice': ''}), {'fallbacks': None, 'fallbackModels': {}})
        self.assertEqual(self.save(own, {'fallbackChoice': '', 'fallbackModel': 'haiku'}), {'fallbacks': None, 'fallbackModels': {}})  # a model menu left over
        self.assertEqual(self.save({}, {'fallbackChoice': ''}), {})  # a Bot on 預設 saved untouched: nothing written
        self.assertEqual(self.save(own, {'fallbackChoice': 'claude', 'fallbackModel': 'opus'}), {})
        self.assertEqual(self.save({}, {'fallbackChoice': 'claude', 'fallbackModel': 'opus'}), {'fallbacks': ['claude'], 'fallbackModels': {'claude': 'opus'}})

    def options(self, settings, current):
        stubs = "const state = {data: {settings: %s}, modelLists: {claude: {models: [{id: 'sonnet', name: 'Sonnet（均衡）'}, {id: 'opus', name: 'Opus（最強）'}, {id: 'claude-sonnet-5-5', name: 'claude-sonnet-5-5'}]}}, modelNames: {claude: {sonnet: 'Sonnet（均衡）'}}};\n" % json.dumps(settings)
        stubs += "const esc = x => String(x), modelWords = m => m, providerShort = p => p, dropdown = () => '', document = {addEventListener() {}};\n"
        return self.run_js(stubs + JS['38f-backupmodel.js'] + '\nconsole.log(JSON.stringify(backupModelOptions("claude", %s)))' % json.dumps(current))

    def test_a_model_is_listed_once(self):  # #457: 設定 runs Claude · Sonnet, the Bot picks Claude（固定）
        got = self.options({'provider': 'codex', 'fallbacks': ['claude'], 'fallbackModels': {'claude': 'sonnet'}}, 'sonnet')
        self.assertEqual([o['name'] for o in got], ['Sonnet（均衡）（預設）', 'Opus（最強）', 'claude-sonnet-5-5'])
        self.assertEqual(got[0]['id'], 'sonnet')  # the value kept as saved: a saved Bot's backup is not rewritten
        self.assertEqual([o['id'] for o in self.options({'provider': 'codex'}, '')], ['', 'opus', 'claude-sonnet-5-5'])
        self.assertEqual([o['id'] for o in self.options({'provider': 'codex'}, 'gone')], ['', 'opus', 'claude-sonnet-5-5', 'gone'])


if __name__ == '__main__':
    unittest.main()
