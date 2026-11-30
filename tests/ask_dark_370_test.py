# -*- coding: utf-8 -*-
"""#370 (user decision 2026-11-30, replaces #297's question) 取消, × and Esc close every form window (新增 Bot, 編輯 Bot, 新增帳號,
群組…) at once and drop what was typed: no 「要放棄修改嗎？」. A click outside a form window does nothing, so a stray click cannot lose it.
Also: in the dark look, ask()'s questions (刪除…) sat at the page's foot with their buttons cut off. The dark look filters every
child of <body>, which makes it the box its fixed children sit in, and #ask-root was an empty div there. It now covers the window."""
import re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / 'frontend/style.css').read_text(encoding='utf-8')
JS = ROOT / 'frontend/js'


def source(name): return (JS / name).read_text(encoding='utf-8')


def case(text, action):
    start = text.index("case '%s':" % action)
    nxt = text.find('\n        case ', start + 1)
    return text[start:nxt if nxt > 0 else None]


def rule(selector):
    return ' '.join(m.group(1) for m in re.finditer(r'(?:^|\})\s*' + re.escape(selector) + r'\s*\{([^}]*)\}', CSS, re.M))


class CloseAtOnce(unittest.TestCase):
    def test_no_discard_question_anywhere(self):
        for f in JS.glob('*.js'):
            self.assertNotIn('要放棄修改嗎', f.read_text(encoding='utf-8'), f.name)

    def test_close_drops_and_closes(self):
        unsaved = source('21b-unsaved.js')
        body = unsaved[unsaved.index('function requestCloseModal('):]
        body = body[:body.index('\n  }') + 4]
        self.assertIn('closeModal()', body); self.assertNotIn('await', body); self.assertNotIn('ask(', body)
        self.assertIn('dropModalDrafts()', body)  # a new Bot's or knowledge item's draft goes with the window
        self.assertIn("removeItem('swarmr-new-bot-draft')", unsaved); self.assertIn("removeItem('swarmr-know-draft')", unsaved)
        leave = unsaved[unsaved.index('async function leaveModalForm('):]
        self.assertNotIn('requestCloseModal', leave[:leave.index('\n  }')])

    def test_esc_x_cancel_and_outside(self):
        actions = source('40-actions.js')
        self.assertIn('requestCloseModal()', case(actions, 'close-modal'))  # × and 取消
        self.assertRegex(source('50-forms.js'), r"e\.key === 'Escape' && state\.modal\) \{\s*requestCloseModal\(\)")
        outside = case(actions, 'overlay')
        self.assertIn("!modalRoot.querySelector('form')", outside); self.assertNotIn('requestCloseModal', outside)

    def test_nothing_left_of_the_change_tracking(self):
        for f in JS.glob('*.js'):
            text = f.read_text(encoding='utf-8')
            for name in ('modalEditsReset', 'modalDirty', 'modalEdit.'):
                self.assertNotIn(name, text, f.name)


class AskAboveEverything(unittest.TestCase):
    def test_ask_root_covers_the_window(self):
        self.assertIn('html.dark body > * { filter:', CSS)  # the cause is still there
        r = rule('#ask-root')
        self.assertRegex(r, r'position\s*:\s*fixed'); self.assertRegex(r, r'inset\s*:\s*0'); self.assertRegex(r, r'z-index\s*:\s*105')
        self.assertRegex(rule('#ask-root > *'), r'pointer-events\s*:\s*auto')
        self.assertIn("root.id = 'ask-root'", source('21-ask.js'))


if __name__ == '__main__':
    unittest.main()
