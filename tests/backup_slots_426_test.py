# -*- coding: utf-8 -*-
"""#426: 設定 shows two backup slots; a longer list (this Mac's own CLI after a synced list) keeps what the slots do not show when one is changed."""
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
        code += JS + '\nlistener({target: {closest: () => null, dataset: {fallbackSlot: ""}}}).then(() => console.log(JSON.stringify(sent)));'
        out = subprocess.run(['node', '-e', code], capture_output=True, text=True, timeout=30)
        if out.returncode: raise AssertionError(out.stderr)
        return json.loads(out.stdout)

    def test_what_the_slots_do_not_show_is_kept(self):
        settings = {'fallbacks': ['claude', 'grok', 'custom-mine'], 'fallbackModels': {'claude': 'opus', 'custom-mine': 'm1'}}
        self.assertEqual(self.save(settings, [['antigravity', 'flash'], ['grok', '']]),
                         {'fallbacks': ['antigravity', 'grok', 'custom-mine'], 'fallbackModels': {'antigravity': 'flash', 'custom-mine': 'm1'}})
        self.assertEqual(self.save(settings, [['', ''], ['', '']]), {'fallbacks': ['custom-mine'], 'fallbackModels': {'custom-mine': 'm1'}})
        self.assertEqual(self.save({'fallbacks': ['claude']}, [['grok', ''], ['', '']]), {'fallbacks': ['grok'], 'fallbackModels': {}})


if __name__ == '__main__':
    unittest.main()
