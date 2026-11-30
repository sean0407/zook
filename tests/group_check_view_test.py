# -*- coding: utf-8 -*-
"""Group replies in the window: one card per file name, Office lock files never get a card, and an older full refresh is asked
again (#379: 請其他成員查核 is gone with its button)."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def frontend(): return ''.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'frontend/js').glob('*.js')))


class CheckView(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.js = frontend()

    def test_one_card_per_file_name_in_a_group_reply(self):
        self.assertIn(".filter((f, i, all) => all.findIndex(x => x.name === f.name) === i)", self.js)

    def test_older_full_refresh_is_asked_again(self):
        self.assertIn("if (loads !== state.loads) data = await api('state');", self.js)

    def test_lock_files_get_no_card(self):
        self.assertIn(r"!/^(~\$|\.~lock\.)/.test(f.name)", self.js); self.assertIn(r"/[\w.\-$]/.test(before)", self.js)


if __name__ == '__main__': unittest.main()
