# -*- coding: utf-8 -*-
"""#433: a fact the user corrected (交貨日 4/18 → 5/2) stayed in memory as the old one, and once the conversation was compacted the
Bot answered from it. zook_remember can now replace the memory it corrects, named by the id the memory list shows before it."""
import importlib.util, os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'backend' / file)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


server = load('zook_replace_433_server', 'server.py')
runtime = load('zook_replace_433_runtime', 'runtime.py')


class Replace(unittest.TestCase):
    def setUp(self):
        server.refresh_auto_status = lambda store, wait=False: None
        patcher = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1'}); patcher.start(); self.addCleanup(patcher.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = server.Store(Path(self.temp.name) / 'data')
        self.app = server.App(('127.0.0.1', 0), self.store, self.temp.name, 'token'); self.addCleanup(self.app.server_close)
        self.bot = next(b for b in self.store.data['bots'] if b['name'] == '工程師')
        self.other = next(b for b in self.store.data['bots'] if b['name'] == '管理員')

    def tools(self, bot, origin='user'):
        return {schema['name']: (schema, handler, approval) for schema, handler, approval in self.app.app_tools(bot, runtime, origin=origin)}

    def remember(self, args, bot=None, origin='user'):
        return self.tools(bot or self.bot, origin)['zook_remember'][1](args)

    def shown_id(self, content, bot=None):
        line = next(x for x in server.memory_block(self.store, bot or self.bot).splitlines() if x.endswith(content))
        return line[line.index('[') + 1:line.index(']')]

    def contents(self): return [m['content'] for m in self.store.data['memories']]

    def test_the_memory_list_shows_ids_and_a_correction_replaces(self):
        self.remember({'content': '交貨日 4/18', 'scope': 'shared'})
        old = self.shown_id('交貨日 4/18')
        self.assertTrue(self.store.data['memories'][0]['id'].startswith(old))
        out = self.remember({'content': '交貨日 5/2', 'replaces': old})
        self.assertEqual((out['saved'], out['replaced']), (True, '交貨日 4/18'))
        self.assertEqual(self.contents(), ['交貨日 5/2'])
        self.assertEqual(self.store.data['memories'][0]['botId'], '')  # a shared memory stays shared
        self.assertNotIn('4/18', server.memory_block(self.store, self.bot))

    def test_a_password_is_refused_and_the_old_one_stays(self):
        self.remember({'content': '提款卡已換新'})
        out = self.remember({'content': '提款卡密碼為 884102', 'replaces': self.shown_id('提款卡已換新')})
        self.assertFalse(out['saved'])
        self.assertEqual(self.contents(), ['提款卡已換新'])

    def test_an_unknown_id_says_so(self):
        self.remember({'content': '交貨日 4/18'})
        with self.assertRaises(RuntimeError) as said: self.remember({'content': '交貨日 5/2', 'replaces': 'ffffffff'})
        self.assertIn('找不到', str(said.exception)); self.assertEqual(self.contents(), ['交貨日 4/18'])

    def test_only_shared_and_its_own(self):
        self.remember({'content': '管理員自己的事'}, bot=self.other)
        theirs = self.store.data['memories'][0]['id']
        for given in (theirs, theirs[:8]):
            with self.assertRaises(RuntimeError): self.remember({'content': '改掉', 'replaces': given})
        self.assertEqual(self.contents(), ['管理員自己的事'])

    def test_only_the_users_own_turn(self):
        self.remember({'content': '交貨日 4/18'})
        with self.assertRaises(RuntimeError): self.remember({'content': '交貨日 5/2', 'replaces': self.shown_id('交貨日 4/18')}, origin='schedule')
        self.assertEqual(self.contents(), ['交貨日 4/18'])

    def test_the_words_tell_a_bot_to_replace_and_forget(self):
        tools = self.tools(self.bot)
        self.assertIn('replaces', tools['zook_remember'][0]['inputSchema']['properties'])
        self.assertIn('correct', tools['zook_remember'][0]['description'])
        self.assertNotIn('when the user asks', tools['zook_forget'][0]['description'])
        self.assertIn('out of date', tools['zook_forget'][0]['description'])
        approval = tools['zook_remember'][2]
        self.assertFalse(approval({'content': 'x'})); self.assertTrue(approval({'content': 'x', 'replaces': 'abc'}))  # replacing deletes one: it follows 主動性
        self.assertEqual(server.describe_call({'name': 'zook_remember', 'arguments': {'content': '交貨日 5/2', 'replaces': 'abc'}}), '更正一則記憶為「交貨日 5/2」')


if __name__ == '__main__':
    unittest.main()
