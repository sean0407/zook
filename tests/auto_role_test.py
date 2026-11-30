# -*- coding: utf-8 -*-
"""自動配 looks at what a Bot is for when it is made (#359: once, never per message)."""
import importlib.util, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
TEAM = ['香氛產品研發', '香氛法規品質', '香氛品牌設計', '香氛行銷成長', '香氛通路銷售', '香氛營運財務']


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_auto_role', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


class AutoRoleTest(unittest.TestCase):
    def setUp(self):
        self.m = load(); self.temp = tempfile.TemporaryDirectory()
        self.store = self.m.Store(Path(self.temp.name) / 'data')
        self.store.data['autoStatus'] = {p: dict(signedIn=True, billed=False, checkedAt=__import__('time').time(), signIn=self.m.auth_fingerprint(p)) for p in ('codex', 'claude', 'grok')}
        self.patches = [mock.patch.object(self.m, 'find_cli', return_value='/bin/true'), mock.patch.object(self.m, 'ability_on', return_value=True)]
        for p in self.patches: p.start()

    def tearDown(self):
        for p in self.patches: p.stop()
        self.temp.cleanup()

    def match(self, **bot):
        bot = dict(bot, provider='auto')
        self.m.auto_on_create(self.store, bot)
        return bot['provider']

    def test_role_is_read_from_the_name_then_the_persona(self):
        role = self.m.auto_role
        self.assertEqual([role(dict(name=n)) for n in TEAM], ['analysis', 'analysis', None, None, None, 'analysis'])
        self.assertEqual(role(dict(name='工程師')), 'code'); self.assertEqual(role(dict(name='Backend Engineer')), 'code')
        self.assertIsNone(role(dict(name='工作助理', persona='', instructions='')))
        self.assertEqual(role(dict(name='小美', persona='你是公司的財務長。')), 'analysis')
        shared = '這是香氛體香膏事業團隊的一員。將已知事實、推測與待驗證項目分開，涉及法規與品質的內容要標註來源，並提出策略與規劃。'
        self.assertEqual(role(dict(name='香氛品牌設計', persona='負責品牌視覺', instructions=shared)), None)  # a text the whole team shares does not make everyone an analyst
        self.assertIsNone(role(dict(name='apiary keeper')))  # a word that merely contains "api" is not a coding role

    def test_a_new_bot_is_matched_by_its_role(self):
        self.assertEqual(self.match(name='香氛品牌設計'), 'claude')  # general work: the quick order
        self.assertEqual(self.match(name='香氛法規品質'), 'claude')
        self.assertEqual(self.match(name='工程師'), 'codex')
        self.assertEqual(self.match(name='助理', instructions='幫我修 python 的 bug'), 'codex')

    def test_group_size(self):
        self.assertEqual((self.m.GROUP_MIN_BOTS, self.m.GROUP_MAX_BOTS), (2, 10))


if __name__ == '__main__':
    unittest.main()
