# -*- coding: utf-8 -*-
"""#426, #472: 設定 shows a slot for each backup (at least two); saving sends the list as drawn, so one changed meanwhile is not overwritten."""
import json, shutil, subprocess, unittest
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / 'frontend/js/38f-backupmodel.js').read_text(encoding='utf-8')


@unittest.skipUnless(shutil.which('node'), 'node is needed to run the page code')
class BackupSlotsTest(unittest.TestCase):
    def save(self, settings, slots):
        code = '''let listener, sent;
const state = {data: {settings: %s}}, slots = %s;
const esc = x => String(x), modelWords = m => m, providerShort = p => p, dropdown = () => '', toast = () => {}, render = () => {};
const post = async (path, body) => { sent = body; return body; };
const box = (p, m) => ({dataset: {backupModel: p}, querySelector: () => ({value: m})});
const document = {addEventListener: (k, f) => { listener = f; }, querySelectorAll: () => slots.map(([p, m]) => ({value: p, closest: () => ({querySelector: () => box(p, m)})}))};
''' % (json.dumps(settings), json.dumps(slots))
        base = {'dataset': {'fallbackBase': json.dumps([settings.get('fallbacks', []), settings.get('fallbackModels', {})])}}
        code += JS + '\nlistener({target: {closest: s => s === "[data-fallback-base]" ? %s : null, dataset: {fallbackSlot: ""}}}).then(() => console.log(JSON.stringify(sent)));' % json.dumps(base)
        out = subprocess.run(['node', '-e', code], capture_output=True, text=True, timeout=30)
        if out.returncode: raise AssertionError(out.stderr)
        return json.loads(out.stdout)

    def test_every_backup_has_its_slot_and_any_can_be_removed(self):  # #472①: a third one and after can be set to 不使用 too
        settings = {'fallbacks': ['claude', 'grok', 'custom-mine'], 'fallbackModels': {'claude': 'opus', 'custom-mine': 'm1'}}
        base = {'fallbacks': settings['fallbacks'], 'fallbackModels': settings['fallbackModels']}
        self.assertEqual(self.save(settings, [['antigravity', 'flash'], ['grok', ''], ['custom-mine', 'm1']]),
                         {'fallbacks': ['antigravity', 'grok', 'custom-mine'], 'fallbackModels': {'antigravity': 'flash', 'custom-mine': 'm1'}, 'fallbacksBase': base})
        self.assertEqual(self.save(settings, [['claude', 'opus'], ['grok', ''], ['', '']]), {'fallbacks': ['claude', 'grok'], 'fallbackModels': {'claude': 'opus'}, 'fallbacksBase': base})
        self.assertEqual(self.save({'fallbacks': ['claude']}, [['grok', ''], ['', '']]), {'fallbacks': ['grok'], 'fallbackModels': {}, 'fallbacksBase': {'fallbacks': ['claude'], 'fallbackModels': {}}})


if __name__ == '__main__':
    unittest.main()
