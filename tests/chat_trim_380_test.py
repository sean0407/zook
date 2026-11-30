# -*- coding: utf-8 -*-
"""#380 對話畫面精簡 (功能盤點 #378): no rail of questions on the right, the side panel is only 產出, under a reply only that it
stopped or that a backup model answered, a short 更多選項, no offer to attach a typed path, and a member's work folded."""
import importlib.util, os, re, shutil, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
JS = ''.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'frontend/js').glob('*.js')))
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)


def body(name):
    m = re.search(r'\n  (?:async )?function ' + re.escape(name) + r'\(.*?(?=\n  (?:async )?function |\n  const |\n  document\.addEventListener)', JS, re.S)
    if not m: raise AssertionError('no function ' + name)
    return m.group(0)


class ChatTrim(unittest.TestCase):
    def test_no_rail_and_no_outline(self):
        self.assertNotIn('chat-rail', JS); self.assertNotIn('outline=1', JS)
        spec = importlib.util.spec_from_file_location('zook_trim_380', SERVER); m = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(m)
        self.assertNotIn('outline', m.page_list([dict(id='u', role='user', content='嗨')], {'outline': ['1']}))
        self.assertFalse(hasattr(m, 'upload_from_path'))  # 「要附上這個檔案嗎？」 is gone with its route

    def test_the_side_panel_is_only_outputs(self):
        panel = body('detail')
        self.assertIn('outputsPanel(b)', panel)
        for gone in ('data-id="persona"', 'data-id="activity"', 'data-id="database"', 'usageDock'): self.assertNotIn(gone, panel)
        self.assertNotIn('usageDock', JS)
        self.assertIn('data-action="chat-folder"', body('outputsPanel'))  # 打開資料夾 moved here from the header
        self.assertIn('<summary>進階：成員</summary>', body('groupDetail'))

    def test_header_and_menus(self):
        chat = body('chat')
        self.assertNotIn('data-action="chat-folder"', chat); self.assertNotIn('data-action="share"', chat)
        self.assertIn('data-action="share" data-id="${esc(c.id)}"', body('chatsModal'))  # 匯出 per conversation
        self.assertNotIn('startCard', body('emptyIntro'))
        menu = JS[JS.index("case 'composer-menu':"):JS.index('break;', JS.index("case 'composer-menu':"))]
        self.assertNotIn('new-note', menu); self.assertIn('<summary>進階</summary>', menu)
        self.assertNotIn('知識搜尋結果', JS); self.assertNotIn('id="slash-menu"', JS); self.assertNotIn('browsingCard', JS)

    @unittest.skipUnless(NODE, 'needs node to run the page code')
    def test_only_the_backup_model_note_is_kept(self):
        line = next(x for x in JS.splitlines() if 'const noteLine' in x)
        kept = next(x for x in JS.splitlines() if 'const KEPT_NOTE' in x)
        code = "const esc = s => String(s);\n" + kept + "\n" + line + """
console.log(JSON.stringify([
  noteLine({note: '這次改用 Claude（Codex 額度已用完）', effort: 'deep'}),
  noteLine({note: '原本：Gemini／這次：Codex', skipped: ['Supabase'], unseenLayout: true}),
  noteLine({note: '報表.xlsx：總計公式可能把小計重複加總'}),
  noteLine({status: 'cancelled'})]));"""
        out = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=20)
        got = __import__('json').loads(out.stdout)
        self.assertIn('這次改用 Claude', got[0]); self.assertNotIn('深入', got[0])
        self.assertEqual(got[1:3], ['', ''])
        self.assertIn('已停止回覆', got[3])


if __name__ == '__main__': unittest.main()
