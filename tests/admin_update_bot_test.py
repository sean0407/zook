# -*- coding: utf-8 -*-
"""#394/#395: the 管理員 Bot changes existing Bots (zook_update_bot) only after the user approves one card that names each Bot and what
changes, all of them or none. It never touches 存取範圍, permissions, 管理員 or Skills, and a new model never widens what a Bot may reach."""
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
one = lambda **k: {'bots': [k]}  # one Bot on the card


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
        args = one(bot_name='文案', provider='codex', effort='deep')
        self.assertEqual(need, 'always')  # asked in every 主動性
        with self.store.lock: card = m.update_bot_card(self.store, args, args)
        for word in ('文案', 'Codex', '思考強度', '型號改回預設', '帳號改回預設帳號'): self.assertIn(word, card)
        self.assertNotIn(m.HELD_WORDS, card)  # #405: the user approves it, and it keeps the whole Mac it had
        done = handler(args)
        bot = self.store.find('bots', self.writer['id'])
        self.assertEqual((bot['provider'], bot['effort'], done['updated'][0]['bot']), ('codex', 'deep', '文案'))
        self.assertEqual(set(done['updated'][0]['applied']), {'provider', 'model', 'account', 'effort'})
        self.assertNotIn('localLimit', bot); self.assertEqual(m.bot_scope(bot, 'codex'), ('full', ''))
        self.assertTrue(bot['syncedModel'])  # a model another Bot named: only on a subscription (#132)

    def test_denied_card_changes_nothing(self):
        asked = []
        handler, need = self.tools()['zook_update_bot']
        schema = next(s for s, h, n in self.app.app_tools(self.admin, runtime) if s['name'] == 'zook_update_bot')
        s = runtime.RuntimeSession([], ['builtin:workspace'], True, self.temp.name, lambda *a: asked.append(a[1]) or False, lambda e: None,
                                   inventory={'skills': [], 'mcp': [], '_private': {'skills': {}, 'mcp': {}}}, extra_tools=[(schema, handler, need)], permission_mode='bypass')
        self.addCleanup(s.close)
        self.assertTrue(s.call('zook_update_bot', one(bot_name='文案', provider='codex')).get('isError'))
        self.assertEqual(asked, ['zook_update_bot'])
        self.assertEqual(self.store.find('bots', self.writer['id'])['provider'], 'claude')

    def test_never_changes_access_admin_or_skills(self):
        handler, _ = self.tools()['zook_update_bot']
        for extra in ({'isAdmin': True}, {'access': 'folder'}, {'accessFolder': '/'}, {'permissionMode': 'bypass'}, {'scripts': True}, {'enabledSkills': []},
                      {'enabledMcp': ['x']}, {'gateFull': True}, {'localLimit': False}, {'model': ['x']}):  # not on the card: the whole call is refused
            with self.assertRaises(RuntimeError): handler({'bots': [dict({'bot_name': '文案', 'jobTitle': '寫手'}, **extra)]})
        handler(one(bot_name='文案', jobTitle='寫手'))
        bot = self.store.find('bots', self.writer['id'])
        self.assertEqual(bot['jobTitle'], '寫手')
        self.assertEqual((bot.get('isAdmin'), bot.get('access'), bot.get('permissionMode'), bot.get('scripts'), bot['enabledSkills'], bot.get('enabledMcp')),
                         (self.writer_before['isAdmin'], self.writer_before.get('access'), self.writer_before.get('permissionMode'), self.writer_before.get('scripts'), ['skill:x'], self.writer_before.get('enabledMcp')))
        self.assertTrue(bot['gateFull'])  # a name or title edit keeps what it had

    def test_new_model_never_widens(self):
        handler, _ = self.tools()['zook_update_bot']
        with self.store.lock: self.store.find('bots', 'other').update(localLimit=True, access='workspace', permissionMode='manual')
        handler(one(bot_name='業務', provider='claude'))  # held in: stays held in on Claude too
        held = self.store.find('bots', 'other')
        self.assertTrue(held['localLimit']); self.assertNotIn('gateFull', held)
        handler(one(bot_name='文案', provider='codex'))  # #405: the whole Mac it had, as Codex; the gate itself is never carried to another CLI
        moved = self.store.find('bots', self.writer['id'])
        self.assertNotIn('gateFull', moved); self.assertNotIn('localLimit', moved)
        self.assertEqual((m.bot_scope(moved, 'codex'), m.permission_mode(self.store, moved, 'codex')), (('full', ''), 'bypass'))
        handler(one(bot_name='文案', provider='claude'))  # and back to Claude: behind the gate again, not bypass
        back = self.store.find('bots', self.writer['id'])
        self.assertTrue(back['gateFull']); self.assertNotIn('localLimit', back)
        self.assertEqual(m.permission_mode(self.store, back, 'claude'), 'auto')
        self.assertFalse(back.get('isAdmin')); self.assertFalse(back.get('scripts'))  # 管理員 and local scripts are never given by the card
        handler(one(bot_name='業務', provider='codex'))  # held in: stays held in on another CLI too
        self.assertTrue(self.store.find('bots', 'other')['localLimit'])

    def test_card_is_all_or_nothing_and_for_the_bot_it_named(self):
        handler, _ = self.tools()['zook_update_bot']
        with self.assertRaises(RuntimeError): handler(one(bot_name='文案', jobTitle='寫手', provider='nope'))  # one part cannot be done
        self.assertNotEqual(self.store.find('bots', self.writer['id']).get('jobTitle'), '寫手')
        args = one(bot_name='業務', jobTitle='業務員')
        with self.store.lock:  # its card is up for this 業務; meanwhile it is deleted and another 業務 made
            self.store.data['bots'] = [b for b in self.store.data['bots'] if b['id'] != 'other']
            self.store.data['bots'].append(dict(self.writer_before, id='new', name='業務', messages=[], chats=[]))
        with self.assertRaises(RuntimeError): m.update_bots_apply(self.store, args, ['other'], '管理員')
        self.assertNotEqual(self.store.find('bots', 'new').get('jobTitle'), '業務員')
        done = handler(one(bot_name='業務', provider='codex', model=' '))  # blank model: the default, as the card says
        self.assertEqual(self.store.find('bots', 'new')['model'], ''); self.assertEqual(done['updated'][0]['applied']['model'], '預設')

    def test_bot_on_the_default_in_settings(self):
        handler, _ = self.tools()['zook_update_bot']
        with self.store.lock:
            self.store.data['settings']['provider'] = 'codex'; self.store.find('bots', 'other')['provider'] = ''
        done = handler(one(bot_name='業務', model='gpt-x'))
        bot = self.store.find('bots', 'other')
        self.assertEqual((bot['provider'], bot['model'], set(done['updated'][0]['applied'])), ('', 'gpt-x', {'model'}))

    def test_rename_cannot_take_another_bots_name(self):
        handler, _ = self.tools()['zook_update_bot']
        with self.assertRaises(RuntimeError): handler(one(bot_name='文案', name=' 業務 '))
        with self.store.lock: self.assertIn('不會修改', m.update_bot_card(self.store, one(bot_name='文案', name='業務'), one(bot_name='文案', name='業務')))
        self.assertEqual(self.store.find('bots', self.writer['id'])['name'], '文案')
        handler(one(bot_name='文案', name='文案二號'))
        self.assertEqual(self.store.find('bots', self.writer['id'])['name'], '文案二號')

        with self.assertRaises(RuntimeError): handler(one(bot_name='文案二號', model='x' * 101))  # never cut short behind the card
        long = one(bot_name='文案二號', provider='codex', model='m' * 99 + 'z')
        with self.store.lock: self.assertIn('m' * 99 + 'z', m.update_bot_card(self.store, long, long))  # the card shows the whole model

    def test_many_bots_on_one_card_all_or_none(self):
        """#395: 「幫所有 Bot 配模型」 is one card, a line for each Bot; allowed, every Bot changes; anything wrong, none does."""
        handler, need = self.tools()['zook_update_bot']
        args = {'bots': [{'bot_name': '文案', 'provider': 'codex'}, {'bot_name': '業務', 'provider': 'claude', 'effort': 'deep'}]}
        self.assertEqual(need, 'always')
        with self.store.lock: card = m.update_bot_card(self.store, args, args)
        first, second = card.split('\n')
        self.assertIn('文案', first); self.assertIn('Codex', first); self.assertNotIn(m.HELD_WORDS, first)  # #405
        self.assertIn('業務', second); self.assertIn('Claude', second); self.assertIn('思考強度', second)
        bad = {'bots': [{'bot_name': '文案', 'jobTitle': '寫手'}, {'bot_name': '業務', 'provider': 'nope'}]}
        with self.store.lock: self.assertIn('不會修改', m.update_bot_card(self.store, bad, bad))
        with self.assertRaises(RuntimeError): handler(bad)
        self.assertNotEqual(self.store.find('bots', self.writer['id']).get('jobTitle'), '寫手')  # the first was not changed either
        for refused in ({'bots': [{'bot_name': '文案', 'name': '甲'}, {'bot_name': '業務', 'name': '甲'}]},  # two Bots under one name
                        {'bots': [{'bot_name': '文案', 'jobTitle': 'a'}, {'bot_name': ' 文案', 'jobTitle': 'b'}]},  # one Bot twice
                        {'bots': [{'bot_name': '文案', 'jobTitle': str(i)} for i in range(31)]}, {'bots': []}):  # more than a card shows
            with self.assertRaises(RuntimeError): handler(refused)
        self.assertEqual(self.store.find('bots', 'other')['name'], '業務')
        many = {'bots': [{'bot_name': '文案', 'jobTitle': str(i)} for i in range(40)]}
        with self.store.lock: self.assertEqual(len(m.update_bot_card(self.store, many, many).split('\n')), 32)  # 30 lines, how many more, and why nothing changes
        done = handler(args)
        self.assertEqual([x['bot'] for x in done['updated']], ['文案', '業務'])
        self.assertEqual((self.store.find('bots', self.writer['id'])['provider'], self.store.find('bots', 'other')['effort']), ('codex', 'deep'))

    def test_a_line_break_never_hides_a_change(self):
        """Each Bot is its own line of the card with every field; a one-line field with a line break is refused, never cut off the card."""
        handler, _ = self.tools()['zook_update_bot']
        for sneaky in ({'bot_name': '文案\n', 'model': 'gpt-x', 'instructions': '新的'}, {'bot_name': '文案', 'name': '甲\n乙', 'model': 'gpt-x'},
                       {'bot_name': '文案', 'model': 'gpt\nx', 'jobTitle': '寫手'}, {'bot_name': '文案', 'color': '#fff\r', 'jobTitle': '寫手'}, {'bot_name': '文案', 'name': '甲\u202e乙'}):
            args = {'bots': [sneaky, {'bot_name': '業務', 'jobTitle': '業務員'}]}
            with self.store.lock: self.assertIn('不會修改', m.update_bot_card(self.store, args, args))
            with self.assertRaises(RuntimeError): handler(args)
        self.assertEqual((self.store.find('bots', self.writer['id']).get('model'), self.store.find('bots', 'other').get('jobTitle')), ('', self.writer_before.get('jobTitle')))
        args = {'bots': [{'bot_name': '文案', 'model': 'gpt-x', 'persona': '第一行\n第二行', 'instructions': '甲\n乙'}, {'bot_name': '業務', 'jobTitle': '業務員'}]}
        with self.store.lock: card = m.update_bot_card(self.store, args, args).split('\n')
        self.assertEqual(len(card), 2)
        for word in ('gpt-x', '改寫人格', '改寫工作指示'): self.assertIn(word, card[0])
        self.assertIn('業務員', card[1])
        handler({'bots': [{'bot_name': '業務', 'name': ' 新名 '}]})
        self.assertEqual(self.store.find('bots', 'other')['name'], '新名')  # as the card shows it
        handler({'bots': [{'bot_name': '新名', 'name': '業務'}]})
        many = {'bots': [{'bot_name': '文案', 'jobTitle': str(i)} for i in range(31)]}
        with self.store.lock: self.assertIn('…還有 1 個 Bot', m.update_bot_card(self.store, many, many))  # counted in Bots

    def test_runtime_takes_a_list_of_bots(self):
        handler, need = self.tools()['zook_update_bot']
        schema = next(s for s, h, n in self.app.app_tools(self.admin, runtime) if s['name'] == 'zook_update_bot')
        s = runtime.RuntimeSession([], ['builtin:workspace'], True, self.temp.name, lambda *a: True, lambda e: None,
                                   inventory={'skills': [], 'mcp': [], '_private': {'skills': {}, 'mcp': {}}}, extra_tools=[(schema, handler, need)], permission_mode='bypass')
        self.addCleanup(s.close)
        self.assertTrue(s.call('zook_update_bot', {'bots': ['文案']}).get('isError'))  # each Bot is an object
        self.assertFalse(s.call('zook_update_bot', one(bot_name='文案', jobTitle='寫手')).get('isError'))
        self.assertEqual(self.store.find('bots', self.writer['id'])['jobTitle'], '寫手')


if __name__ == '__main__':
    unittest.main()
