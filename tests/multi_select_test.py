# -*- coding: utf-8 -*-
"""#366 the sidebar Bot list can pick several Bots at once (like Grok): Shift picks a range, Cmd/Ctrl adds or takes away one,
and the right-click menu then works on all of them (釘選, 移至, 刪除 N 個 Bot); a plain click or Esc drops the picks."""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'frontend/js'
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)


def source(name): return (JS / name).read_text(encoding='utf-8')


def run_node(code):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / 'h.js'; f.write_text(code, encoding='utf-8')
        out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
    if out.returncode != 0: raise AssertionError(out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])


PAGE = r"""
const noop = () => {}, window = {addEventListener: noop}, document = {addEventListener: noop};
const state = {data: {bots: [], settings: {sections: []}}};
const esc = s => String(s);
__CODE__
const order = ['a', 'b', 'c', 'd', 'e'];
let s = {ids: [], anchor: null};
const out = {};
s = multiPick(s, order, 'b', 'shift'); out.first = s.ids.slice();                 // no start yet: only that one
s = multiPick(s, order, 'd', 'shift'); out.range = s.ids.slice();                 // b..d
s = multiPick(s, order, 'c', 'shift'); out.shiftOff = s.ids.slice();              // shift on a picked one takes it away
s = multiPick(s, order, 'a', 'cmd'); out.cmdOn = s.ids.slice();
s = multiPick(s, order, 'a', 'cmd'); out.cmdOff = s.ids.slice();
let r = multiPick({ids: [], anchor: null}, order, 'e', 'shift'); r = multiPick(r, order, 'c', 'shift'); out.upward = r.ids.slice();
const bots = [{id: 'a', name: 'A', pinned: true, section: 'S1'}, {id: 'b', name: 'B', section: 'S1'}, {id: 'c', name: 'C', section: 'S2'}];
out.many = multiMenu(['a', 'b', 'c'], bots, ['S1', 'S2']).map(x => x.label);
out.one = multiMenu(['b'], bots, ['S1', 'S2']).map(x => x.label);
out.pinAll = changedBots(bots, ['b', 'c'], {pinned: true}).map(b => [b.id, !!b.pinned, b.section]);
out.moveAll = changedBots(bots, ['a', 'b'], {pinned: false, section: 'S2'}).map(b => [b.id, !!b.pinned, b.section]);
out.unchanged = bots.map(b => [b.id, !!b.pinned, b.section]);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, 'needs node to run the page code')
class Picking(unittest.TestCase):
    def setUp(self):
        self.out = run_node(PAGE.replace('__CODE__', source('34f-multiselect.js')))

    def test_shift_and_cmd(self):
        o = self.out
        self.assertEqual(o['first'], ['b'])
        self.assertEqual(o['range'], ['b', 'c', 'd'])
        self.assertEqual(o['shiftOff'], ['b', 'd'])
        self.assertEqual(o['cmdOn'], ['a', 'b', 'd'])
        self.assertEqual(o['cmdOff'], ['b', 'd'])
        self.assertEqual(o['upward'], ['c', 'd', 'e'])

    def test_menu_says_how_many(self):
        many, one = self.out['many'], self.out['one']
        self.assertIn('釘選 3 個 Bot', many)
        self.assertIn('將 3 個 Bot 移至', many)
        self.assertIn('刪除 3 個 Bot…', many)
        self.assertFalse(any('編輯' in x for x in many))      # one-Bot actions are not offered for several
        self.assertIn('編輯設定…', one); self.assertIn('刪除 Bot…', one); self.assertIn('釘選', one)

    def test_pin_and_move_keep_order(self):
        self.assertEqual(self.out['pinAll'], [['a', True, 'S1'], ['b', True, 'S1'], ['c', True, 'S2']])
        self.assertEqual(self.out['moveAll'], [['a', False, 'S2'], ['b', False, 'S2'], ['c', False, 'S2']])
        self.assertEqual(self.out['unchanged'], [['a', True, 'S1'], ['b', False, 'S1'], ['c', False, 'S2']])


class Wiring(unittest.TestCase):
    def test_rows_show_picks_and_delete_asks_with_names(self):
        self.assertIn('picked', source('10-chat.js'))                      # a picked row is drawn marked
        ms = source('34f-multiselect.js')
        self.assertIn("'contextmenu'", ms)
        self.assertIn('Escape', ms)
        self.assertIn('askDeleteBots(', source('40-actions.js'))          # the Bot form's 刪除 asks the same question
        self.assertIn('.side-row.picked', (ROOT / 'frontend/style.css').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
