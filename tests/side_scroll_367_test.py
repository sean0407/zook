# -*- coding: utf-8 -*-
"""#367: clicking a Bot (or a group) in the sidebar must not make the list jump.
- Every render builds the sidebar anew; the list keeps the place it was scrolled to, so the Bot just clicked stays where it was.
- Opening a Bot or one of its conversations changes nothing the sidebar is ordered by: the Bots keep their order and the
  conversation keeps its time."""
import importlib.util, json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'frontend/js'
spec = importlib.util.spec_from_file_location('zook_side_367', ROOT / 'backend/server.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)


def run_node(code):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / 'h.js'; f.write_text(code, encoding='utf-8')
        out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
    if out.returncode != 0: raise AssertionError(out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])


KEEP = r"""
let side = {scrollTop: 400};
const document = {querySelector: s => s === '.side-scroll' ? side : null};
__CODE__
const restore = sideScrollKeep();
side = {scrollTop: 0};  // the page drew a new sidebar
restore();
const kept = side.scrollTop;
side = {scrollTop: 0};
const top = sideScrollKeep(); side = {scrollTop: 0}; top();
console.log(JSON.stringify({kept, top: side.scrollTop}));
"""


class SideScrollTest(unittest.TestCase):
    @unittest.skipUnless(NODE, 'needs node')
    def test_sidebar_keeps_its_place_when_drawn_again(self):
        path = JS / '34f-sidescroll.js'
        self.assertTrue(path.exists(), 'sideScrollKeep is missing')
        out = run_node(KEEP.replace('__CODE__', path.read_text(encoding='utf-8')))
        self.assertEqual(out, {'kept': 400, 'top': 0})

    def test_render_keeps_the_sidebar_place(self):
        src = (JS / '20-models.js').read_text(encoding='utf-8')
        body = src[src.index('function render(keepScroll'):]
        body = body[:body.index('\n  }\n')]
        keep, draw = body.find('sideScrollKeep()'), body.find('app.innerHTML')
        self.assertTrue(0 <= keep < draw, 'render must note the sidebar place before drawing')
        self.assertRegex(body[draw:], r'\bkeepSide\(\)')

    def test_opening_a_bot_or_conversation_keeps_the_order(self):
        with tempfile.TemporaryDirectory() as d:
            store = m.Store(Path(d)); bots = store.data['bots']
            for b in bots: m.ensure_chats(b)
            b = bots[-1]
            b['chats'].append(dict(id='c2', title='舊對話', createdAt='2026-11-01T00:00:00', updatedAt='2026-11-01T00:00:00', messages=[dict(role='user', content='hi')]))
            order, times = [x['id'] for x in bots], {c['id']: c.get('updatedAt') for c in b['chats']}
            m.open_chat(b, 'c2')
            self.assertEqual([x['id'] for x in store.data['bots']], order)
            self.assertEqual({c['id']: c.get('updatedAt') for c in b['chats']}, times)


if __name__ == '__main__':
    unittest.main()
