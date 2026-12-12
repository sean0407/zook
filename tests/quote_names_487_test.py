# -*- coding: utf-8 -*-
"""queue #487: a file in Zook's folders whose name has a quote (報"價.xlsx, 報'價.xlsx) shows its whole name, not the part
before the quote. The name is still escaped where it is shown. A quote that opened the path still ends it ("/tmp/a.txt"),
and a place outside Zook's folders, the user's own words and a code block are as before.
"""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = {p.name: p.read_text(encoding='utf-8') for p in (ROOT / 'frontend/js').glob('*.js')}
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)
G = '/Users/x/Library/Application Support/swarmr/group-files/g1/'


def block(name, start, end):
    src = JS[name]; a = src.index(start); return src[a:src.index(end, a)]


@unittest.skipUnless(NODE, 'needs node to run the page code')
class QuoteInName(unittest.TestCase):
    def run_js(self, texts, said=()):
        code = '\n'.join([
            block('10-chat.js', 'const esc =', '  // Minimal Markdown'), JS['35b-paths.js'],
            'const said = %s;' % json.dumps([dict(role='user', content=x) for x in said], ensure_ascii=False),
            'console.log(JSON.stringify(%s.map(t => { const s = hidePrivatePaths(t, said); const m = /\\]\\((<[^>]*>)\\)/.exec(s);'
            ' return [s, m ? mdLinkOpen(m[1]) : null]; })));' % json.dumps(texts, ensure_ascii=False),
        ])
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'q.js'; f.write_text(code, encoding='utf-8')
            out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
        if out.returncode: raise AssertionError(out.stderr)
        return json.loads(out.stdout)

    def test_the_whole_name_shows(self):
        got = self.run_js(['已存到 %s報"價.xlsx，請查看。' % G, "暫存在 /private/tmp/t1/報'價.xlsx", '```\ncp /private/tmp/t1/報"價.xlsx .\n```'])
        self.assertEqual(got[0][0], '已存到 [報"價.xlsx](<%s報"價.xlsx>)（群組檔案），請查看。' % G)
        self.assertEqual(got[1][0], "暫存在 [報'價.xlsx](</private/tmp/t1/報'價.xlsx>)")
        self.assertIn('data-path="%s報&quot;價.xlsx"' % G, got[0][1])  # escaped where it is shown
        self.assertEqual(got[2][0], '```\ncp 報"價.xlsx .\n```')  # in a code block: just the whole name
        self.assertIn('data-path="/tmp/t1/報&#39;價.xlsx"'.replace('/tmp', '/private/tmp'), got[1][1])

    def test_what_was_not_changed_stays(self):
        got = self.run_js([
            '檔案在 "/private/tmp/t1/a.txt"，' + "也在 '/private/tmp/t1/b.txt'。",  # a quote that opened the path ends it
            '看 /Users/x/Desktop/報"價.xlsx',  # outside Zook's folders
            '請看 /private/tmp/mine/報"價.xlsx',  # the user named this place
            '```\nopen "/Users/x/Desktop/報"價.xlsx"\n```',  # a code block outside Zook's folders
            '已存 /private/tmp/t1/a.txt"已完成',  # a closing quote after a name is not part of it
        ], said=['我放在 "/private/tmp/mine"，請看'])
        self.assertEqual(got[0][0], '檔案在 "[a.txt](</private/tmp/t1/a.txt>)"，' + "也在 '[b.txt](</private/tmp/t1/b.txt>)'。")
        self.assertEqual(got[1][0], '看 /Users/x/Desktop/報"價.xlsx')
        self.assertEqual(got[2][0], '請看 /private/tmp/mine/報"價.xlsx')
        self.assertEqual(got[3][0], '```\nopen "/Users/x/Desktop/報"價.xlsx"\n```')
        self.assertEqual(got[4][0], '已存 [a.txt](</private/tmp/t1/a.txt>)"已完成')


if __name__ == '__main__': unittest.main()
