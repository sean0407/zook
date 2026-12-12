# -*- coding: utf-8 -*-
"""#456: ① the schedule page follows what happens to schedules while it is open (run, failed, paused), as the chat does;
② a schedule whose Bot or group is gone opens with 「（已刪除的 Bot）」 as its target, never 管理員, and is not saved until one is chosen."""
import json, re, shutil, subprocess, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = {p.name: p.read_text(encoding='utf-8') for p in (ROOT / 'frontend/js').glob('*.js')}


def snippet(name, pattern):
    found = re.search(pattern, JS[name], re.S)
    if not found: raise AssertionError('not found in %s: %s' % (name, pattern))
    return found.group(0)


def run_js(code):
    out = subprocess.run(['node', '-e', code], capture_output=True, text=True, timeout=30)
    if out.returncode: raise AssertionError(out.stderr)
    return json.loads(out.stdout)


@unittest.skipUnless(shutil.which('node'), 'needs node')
class SchedulePage(unittest.TestCase):
    def follows(self, page):
        code = '\n'.join([
            "const document = {querySelector: () => null}; let applied = 0; const applyState = d => { applied++; state.data = d; }; const startPollers = () => {};",
            "const item = on => ({id: 's', botId: 'b', on, lastStatus: on ? '' : 'failed'});",
            "const state = {page: %s, loads: 1, data: {rev: 1, bots: [{id: 'b'}], groups: [], jobs: [], schedules: [item(true)]}};" % json.dumps(page),
            "const api = async () => ({rev: 2, bots: [{id: 'b'}], groups: [], jobs: [], schedules: [item(false)]});",
            snippet('30-pages.js', r'  const syncKey = .*?\n'), snippet('30-pages.js', r'async function syncFromElsewhere\(\).*?\n  }\n'),
            "syncFromElsewhere().then(() => console.log(JSON.stringify(applied)));"])
        return run_js(code)

    def test_the_schedule_page_follows_a_schedule_paused_meanwhile(self):  # ①
        self.assertEqual(self.follows('schedules'), 1)
        self.assertEqual(self.follows('chat'), 1)
        self.assertEqual(self.follows('settings'), 0)  # pages with forms of their own are left alone

    def form(self, item):
        code = '\n'.join([
            "const esc = s => String(s); const toast = () => {}; const dayLabel = d => d; const REPEATS = [['daily', '每天']]; const TRIGGER_OPTIONS = [{id: 'time', name: '時間'}];",
            "const avatarStack = () => ''; const settingRow = () => ''; const toggle = () => ''; const scheduleTargetWarn = () => {}; let html = '';",
            "const modal = (t, h) => { html = h; }; const $ = () => ({dataset: {}});",
            "const state = {page: 'schedules', data: {bots: [{id: 'admin', name: '管理員'}, {id: 'b', name: '小幫手'}], groups: [{id: 'g', name: '小組', botIds: []}]}};",
            snippet('20-models.js', r'  function dropdown\(.*?\n  }\n'), snippet('30-pages.js', r'  const scheduleTargets = .*?\n'),
            snippet('30-pages.js', r'  function scheduleModal\(.*?\n  }\n'),
            "scheduleModal(%s); const v = html.match(/name=\"target\" value=\"([^\"]*)\"/)[1], label = html.match(/name=\"target\".*?dd-label\">([^<]*)</)[1];" % json.dumps(item),
            "console.log(JSON.stringify([v, label]));"])
        return run_js(code)

    def test_a_target_that_is_gone_is_shown_as_gone_and_must_be_chosen(self):  # ②
        self.assertEqual(self.form(dict(id='s', botId='gone', content='x', time='09:00')), ['', '（已刪除的 Bot）'])
        self.assertEqual(self.form(dict(id='s', groupId='gone', content='x', time='09:00')), ['', '（已刪除的群組）'])
        self.assertEqual(self.form(dict(id='s', botId='b', content='x', time='09:00')), ['bot:b', '小幫手'])
        self.assertEqual(self.form(dict(id='s', groupId='g', content='x', time='09:00')), ['group:g', '小組'])
        save = snippet('50-forms.js', r"form.id === 'schedule-form'.*?toast\(")
        self.assertIn("!targetId ? '請選擇對象。'", save)  # nothing chosen: said under the form, nothing sent


if __name__ == '__main__':
    unittest.main()
