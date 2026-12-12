# -*- coding: utf-8 -*-
"""#480② a CLI slow to give its model list is said in plain words after a few seconds, not 「正在讀取型號清單…」 for half a minute;
#481 a menu that grows while open (a model list coming in) stays inside its button's right edge and the window;
#482 全部停止's toast that counts the stopped replies is not covered by each reply's own 「已停止回覆」."""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'frontend/js'
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)


def source(name): return (JS / name).read_text(encoding='utf-8')


def run_node(code, *args):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / 'h.js'; f.write_text(code, encoding='utf-8')
        out = subprocess.run([NODE, str(f), *args], capture_output=True, text=True, timeout=30)
    if out.returncode != 0: raise AssertionError(out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])


# loadModels from 20-models.js with Codex answering at once and Grok (a fake, installed) never answering until told to.
MODELS = r"""
const fs = require('fs'), src = fs.readFileSync(process.argv[2], 'utf8');
const start = src.indexOf('  async function loadModels'), end = src.indexOf('\n  function saveBotDraft', start);
const code = src.slice(start, end);
const state = {data: {settings: {provider: 'codex'}}, providers: [{id: 'codex', installed: true}, {id: 'grok', installed: true}, {id: 'gemini', kind: 'generic', installed: true}], modelNames: {}};
let grokDone;
const late = JSON.parse(process.argv[3] || '{"models": [{"id": "grok-4"}]}');  // what the Mac says about Grok in the end
const api = url => url.includes('grok') ? new Promise(r => { grokDone = () => r(late); }) : url.includes('gemini') ? Promise.resolve({models: [], source: 'none', status: 'unavailable'})
  : Promise.resolve({models: [{id: 'gpt-x'}]});  // a generic CLI with no list of its own is not 讀不到
const providerShort = id => ({codex: 'Codex', grok: 'Grok', gemini: 'Gemini'})[id], modelMenu = () => '', mirrorSelects = () => {}, redrawBackupModels = () => {}, esc = s => s, modelWords = () => '';
const note = {textContent: ''};
const form = {id: 'settings-form', isConnected: true, elements: {provider: {value: ''}, model: {value: ''}, modelSelect: {}}, querySelector: () => note};
const MODEL_WAIT_MS = 60;  // the page waits 8 s; a short wait here
eval(code.replace(/const MODEL_WAIT_MS = \d+;/, ''));
(async () => {
  const out = {};
  const ended = await Promise.race([loadModels(form).then(() => true), new Promise(r => setTimeout(() => r(false), 1500))]);
  out.ended = ended; out.slow = note.textContent;
  grokDone(); await new Promise(r => setTimeout(r, 20));
  out.later = note.textContent; out.grok = (state.modelLists.grok?.models || []).map(m => m.id);
  console.log(JSON.stringify(out));
})();
"""

# The click handler that opens a menu (30-pages.js): a 160 px button at the right of a 1024 px window, a 224 px menu that then grows.
MENU = r"""
const fs = require('fs'), src = fs.readFileSync(process.argv[2], 'utf8');
const place = src.slice(src.indexOf('  function menuPlace'), src.indexOf('\n  }\n', src.indexOf('  function menuPlace')) + 4);
const start = src.indexOf("    if (btn) {\n      const dd = btn.closest('.dd')"), end = src.indexOf('    if (opt) {', start);
const W = 1024, H = 700, BTN = {left: 816, right: 976};
const run = (box, width) => {
  const menu = {style: {}, offsetWidth: width, offsetHeight: 120, clientHeight: 118, scrollHeight: 118};
  const dd = {classList: {on: false, contains() { return this.on; }, toggle(c, v) { this.on = v; }}, querySelector: s => s === '.dd-menu' ? menu : null};
  const btn = {offsetWidth: box.right - box.left, closest: () => dd, setAttribute() {}, getBoundingClientRect: () => ({...box, width: box.right - box.left, top: 300, bottom: 330})};
  const window = {innerWidth: W, innerHeight: H}, innerWidth = W, innerHeight = H, closeDropdowns = () => {}, ddFilter = () => {}, setTimeout = () => {};
  const e = {stopPropagation() {}};
  eval(place + '\n(() => {' + src.slice(start, end) + '})()');
  return menu.style;
};
// Where a fixed menu with these styles is drawn, and how wide it ends up when its content wants `want` px.
const drawn = (s, want) => {
  const w = Math.min(want, s.maxWidth ? parseFloat(s.maxWidth) : Infinity);
  const left = s.left && s.left !== 'auto' ? parseFloat(s.left) : W - parseFloat(s.right) - w;
  return {left, right: left + w};
};
const right = run(BTN, 224), leftEdge = run({left: 20, right: 120}, 224);
console.log(JSON.stringify({opened: drawn(right, 224), grown: drawn(right, 272), huge: drawn(right, 2000), atLeft: drawn(leftEdge, 224), atLeftHuge: drawn(leftEdge, 2000)}));
"""

