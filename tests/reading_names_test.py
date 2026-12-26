# -*- coding: utf-8 -*-
"""What a screen reader and the eye are told: menus and switches say what they set, counts and reasons are said in the form, names
are the ones on screen, colours are readable, and an answered question can be read back."""
import json, os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'frontend/js'
CSS = (ROOT / 'frontend/style.css').read_text(encoding='utf-8')
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)
ALL = '\n'.join(p.read_text(encoding='utf-8') for p in sorted(JS.glob('*.js')))
ESC = "const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/\"/g, '&quot;');\n"


def function(name):
    a = ALL.index('  function %s(' % name); return ALL[a:ALL.index('\n  }\n', a) + 5]


def line(start):
    a = ALL.index('  ' + start); return ALL[a:ALL.index('\n', a) + 1]


def optional(start): return line(start) if '  ' + start in ALL else ''


def run(code):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / 'h.js'; f.write_text(ESC + code, encoding='utf-8')
        out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
    if out.returncode: raise AssertionError(out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])


def luminance(c):
    rgb = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = [x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4 for x in rgb]
    return .2126 * r + .7152 * g + .0722 * b


def contrast(a, b):
    hi, lo = sorted([luminance(a), luminance(b)], reverse=True); return (hi + .05) / (lo + .05)


@unittest.skipUnless(NODE, 'needs node')
class Names(unittest.TestCase):
    def test_a_menu_says_its_field_and_its_choice(self):
        said = "const said = h => h.match(/<button type=\"button\" class=\"dd-btn\".*?<span class=\"dd-chev\"/s)[0].replace(/<[^>]*>|<span.*$/g, '').trim();\n"
        out = run(function('dropdown') + line('const settingRow') + said + """const opts = [{id: 'a', name: '每天'}];
console.log(JSON.stringify([said(dropdown('repeat', 'a', opts, '', '重複')), said(settingRow('深淺 $& 色<em>✓</em>', '', dropdown('look', 'a', opts))), said(settingRow('備用 AI 1', '', dropdown('m', 'a', opts, '', '備用模型')))]));""")
        self.assertEqual(out, ['重複：每天', '深淺 $& 色✓：每天', '備用模型：每天'])

    def test_every_menu_outside_a_settings_row_has_a_field(self):
        self.assertRegex(line('const USAGE_VIEWS'), r'顯示方式：')  # its choices carry the name themselves
        bare = [m for m in re.findall(r"<div class=\"(?:field|act-filter|overview-\w+|effort-pick|team-model)[^`]*?\$\{(dropdown\([^`]*?\))\}<", ALL) if not re.search(r"(?:, '[^']+'|, label)\)$", m)]
        self.assertEqual(bare, [])

    def test_a_schedule_switch_names_its_schedule(self):
        self.assertIn("'啟用排程：' + scheduleTitle(x)", function('schedulesPage'))

    def test_the_name_read_out_contains_the_words_on_screen(self):
        self.assertRegex(function('sidebar'), r'class="workspace-btn"[^>]*aria-label="我的工作區[^"]*"')
        self.assertIn('<span class="user-avatar" aria-hidden="true">', function('sidebar'))  # the letter is no part of the name
        self.assertNotRegex(ALL, r'data-action="refresh-models" aria-label="(?![^"]*重新整理清單)')

    def test_waiting_badges_say_what_to_do(self):
        self.assertEqual(len(re.findall(r'<span class="approval-badge"', ALL)), len(re.findall(r'<span class="approval-badge" title="有動作等你核准', ALL)))

    def test_models_used_are_named_like_everywhere_else(self):
        stubs = "const providerShort = id => ({antigravity: 'Antigravity'})[id] || id, fmtN = String, fmtTok = String, usd = String, avatar = () => '', sparkline = () => '', loadingBlock = () => '', fmtDay = String;\n"
        out = run(stubs + optional('const usageModel') + function('botUsageSection') + """const state = {botUsage: {days: [], bots: [{name: 'A', models: {'antigravity · 預設模型': 3}, daily: {}, replies: 1, input: 1, output: 1, costUsd: null}]}};
const h = botUsageSection(); console.log(JSON.stringify([h.includes('Antigravity · 預設模型'), h.includes('antigravity · ')]));""")
        self.assertEqual(out, [True, False])

    def test_a_heading_shows_once_its_words_come(self):
        out = run("const state = {partials: {}};\n" + optional('const shownPart') + line('const partialFor') + """const at = t => { state.partials.m = t; return partialFor({id: 'm', status: 'running'}); };
console.log(JSON.stringify([at('前言\\n##'), at('###'), at('前言\\n## '), at('前言\\n## 標'), at('C#'), at('#1 號')]));""")
        self.assertEqual(out, ['前言\n', '', '前言\n', '前言\n## 標', 'C#', '#1 號'])

    def test_an_answered_question_stays_under_its_reply(self):
        self.assertIn('${answeredQuestions(m)}', ALL)
        out = run("const state = {jobDetails: {j: {messageId: 'm', questions: [{id: 'q', status: 'answered', question: '哪一版？', answer: '<乙版>'}, {id: 'r', status: 'pending', question: '還有？'}]}}};\n" + function('answeredQuestions') +
                  "const h = answeredQuestions({id: 'm', role: 'assistant'}); console.log(JSON.stringify([h.includes('哪一版？'), h.includes('你回答：&lt;乙版&gt;'), h.includes('還有？'), /<(button|input|form)/.test(h), answeredQuestions({id: 'n', role: 'assistant'})]));")
        self.assertEqual(out, [True, True, False, False, ''])

    def test_a_wrong_number_of_members_is_said_in_the_form(self):
        code = "const state = {data: {settings: {}, bots: Array.from({length: 12}, (_, i) => ({id: 'b' + i, provider: 'p' + i}))}}, botFamily = b => b.provider, providerShort = String, splitNoHost = () => '', checkHint = () => '';\n" + function('groupFormNote') + """
let picked = []; class FormData { getAll() { return picked; } }
const parts = {}, form = {dataset: {}, elements: {mode: {value: 'free'}, hostId: {value: ''}, checkMode: {value: 'auto'}}, querySelector: s => parts[s] = parts[s] || {hidden: true}};
const at = (n, saving) => { picked = state.data.bots.slice(0, n).map(b => b.id); const ok = groupFormNote(form, saving); return [ok, parts['[data-group-problem]'].textContent, parts['[data-member-count]']?.textContent]; };
console.log(JSON.stringify([at(1), at(1, true), at(2), at(11)]));"""
        opened, short, right, many = run(code)
        self.assertEqual(opened, [True, '', '已選 1 位'])  # just opened: nothing to complain about yet
        self.assertFalse(short[0]); self.assertIn('目前選了 1 位', short[1])
        self.assertEqual(right, [True, '', '已選 2 位'])
        self.assertFalse(many[0]); self.assertIn('最多 10 位', many[1])


