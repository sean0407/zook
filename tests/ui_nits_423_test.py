# -*- coding: utf-8 -*-
"""#423 small screen fixes: Skill cards show no English description (and read a YAML block description), a connector that is
switched off says 已關閉 like its section, the 用量 wait says half a minute, and a menu opened at 字體大小「大」stays on screen."""
import json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'frontend/js'
sys.path.insert(0, str(ROOT / 'backend'))
import discovery

sys.path.insert(0, str(ROOT / 'tests'))
import skills_page_test


def source(name): return (JS / name).read_text(encoding='utf-8')


class BlockDescription(unittest.TestCase):
    def test_a_yaml_block_description_is_read(self):
        text = '---\nname: first-principles-skill\ndescription: |\n  第一性原理的思維工具。\n  觸發詞：「第一性原理」。\nmetadata: x\n---\n# body\n'
        self.assertEqual(discovery._frontmatter(text), ('first-principles-skill', '第一性原理的思維工具。 觸發詞：「第一性原理」。'))
        self.assertEqual(discovery._frontmatter('---\nname: a\ndescription: plain line\n---\n'), ('a', 'plain line'))


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class SkillAndConnectorCards(unittest.TestCase):
    HARNESS, run_page, state = skills_page_test.Cards.HARNESS, skills_page_test.Cards.run_page, skills_page_test.Cards.state

    def test_english_with_a_few_chinese_trigger_words_shows_no_english(self):
        skills = [{'id': 's:rev', 'name': 'codex-review', 'source': 'claude', 'description': 'Cross-review development work with Codex. Use when the user says 審查, review, 交叉審查, or asks for a second opinion on code.'},
                  {'id': 's:br', 'name': 'built-in-browser', 'source': 'claude', 'description': 'Read this skill before the first step that uses the browser pane, its tabs and preview_start.'}]
        items, _ = self.run_page(self.state(skills), 'skills')
        for i in items.values():
            self.assertNotIn('原文說明', i['description']); self.assertNotIn('Use when', i['description']); self.assertNotIn('Read this', i['description'])
        self.assertEqual(items['s:br']['description'], '能做什麼：一套特定工作的做法。')  # "preview_start" is not art

    def test_a_connector_switched_off_says_closed_and_gmail_does_not_say_connected(self):
        mcp = [{'id': 'builtin:gmail', 'name': 'Gmail', 'source': 'builtin', 'gmail': True, 'address': 'a@b.c'},
               {'id': 'zook:m', 'name': 'Mine', 'source': 'zook', 'editable': True, 'config': {'command': 'mine'}}]
        items, _ = self.run_page(self.state(mcp=mcp), 'mcp')
        for i in items.values():
            self.assertEqual((i['group'], i['meta']), ('已關閉', '已關閉'))
        self.assertNotIn('已連接', items['builtin:gmail']['description']); self.assertIn('a@b.c', items['builtin:gmail']['description'])


class SmallText(unittest.TestCase):
    def test_usage_wait_is_not_promised_as_ten_seconds(self):
        self.assertNotIn('約需 10 秒', source('32b-cards.js')); self.assertIn('可能要等半分鐘', source('32b-cards.js'))


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class ZoomedMenu(unittest.TestCase):
    """The click handler that opens a menu, run with a page zoomed to 1.12: the menu must end inside the window."""
    HARNESS = r'''
const fs = require('fs'), src = fs.readFileSync(process.argv[2], 'utf8');
const place = src.slice(src.indexOf('  function menuPlace'), src.indexOf('\n  }\n', src.indexOf('  function menuPlace')) + 4);
const start = src.indexOf("    if (btn) {\n      const dd = btn.closest('.dd')"), end = src.indexOf('    if (opt) {', start);
const Z = 1.12, W = 1024, H = 700;
const menu = {style: {}, offsetWidth: 236, offsetHeight: 120, clientHeight: 118, scrollHeight: 118};
const dd = {classList: {on: false, contains(c) { return this.on; }, toggle(c, v) { this.on = v; }}, querySelector: s => s === '.dd-menu' ? menu : null};
// The button in page px is 70 wide at 800..870; a zoomed page reports its box multiplied by Z.
const btn = {offsetWidth: 70, closest: () => dd, setAttribute() {}, getBoundingClientRect: () => ({left: 800 * Z, right: 870 * Z, width: 70 * Z, top: 400 * Z, bottom: 430 * Z})};
const window = {innerWidth: W, innerHeight: H}, innerWidth = W, innerHeight = H, closeDropdowns = () => {}, ddFilter = () => {}, setTimeout = () => {};
const e = {stopPropagation() {}};
eval(place + '\n(() => {' + src.slice(start, end) + '})()');
const left = menu.style.left === 'auto' ? W / Z - parseFloat(menu.style.right) - menu.offsetWidth : parseFloat(menu.style.left);  // #481: held by its right edge
console.log(JSON.stringify({left, width: menu.offsetWidth}));
'''

    def test_menu_stays_inside_the_window_when_zoomed(self):
        with tempfile.TemporaryDirectory() as d:
            h = Path(d) / 'h.js'; h.write_text(self.HARNESS, encoding='utf-8')
            out = subprocess.run(['node', str(h), str(JS / '30-pages.js')], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        r = json.loads(out.stdout)
        self.assertLessEqual((r['left'] + r['width']) * 1.12, 1024)  # page px drawn zoomed, against the real window


if __name__ == '__main__': unittest.main()
