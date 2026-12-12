# -*- coding: utf-8 -*-
"""#422 deleting a Bot: the question points to where it really comes back (設定 > 資料控管 > 最近刪除的 Bot), the toast has 復原,
nobody else's conversation opens in its place, and a sidebar search with nothing found says so."""
import json, os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'frontend/js'
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)


def source(name): return (JS / name).read_text(encoding='utf-8')


def function(src, name):
    start = src.index('function ' + name + '(')
    depth, i = 0, src.index('{', start)
    while True:
        depth += {'{': 1, '}': -1}.get(src[i], 0); i += 1
        if not depth: return src[start:i]


TOAST = r"""
const made = [];
const el = {children: [], classList: {set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }, toggle(c, on) { on ? this.set.add(c) : this.set.delete(c); }},
  set textContent(v) { this.text = v; this.children = []; }, append(...xs) { this.children.push(...xs); }};
const $ = () => el, document = {createElement: () => { const b = {remove() { el.children.splice(el.children.indexOf(b), 1); }}; made.push(b); return b; }};
__CODE__
let ran = 0;
const out = {};
toast('已刪除 Bot', 100, {label: '復原', run: () => { ran++; }});
const btn = el.children.find(x => typeof x === 'object');
out.label = btn && btn.textContent; out.clickable = el.classList.set.has('with-action');
btn.onclick(); out.ran = ran; out.hiddenAfter = !el.classList.set.has('show') && !el.children.includes(btn);  // #451①: no second 復原 by keyboard
toast('一般訊息');
out.plainHasButton = el.children.some(x => typeof x === 'object'); out.plainClickable = el.classList.set.has('with-action');
console.log(JSON.stringify(out));
"""


class BotDeleteUndoTest(unittest.TestCase):
    def test_question_points_to_the_real_place(self):
        ask = function(source('34f-multiselect.js'), 'askDeleteBots')
        self.assertIn('設定 > 資料控管 > 最近刪除的 Bot', ask)
        self.assertNotIn('各模型使用量', ask)

    def test_both_deletes_end_the_same_way_with_undo(self):
        multi, actions = source('34f-multiselect.js'), source('40-actions.js')
        after = function(multi, 'afterDeleteBots')
        self.assertIn("label: '復原'", after)
        self.assertIn("/restore'", after)                       # the existing 喚回 call, no new backend
        self.assertIn('state.unpicked = true', after)           # nobody else is opened in its place
        self.assertIn('afterDeleteBots(ids)', multi)
        self.assertIn('afterDeleteBots([', actions)
        self.assertNotIn("toast('已刪除 Bot')", actions)

    def test_no_other_bot_is_picked_after_a_delete(self):
        pages = source('30-pages.js')
        self.assertIn('state.selected ? !activeBot() : !state.unpicked', pages)
        self.assertIn('if (state.selected) state.unpicked = false', pages)  # picking a Bot again ends it
        chat = function(source('10-chat.js'), 'chat')
        self.assertIn('選一個 Bot 開始對話', chat)                  # other Bots remain: not the first-run welcome

    def test_search_with_nothing_found_says_so(self):
        side = function(source('10-chat.js'), 'sidebar')
        self.assertIn('找不到符合的 Bot', side)
        self.assertIn('state.searchedFor!==state.query', side)  # not before the conversations were searched
        self.assertIn('state.searchedFor = q', source('34-paging.js'))

    @unittest.skipUnless(NODE, 'needs node to run the page code')
    def test_toast_can_carry_a_button(self):
        code = TOAST.replace('__CODE__', function(source('10-chat.js'), 'toast'))
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'h.js'; f.write_text(code, encoding='utf-8')
            out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        got = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertEqual(got, {'label': '復原', 'clickable': True, 'ran': 1, 'hiddenAfter': True, 'plainHasButton': False, 'plainClickable': False})


if __name__ == '__main__':
    unittest.main()