class Looks(unittest.TestCase):
    def rule(self, selector): return re.search(r'(?m)^%s\s*\{([^}]*)\}' % re.escape(selector), CSS).group(1)

    def test_small_words_can_be_read(self):
        for sel in ('.pill.ok', '.dir-status.ok', '.login-flow.done'):
            body = self.rule(sel); self.assertGreaterEqual(contrast(re.search(r'[^-]color: (#\w{6})', body).group(1), re.search(r'background: (#\w{6})', body).group(1)), 4.5, sel)
        self.assertRegex(self.rule('.know-meta small'), r'color: var\(--muted\)')
        chosen = re.search(r'\.side-row\.active \.side-preview[^{]*\{ color: #(\w{3});', CSS); self.assertTrue(chosen)
        for back in ('#e9e9e9', '#eaeaea', '#dbe8f7'): self.assertGreaterEqual(contrast('#' + ''.join(c * 2 for c in chosen.group(1)), back), 4.5)

    def test_a_page_title_is_never_broken_into_lines(self):
        self.assertRegex(self.rule('.page-top h1'), r'flex: none; white-space: nowrap'); self.assertRegex(self.rule('.page-top'), r'flex-wrap: wrap')

    def test_a_low_window_scrolls_the_whole_sidebar(self):
        low = CSS[CSS.index('@media (max-width: 699px) and (max-height: 520px)'):]
        self.assertRegex(low, r'\.sidebar \{ overflow-y: auto; \}'); self.assertRegex(low, r'\.side-scroll \{ flex: none; overflow: visible; \}')

    def test_a_picture_leaves_room_for_its_buttons(self):
        self.assertRegex(CSS, r'\.image-view img \{[^}]*max-height: min\(75vh, calc\(100vh - 260px\)\)')


if __name__ == '__main__':
    unittest.main()
