# -*- coding: utf-8 -*-
"""#394: the 管理員 Bot changes an existing Bot (zook_update_bot) only after the user approves a card that names the Bot and what
changes. It never touches 存取範圍, permissions, 管理員 or Skills, and a new model never widens what the Bot may reach."""
import copy, importlib.util, os, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


m = load('zook_server_for_admin_update', ROOT / 'backend/server.py')
runtime = load('zook_runtime_for_admin_update', ROOT / 'backend/runtime.py')


class AdminUpdateBotTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = m.Store(Path(self.temp.name) / 'data')
        self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'local-token')
        self.addCleanup(self.app.server_close)
        self.store.data['autoStatus'] = {'codex': dict(signedIn=True, billed=False, checkedAt=time.time())}
        for p in (mock.patch.object(m, 'find_cli', return_value='/bin/true'), mock.patch.object(m, 'log_activity'),
                  mock.patch.object(m, 'refresh_auto_status', lambda store, wait=False: None)):
            p.start(); self.addCleanup(p.stop)
        with self.store.lock:
            self.admin = next(b for b in self.store.data['bots'] if b.get('isAdmin'))
            self.writer = next(b for b in self.store.data['bots'] if not b.get('isAdmin'))
            self.writer.update(name='文案', provider='claude', model='', account='', gateFull=True, enabledSkills=['skill:x'])
            self.store.data['bots'].append(dict(self.writer, id='other', name='業務', provider='codex', gateFull=None, messages=[], chats=[]))
            self.writer_before = copy.deepcopy(self.writer)

    def tools(self):
        return {schema['name']: (handler, need) for schema, handler, need in self.app.app_tools(self.admin, runtime)}

    def test_changes_the_model_after_an_approval_card_that_names_bot_and_fields(self):
        handler, need = self.tools()['zook_update_bot']
        args = {'bot_name': '文案', 'provider': 'codex', 'effort': 'deep'}
        self.assertEqual(need(args), 'always')  # asked in every 主動性
        with self.store.lock: card = m.update_bot_card(self.store, args, args)
        for word in ('文案', 'Codex', '思考強度', '型號改回預設', '帳號改回預設帳號', m.HELD_WORDS): self.assertIn(word, card)  # leaving Claude's gate holds it in
        done = handler(args)
        bot = self.store.find('bots', self.writer['id'])
        self.assertEqual((bot['provider'], bot['effort'], done['updated']), ('codex', 'deep', '文案'))
        self.assertEqual(set(done['applied']), {'provider', 'model', 'account', 'effort', 'access'})
        self.assertTrue(bot['syncedModel'])  # a model another Bot named: only on a subscription (#132)

    def test_denied_card_changes_nothing(self):
        asked = []
        handler, need = self.tools()['zook_update_bot']
        schema = next(s for s, h, n in self.app.app_tools(self.admin, runtime) if s['name'] == 'zook_update_bot')
        s = runtime.RuntimeSession([], ['builtin:workspace'], True, self.temp.name, lambda *a: asked.append(a[1]) or False, lambda e: None,
                                   inventory={'skills': [], 'mcp': [], '_private': {'skills': {}, 'mcp': {}}}, extra_tools=[(schema, handler, need)], permission_mode='bypass')
        self.addCleanup(s.close)
        self.assertTrue(s.call('zook_update_bot', {'bot_name': '文案', 'provider': 'codex'}).get('isError'))
        self.assertEqual(asked, ['zook_update_bot'])
        self.assertEqual(self.store.find('bots', self.writer['id'])['provider'], 'claude')

    def test_never_changes_access_admin_or_skills(self):
        handler, _ = self.tools()['zook_update_bot']
        handler({'bot_name': '文案', 'jobTitle': '寫手', 'isAdmin': True, 'access': 'folder', 'accessFolder': '/', 'permissionMode': 'bypass',
                 'scripts': True, 'enabledSkills': [], 'enabledMcp': ['x'], 'gateFull': True, 'localLimit': False})
        bot = self.store.find('bots', self.writer['id'])
        self.assertEqual(bot['jobTitle'], '寫手')
        self.assertEqual((bot.get('isAdmin'), bot.get('access'), bot.get('permissionMode'), bot.get('scripts'), bot['enabledSkills'], bot.get('enabledMcp')),
                         (self.writer_before['isAdmin'], self.writer_before.get('access'), self.writer_before.get('permissionMode'), self.writer_before.get('scripts'), ['skill:x'], self.writer_before.get('enabledMcp')))
        self.assertTrue(bot['gateFull'])  # a name or title edit keeps what it had

    def test_new_model_never_widens(self):
        handler, _ = self.tools()['zook_update_bot']
        with self.store.lock: self.store.find('bots', 'other').update(localLimit=True, access='workspace', permissionMode='manual')
        handler({'bot_name': '業務', 'provider': 'claude'})  # held in: stays held in on Claude too
        held = self.store.find('bots', 'other')
        self.assertTrue(held['localLimit']); self.assertNotIn('gateFull', held)
        handler({'bot_name': '文案', 'provider': 'codex'})  # its whole-Mac gate is never carried to another CLI
        moved = self.store.find('bots', self.writer['id'])
        self.assertNotIn('gateFull', moved); self.assertTrue(moved['localLimit'])
        self.assertEqual(m.bot_scope(moved, 'codex'), ('workspace', ''))

    def test_card_is_all_or_nothing_and_for_the_bot_it_named(self):
        handler, need = self.tools()['zook_update_bot']
        with self.assertRaises(RuntimeError): handler({'bot_name': '文案', 'jobTitle': '寫手', 'provider': 'nope'})  # one part cannot be done
        self.assertNotEqual(self.store.find('bots', self.writer['id']).get('jobTitle'), '寫手')
        args = {'bot_name': '業務', 'jobTitle': '業務員'}
        need(args)  # the card is shown for this 業務
        with self.store.lock:  # meanwhile it is deleted and another 業務 made
            self.store.data['bots'] = [b for b in self.store.data['bots'] if b['id'] != 'other']
            self.store.data['bots'].append(dict(self.writer_before, id='new', name='業務', messages=[], chats=[]))
        with self.assertRaises(RuntimeError): handler(args)
        self.assertNotEqual(self.store.find('bots', 'new').get('jobTitle'), '業務員')
        need(args)  # a second card alike, now for the new 業務: neither card runs
        with self.assertRaises(RuntimeError): handler(args)
        done = handler({'bot_name': '業務', 'provider': 'codex', 'model': ' '})  # blank model: the default, as the card says
        self.assertEqual(self.store.find('bots', 'new')['model'], ''); self.assertEqual(done['applied']['model'], '預設')

    def test_bot_on_the_default_in_settings(self):
        handler, _ = self.tools()['zook_update_bot']
        with self.store.lock:
            self.store.data['settings']['provider'] = 'codex'; self.store.find('bots', 'other')['provider'] = ''
        done = handler({'bot_name': '業務', 'model': 'gpt-x'})
        bot = self.store.find('bots', 'other')
        self.assertEqual((bot['provider'], bot['model'], set(done['applied'])), ('', 'gpt-x', {'model'}))

    def test_rename_cannot_take_another_bots_name(self):
        handler, _ = self.tools()['zook_update_bot']
        with self.assertRaises(RuntimeError): handler({'bot_name': '文案', 'name': ' 業務 '})
        with self.store.lock: self.assertIn('不會修改', m.update_bot_card(self.store, {'bot_name': '文案', 'name': '業務'}, {'bot_name': '文案', 'name': '業務'}))
        self.assertEqual(self.store.find('bots', self.writer['id'])['name'], '文案')
        handler({'bot_name': '文案', 'name': '文案二號'})
        self.assertEqual(self.store.find('bots', self.writer['id'])['name'], '文案二號')


if __name__ == '__main__':
    unittest.main()