# 37e-stopall.js with ask() saying yes at once and the Mac stopping two replies.
STOP = r"""
const noop = () => {}, document = {addEventListener: noop, querySelector: () => null};
const state = {data: {groups: [], jobs: [{id: 'j1', status: 'running'}, {id: 'j2', status: 'running'}]}};
const toasts = [], toast = t => toasts.push(t), refresh = async () => {};
const ask = async o => { await o.run(); return true; };
const post = async () => ({text: '已停止 2 則回覆。', items: [{type: 'bot', id: 'j1'}, {type: 'bot', id: 'j2'}]});
__CODE__
(async () => { await stopAllAsk(); console.log(JSON.stringify({toasts, j1: quietStop('j1'), j2: quietStop('j2'), other: quietStop('j9')})); })();
"""


@unittest.skipUnless(NODE, 'needs node to run the page code')
class SlowModelList(unittest.TestCase):
    def test_a_cli_that_does_not_answer_is_said_and_its_list_still_comes_in(self):
        o = run_node(MODELS, str(JS / '20-models.js'))
        self.assertTrue(o['ended'])  # main: loadModels waits for Grok, and the page keeps 「正在讀取型號清單…」
        self.assertEqual(o['slow'], '讀不到 Grok 的型號清單，可以按「重新整理清單」再試一次。')
        self.assertEqual(o['later'], '')  # the list came in after all: nothing left to say
        self.assertEqual(o['grok'], ['grok-4'])

    def test_a_list_the_mac_could_not_read_in_time_keeps_the_note(self):
        # #486: grok models past the Mac's 20 s comes back 200 with no models and status 'unavailable'; the note must stay.
        o = run_node(MODELS, str(JS / '20-models.js'), json.dumps({'models': [], 'source': 'none', 'status': 'unavailable'}))
        self.assertEqual(o['slow'], '讀不到 Grok 的型號清單，可以按「重新整理清單」再試一次。')
        self.assertEqual(o['later'], o['slow'])  # main: cleared at 20 s as if the list had come in


@unittest.skipUnless(NODE, 'needs node to run the page code')
class MenuInsideItsButton(unittest.TestCase):
    def test_a_menu_that_grows_while_open_stays_inside_the_button_and_the_window(self):
        o = run_node(MENU, str(JS / '30-pages.js'))
        for k in ('opened', 'grown', 'huge'):
            self.assertLessEqual(o[k]['right'], 976, k)  # main: a menu 48 px wider after opening ends 48 px past the button
            self.assertGreaterEqual(o[k]['left'], 8, k)
        for k in ('atLeft', 'atLeftHuge'):  # no room on the left of the button: starts at the window's left edge, ends inside it
            self.assertEqual(o[k]['left'], 8, k); self.assertLessEqual(o[k]['right'], 1024 - 8, k)


@unittest.skipUnless(NODE, 'needs node to run the page code')
class StopAllToast(unittest.TestCase):
    def test_the_replies_stop_all_ended_do_not_cover_its_toast(self):
        o = run_node(STOP.replace('__CODE__', source('37e-stopall.js')))
        self.assertEqual(o['toasts'], ['已停止 2 則回覆。'])
        self.assertEqual((o['j1'], o['j2'], o['other']), (True, True, False))
        self.assertIn("if (j.status === 'cancelled' && !quietStop(jobId)) toast('已停止回覆')", source('30-pages.js'))


if __name__ == '__main__': unittest.main()
