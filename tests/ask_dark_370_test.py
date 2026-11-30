# -*- coding: utf-8 -*-
"""#370 「要放棄修改嗎？」 (and every other question from ask()) sat at the foot of the page with no buttons in the dark look.
The dark look puts a filter on every child of <body> (html.dark body > *), and a filter makes that element the box its fixed
children are placed in. ask() hangs its overlay on #ask-root, a plain div with no size at the end of <body>, so the overlay's
inset:0 meant "the size of an empty div at the page's foot" instead of the window. #ask-root now covers the window itself,
like #modal-root, so the question is in the middle on top, with 繼續編輯 and 放棄修改 showing."""
import re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / 'frontend/style.css').read_text(encoding='utf-8')
JS = ROOT / 'frontend/js'


def rule(selector):
    found = [m.group(1) for m in re.finditer(r'(?:^|\})\s*' + re.escape(selector) + r'\s*\{([^}]*)\}', CSS, re.M)]
    return ' '.join(found)


class AskAboveEverything(unittest.TestCase):
    def test_dark_look_filters_body_children(self):
        # the cause: still true, so the holder must cover the window itself
        self.assertIn('html.dark body > * { filter:', CSS)

    def test_ask_root_covers_the_window(self):
        r = rule('#ask-root')
        self.assertRegex(r, r'position\s*:\s*fixed')
        self.assertRegex(r, r'inset\s*:\s*0')
        self.assertRegex(r, r'z-index\s*:\s*105')
        self.assertRegex(rule('#ask-root > *'), r'pointer-events\s*:\s*auto')

    def test_ask_hangs_on_ask_root_with_both_buttons(self):
        ask = (JS / '21-ask.js').read_text(encoding='utf-8')
        self.assertIn("root.id = 'ask-root'", ask)
        self.assertIn('data-ask="no"', ask); self.assertIn('data-ask="yes"', ask)
        self.assertIn('(danger ? no : yes).focus()', ask)  # Enter keeps editing
        unsaved = (JS / '21b-unsaved.js').read_text(encoding='utf-8')
        self.assertIn("keep: '繼續編輯'", unsaved)
        self.assertNotIn('danger: false', unsaved[unsaved.index('要放棄修改嗎'):][:200])


if __name__ == '__main__':
    unittest.main()
