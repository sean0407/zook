# -*- coding: utf-8 -*-
"""精簡 (user 2026-11-27): #361 no 常用 at the top of the sidebar, every page still in 我的工作區; #362 no 設定包 (.zookpack)
export or import; #363 the connectors page starts with 已連接, the catalog and 自己新增 come after it."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ''.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'frontend/js').glob('*.js')))
CSS = (ROOT / 'frontend/style.css').read_text(encoding='utf-8')
HTML = (ROOT / 'frontend/index.html').read_text(encoding='utf-8')
BACKEND = ''.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'backend/zook').glob('*.py')))


def body(name):
    m = re.search(r'\n  (?:async )?function ' + re.escape(name) + r'\(.*?(?=\n  (?:async )?function |\n  const |\n  document\.addEventListener)', JS, re.S)
    if not m: raise AssertionError('no function ' + name)
    return m.group(0)


class NoQuickNav(unittest.TestCase):
    def test_sidebar_has_no_quick_section(self):
        for gone in ('sideNav', 'SIDE_NAV', '__nav', 'side-nav', '常用功能', '<span>常用</span>'): self.assertNotIn(gone, JS, gone)
        for gone in ('.side-nav', '.nav-row', '.nav-ico'): self.assertNotIn(gone, CSS, gone)

    def test_every_page_is_still_in_my_workspace(self):
        menu = re.search(r"state\.launcher\?`<div class=\"popup\">\$\{\[(.*?)\]\.map", body('sidebar'), re.S).group(1)
        for page, name in (('usage', '各模型使用量'), ('schedules', '排程'), ('knowledge', '知識庫'), ('skills', 'Skills 與連接器'), ('help', '說明')):
            self.assertIn("'%s'" % page, menu, page); self.assertIn(name, menu, name)

    def test_start_card_points_at_where_help_now_is(self):
        self.assertNotIn('在左邊「說明」', JS)
        self.assertIn('我的工作區', body('startCard'))


class NoSettingsPack(unittest.TestCase):
    def test_no_buttons_words_or_route(self):
        for gone in ('pack-export', 'pack-import', '設定包', 'zookpack'):
            self.assertNotIn(gone, JS + HTML, gone)
        for gone in ("'/api/pack'", 'def pack_export', 'def pack_import', 'PACK_BYTES', '設定包'):
            self.assertNotIn(gone, BACKEND, gone)

    def test_skill_import_from_other_tools_is_kept(self):
        for kept in ('def skill_files', 'def skill_title', 'def skill_folder'): self.assertIn(kept, BACKEND, kept)
        self.assertIn('data-action="skills-import"', JS)


class ConnectedFirst(unittest.TestCase):
    def test_connected_before_catalog_and_adding_by_hand(self):
        page = body('directoryPage')
        groups, catalog, advanced = page.index('${groups.length ? groups.map'), page.index('catalogSections(q)'), page.index('mcpAdvanced()')
        self.assertLess(groups, catalog); self.assertLess(catalog, advanced)
        self.assertIn('MCP_SOURCE_NAMES.zook, SOURCE_NAMES.builtin', page)  # 已連接 is the first section


if __name__ == '__main__':
    unittest.main()
