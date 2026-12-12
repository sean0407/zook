# -*- coding: utf-8 -*-
"""#432: a Bot that read a Skill was not told where the Skill is, so it searched the whole disk for the Skill's scripts (and once
stopped at a 「金鑰或密碼」 card). zook_read_skill now starts with the Skill's own folder, and reading a script there asks nothing."""
import os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import runtime  # noqa: E402
import zook_gate as g  # noqa: E402


class SkillFolder(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.data = Path(os.path.realpath(self.temp.name)) / 'data'
        self.root = self.data / 'skills' / 'deck-reviewer'; (self.root / 'scripts').mkdir(parents=True)
        (self.root / 'SKILL.md').write_text('---\nname: Deck reviewer\n---\nRun scripts/read_deck.py first.')
        (self.root / 'scripts' / 'read_deck.py').write_text('print(1)')
        inventory = {'skills': [{'id': 'skill-zook:1', 'name': 'Deck reviewer'}], 'mcp': [],
                     '_private': {'skills': {'skill-zook:1': {'path': str(self.root / 'SKILL.md'), 'root': str(self.root), 'shared': False}}}}
        self.session = runtime.RuntimeSession(['skill-zook:1'], [], True, self.data / 'workspaces' / 'b1', lambda *a: True, lambda e: None, inventory)

    def tearDown(self):
        self.session.close(); self.temp.cleanup()

    def test_the_skill_says_where_its_folder_is(self):
        text = self.session.call('zook_read_skill', {'skill_id': 'skill-zook:1'})['content'][0]['text']
        first, rest = text.split('\n', 1)
        self.assertEqual(first, '這個 Skill 的資料夾：' + str(self.root))
        self.assertIn('Run scripts/read_deck.py first.', rest)
        self.assertEqual(text.count(str(self.data)), 1)  # only the Skill's own folder, nothing else of Zook's

    def test_reading_its_script_is_not_a_key_card(self):
        cwd, env = g._CWD[0], dict(os.environ)
        try:
            g._CWD[0] = str(self.data / 'workspaces' / 'b1'); os.environ['ZOOK_DATA_DIR'] = str(self.data)
            script = str(self.root / 'scripts' / 'read_deck.py')
            for command in ('cat "%s"' % script, 'python3 "%s"' % script, 'ls "%s"' % (self.root / 'scripts'), 'head -50 %s' % script):
                self.assertEqual([t for k, t in g.merged(g.command_boundaries(command)) if k == 'secret'], [], command)
        finally:
            g._CWD[0] = cwd; os.environ.clear(); os.environ.update(env)


if __name__ == '__main__':
    unittest.main()
