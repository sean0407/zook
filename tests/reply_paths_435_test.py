# -*- coding: utf-8 -*-
"""queue #435: a reply's one-line preview in the sidebar (a Bot's and a group's) shows a file's name, not where Zook keeps it
(…/workspaces/<id>/chat-files/<id>/報價單.xlsx, a file:// link). Same rule as the reply itself (hidePrivatePaths, #57①; a
group's hideInnerPaths, #7). Only what is shown changes; the saved words stay. A place outside Zook's folders stays as written.
"""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = {p.name: p.read_text(encoding='utf-8') for p in (ROOT / 'frontend/js').glob('*.js')}
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)
W = '/Users/x/Library/Application Support/swarmr/workspaces/' + 'a' * 32 + '/chat-files/' + 'c' * 32 + '/報價單.xlsx'


def block(name, start, end):
    src = JS[name]; a = src.index(start); return src[a:src.index(end, a)]


@unittest.skipUnless(NODE, 'needs node to run the page code')
class SidebarPreview(unittest.TestCase):
    def previews(self, bot_messages, group_messages):
        code = '\n'.join([
            block('10-chat.js', 'const esc =', 'const icons ='), JS['35b-paths.js'],
            block('10-chat.js', '  const plainPreview', '  function matches'),
            block('10-chat.js', '  function groupPreview', '  function groupsBlock'),
            block('10-chat.js', '  const hideInnerPaths', '\n'),
            'const state = {data: {bots: [{id: "b1", name: "設計師"}]}};',
            'const b = {messages: %s}, g = {messages: %s};' % (json.dumps(bot_messages, ensure_ascii=False), json.dumps(group_messages, ensure_ascii=False)),
            'const saved = JSON.stringify([b, g]);',
            'console.log(JSON.stringify({bot: messagePreview(b), group: groupPreview(g), same: saved === JSON.stringify([b, g])}));',
        ])
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'p.js'; f.write_text(code, encoding='utf-8')
            out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
        if out.returncode: raise AssertionError(out.stderr)
        return json.loads(out.stdout)

    def test_inner_paths_become_names(self):
        link = 'file://' + W.replace(' ', '%20')
        got = self.previews([dict(role='user', content='做 Excel'), dict(role='assistant', content='已建立 Excel：%s\n\n[報價單.xlsx](%s)' % (W, link))],
                            [dict(role='assistant', botId='b1', content='做好了：`%s`' % W)])
        self.assertEqual(got['bot'], '已建立 Excel：報價單.xlsx')
        self.assertEqual(got['group'], '設計師：做好了：報價單.xlsx（群組檔案）')
        self.assertTrue(got['same'])  # the saved words are not changed

    def test_a_bare_file_link_and_other_places(self):
        got = self.previews([dict(role='assistant', content='file://' + W.replace(' ', '%20'))],
                            [dict(role='assistant', botId='b1', content='看 /Users/x/Desktop/報告.pdf')])
        self.assertEqual(got['bot'], '報價單.xlsx')
        self.assertEqual(got['group'], '設計師：看 /Users/x/Desktop/報告.pdf')  # outside Zook's folders: as written

    def test_the_users_own_words_stay(self):
        got = self.previews([dict(role='user', content='請看 %s' % W)], [dict(role='user', content='請看 %s' % W)])
        self.assertEqual(got['bot'], '請看 ' + W[:56] + '…')
        self.assertEqual(got['group'], '我：請看 ' + W)

    def test_a_name_is_escaped_where_it_is_shown(self):
        src = JS['10-chat.js']
        self.assertIn('<span class="side-preview">${esc(messagePreview(b))}</span>', src)
        self.assertIn('<span class="side-preview">${esc(groupPreview(g))}</span>', src)

    def test_a_members_turn_in_the_group_shows_names_too(self):
        self.assertIn('markdown(hidePrivatePaths(hideInnerPaths(m.content), g.messages))', JS['35-groups.js'])  # 成員的過程


if __name__ == '__main__': unittest.main()
