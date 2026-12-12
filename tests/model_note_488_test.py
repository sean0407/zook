# -*- coding: utf-8 -*-
"""#488 Antigravity or Cursor with no model list is mostly not signed in: the settings page says the Mac's own words
(「請確認已登入…」), not 「可以按「重新整理清單」再試一次」. Grok past its 20 s keeps that hint (#486); Gemini and custom CLIs are not listed."""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'frontend/js'
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)

# loadModels from 20-models.js with fake answers for each CLI (none of them run).
MODELS = r"""
const fs = require('fs'), src = fs.readFileSync(process.argv[2], 'utf8');
const start = src.indexOf('  async function loadModels'), end = src.indexOf('\n  function saveBotDraft', start);
const answers = JSON.parse(process.argv[3]);
const state = {data: {settings: {provider: 'codex'}}, providers: [{id: 'codex', installed: true}, {id: 'grok', kind: 'grok', installed: true},
  {id: 'antigravity', kind: 'antigravity', installed: true}, {id: 'cursor', kind: 'cursor', installed: true},
  {id: 'gemini', kind: 'generic', installed: true}, {id: 'mine', kind: 'generic', installed: true}], modelNames: {}};
const api = url => { const id = new URLSearchParams(url.split('?')[1]).get('provider'), a = answers[id] || {models: [{id: 'x'}]}; return a === 'fail' ? Promise.reject(new Error()) : Promise.resolve(a); };
const providerShort = id => ({codex: 'Codex', grok: 'Grok', antigravity: 'Antigravity', cursor: 'Cursor', gemini: 'Gemini', mine: '自訂'})[id];
const modelMenu = () => '', mirrorSelects = () => {}, redrawBackupModels = () => {}, esc = s => s, modelWords = () => '';
const note = {textContent: ''}, MODEL_WAIT_MS = 500;
const form = {id: 'settings-form', isConnected: true, elements: {provider: {value: ''}, model: {value: ''}, modelSelect: {}}, querySelector: () => note};
eval(src.slice(start, end));
loadModels(form).then(() => console.log(JSON.stringify(note.textContent)));
"""

NONE = {'models': [], 'source': 'none', 'status': 'unavailable'}
GROK = dict(NONE, note='讀不到 Grok 的型號清單，請確認已安裝 Grok。')
AG = dict(NONE, note='讀不到 Antigravity 的型號清單，請確認已登入 Antigravity。')
CURSOR = dict(NONE, note='讀不到 Cursor 的型號清單，請確認已登入 Cursor。')
GENERIC = dict(NONE, note='這一家沒有型號清單，會用它建議的。')


def note(answers):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / 'h.js'; f.write_text(MODELS, encoding='utf-8')
        out = subprocess.run([NODE, str(f), str(JS / '20-models.js'), json.dumps(answers)], capture_output=True, text=True, timeout=30)
    if out.returncode != 0: raise AssertionError(out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, 'needs node to run the page code')
class SignInNote(unittest.TestCase):
    def test_not_signed_in_says_sign_in_and_grok_keeps_the_refresh_hint(self):
        text = note({'grok': GROK, 'antigravity': AG, 'cursor': CURSOR, 'gemini': GENERIC, 'mine': GENERIC})
        self.assertIn(AG['note'], text); self.assertIn(CURSOR['note'], text)
        self.assertIn('讀不到 Grok 的型號清單，可以按「重新整理清單」再試一次。', text)  # #486 stays
        self.assertNotIn('Gemini', text); self.assertNotIn('自訂', text)
        self.assertEqual(text.count('重新整理清單'), 1)  # main: 「讀不到 Grok、Antigravity、Cursor 的型號清單，可以按「重新整理清單」…」

    def test_only_sign_in(self):
        self.assertEqual(note({'antigravity': AG, 'gemini': GENERIC}), AG['note'])

    def test_no_words_from_the_mac_or_a_failed_request_keeps_the_refresh_hint(self):
        self.assertEqual(note({'antigravity': NONE, 'cursor': 'fail'}), '讀不到 Antigravity、Cursor 的型號清單，可以按「重新整理清單」再試一次。')

    def test_every_list_in_says_nothing(self):
        self.assertEqual(note({'gemini': GENERIC, 'mine': GENERIC}), '')


if __name__ == '__main__': unittest.main()
