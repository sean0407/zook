# -*- coding: utf-8 -*-
"""全部停止 (frontend): a sidebar button shown only while something runs, an in-app question, POST stop-all, and Cmd+. .

Static checks on the page's files; the behaviour of the counting and the wording runs in node when this Mac has it.
"""
import json, os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = {p.name: p.read_text(encoding='utf-8') for p in (ROOT / 'frontend/js').glob('*.js')}
CSS = (ROOT / 'frontend/style.css').read_text(encoding='utf-8')
SRC = JS['37e-stopall.js']
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)


class Static(unittest.TestCase):
    def test_file_is_joined_in_name_order_after_progress(self):
        names = sorted(JS)  # handler.py joins the files in name order
        self.assertLess(names.index('37b-progress.js'), names.index('37e-stopall.js'))
        self.assertLess(names.index('37e-stopall.js'), names.index('40-actions.js'))

    def test_posts_to_stop_all_after_an_in_app_question(self):
        self.assertIn("post('stop-all')", SRC)
        self.assertIn('await ask(', SRC)
        self.assertNotIn('confirm(', SRC.replace('stopAllAsk', ''))
        self.assertIn('stopSaid(r, r.text', SRC); self.assertIn('toast(r.unsaved', SRC)
        self.assertIn('await refresh()', SRC)

    def test_button_is_in_the_sidebar_and_only_when_something_runs(self):
        self.assertIn('${stopAllBar()}', JS['10-chat.js'])
        self.assertIn('data-stop-all', SRC)
        self.assertIn('全部停止', SRC)
        self.assertIn('.stop-all-btn', CSS)

    def test_shortcut_is_cmd_period_and_needs_something_running(self):
        self.assertRegex(SRC, r"e\.key !== '\.' \|\| !e\.metaKey")
        self.assertIn('state.modal', SRC)
        self.assertIn('#ask-root', SRC)

    def test_files_stay_under_the_limit(self):
        for name in ('37e-stopall.js', '10-chat.js'):
            self.assertLessEqual(len(JS[name].splitlines()), 1000, name)


@unittest.skipUnless(NODE, 'needs node to run the page code')
class Behaviour(unittest.TestCase):
    def run_js(self, state, extra=''):
        head = SRC[:SRC.index('  let stopAllAsking')]
        code = 'const state = %s;\n%s\n%s' % (json.dumps(state), head, extra)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'h.js'; f.write_text(code, encoding='utf-8')
            out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
        if out.returncode: raise AssertionError(out.stderr)
        return json.loads(out.stdout)

    def test_a_reply_left_in_a_group_that_ended_is_counted(self):
        st = dict(data=dict(jobs=[dict(status='running', groupId='idle'), dict(status='running', groupId='gone'), dict(status='running', groupId='g')],
                            groups=[dict(id='idle', status='idle'), dict(id='g', status='running')]))
        self.assertEqual(self.run_js(st, 'console.log(JSON.stringify(stopAllCounts()));'), dict(replies=2, groups=1))

    def test_counts_and_wording(self):
        st = dict(data=dict(jobs=[dict(status='running'), dict(status='running'), dict(status='running', groupId='g'), dict(status='done')],
                            groups=[dict(id='g', status='running'), dict(id='h', status='idle')]))
        got = self.run_js(st, 'console.log(JSON.stringify([stopAllCounts(), stopAllText(stopAllCounts())]));')
        self.assertEqual(got, [dict(replies=2, groups=1), '2 則回覆與 1 個群組討論'])

    def test_nothing_running_shows_no_button(self):
        st = dict(data=dict(jobs=[dict(status='done')], groups=[dict(status='idle')]))
        self.assertEqual(self.run_js(st, 'console.log(JSON.stringify(stopAllBar()));'), '')


if __name__ == '__main__':
    unittest.main()
