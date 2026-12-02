# -*- coding: utf-8 -*-
"""工作節奏: a running reply's bubble says a fixed opening line first, then what the CLI really reports (progress.now / step)."""
import json, os, shutil, subprocess, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JSDIR = ROOT / 'frontend/js'
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)
SRC = (JSDIR / '37f-rhythm.js').read_text(encoding='utf-8') if (JSDIR / '37f-rhythm.js').exists() else ''


class Static(unittest.TestCase):
    def test_file_exists_and_loads_before_use(self):
        self.assertTrue((JSDIR / '37f-rhythm.js').exists())
        self.assertIn('function runningWords(', SRC)

    def test_bubbles_use_it(self):
        chat = (JSDIR / '10-chat.js').read_text(encoding='utf-8'); stream = (JSDIR / '37-stream.js').read_text(encoding='utf-8')
        self.assertEqual(chat.count('runningWords(m)'), 2)
        self.assertIn('runningWords(', stream)
        for text in (chat, stream): self.assertNotIn('正在思考…', text)

    def test_no_new_timer(self):
        self.assertNotIn('setInterval', SRC); self.assertNotIn('setTimeout', SRC)


@unittest.skipUnless(NODE, 'needs node to run the page code')
class Words(unittest.TestCase):
    def run_js(self, cases):
        code = "const state = {jobDetails: {}};\n" + SRC + "\nconsole.log(JSON.stringify(%s));" % cases
        out = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_words(self):
        job = lambda **p: "{j: {id: 'j', messageId: 'm1', status: 'running', progress: %s}}" % json.dumps(p, ensure_ascii=False)
        got = self.run_js("[" + ", ".join([
            "runningWords({id: 'm1'}, %s)" % job(read=0),
            "runningWords({id: 'm1'}, %s)" % job(now='讀取檔案「a.py」', step='執行指令'),
            "runningWords({id: 'm1'}, %s)" % job(step='修改檔案「b.py」'),
            "runningWords({id: 'm1'}, {})",
            "runningWords({id: 'm2'}, %s)" % job(now='執行指令'),
            "runningWords({id: 'm1'}, {j: {messageId: 'm1', status: 'completed', progress: {now: '執行指令'}}})",
            "runningWords({id: 'm1'})",
        ]) + "]")
        self.assertEqual(got[0], '收到，我先處理。')
        self.assertEqual(got[1], '正在讀取檔案「a.py」…')
        self.assertEqual(got[2], '剛剛：修改檔案「b.py」，繼續處理…')
        self.assertEqual(got[3], '收到，我先處理。')
        self.assertEqual(got[4], '收到，我先處理。')
        self.assertEqual(got[5], '收到，我先處理。')
        self.assertEqual(got[6], '收到，我先處理。')


if __name__ == '__main__': unittest.main()
