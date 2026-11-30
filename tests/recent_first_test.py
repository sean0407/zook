# -*- coding: utf-8 -*-
"""#368: a new message (sent, or a reply that finished) puts its Bot or group at the top of its part of the sidebar;
opening or switching conversations does not; drag and drop holds until the next message; old data is sorted once."""
import importlib.util, json, pathlib, tempfile, unittest

spec = importlib.util.spec_from_file_location('zook_recent', pathlib.Path(__file__).parents[1] / 'backend/server.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


def msg(role, at='2026-11-30T01:00:00+00:00', status=None):
    out = dict(id=m.ID(), role=role, content='hi', createdAt=at)
    if status: out['status'] = status
    return out


class RecentFirstTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.store = m.Store(pathlib.Path(self.tmp.name))
        self.a, self.b, self.c = self.store.data['bots']
    def tearDown(self): self.tmp.cleanup()
    def order(self): return [b['name'] for b in self.store.data['bots']]

    def test_sent_message_moves_bot_to_top(self):
        self.c['messages'].append(msg('user')); self.store.save()
        self.assertEqual(self.order()[0], self.c['name'])
        self.assertEqual(self.order()[1:], [self.a['name'], self.b['name']])

    def test_finished_reply_moves_bot_to_top(self):
        self.a['messages'].append(msg('user')); self.store.save()
        self.b['messages'].append(msg('user')); self.store.save()
        reply = msg('assistant', status='running'); self.a['messages'].append(reply); self.store.save()
        self.assertEqual(self.order()[0], self.b['name'])  # still working: no move
        reply['status'] = 'completed'; self.store.save()
        self.assertEqual(self.order()[0], self.a['name'])

    def test_opening_or_switching_conversations_keeps_order(self):
        self.b['messages'].append(msg('user')); self.store.save()
        self.a['messages'].append(msg('user')); self.store.save()
        before = self.order()
        new = dict(id=m.ID(), title='', createdAt=m.NOW(), updatedAt=m.NOW(), messages=[]); self.b['chats'].append(new)
        m.open_chat(self.b, new['id']); self.store.save()
        m.open_chat(self.b, self.b['chats'][0]['id']); self.store.save()
        self.assertEqual(self.order(), before)

    def test_greeting_does_not_move_until_user_writes(self):
        self.a['messages'].append(msg('user')); self.store.save()
        before = self.order()
        self.c['messages'].append(dict(msg('assistant', status='completed'), greeting=True)); self.store.save()  # #377's greeting
        self.assertEqual(self.order(), before)
        self.c['messages'].append(msg('user')); self.store.save()
        self.assertEqual(self.order()[0], self.c['name'])

    def test_deleting_a_message_does_not_move(self):
        self.b['messages'].append(msg('user')); self.store.save()
        self.a['messages'].append(msg('user')); self.store.save()
        before = self.order(); self.b['messages'].pop(); self.store.save()
        self.assertEqual(self.order(), before)

    def test_drag_holds_until_next_message(self):
        self.a['messages'].append(msg('user')); self.store.save()
        ids = [x['id'] for x in self.store.data['bots']]
        dragged = [ids[2], ids[0], ids[1]]
        m.arrange_bots(self.store, dict(sections=['團隊'], bots=[dict(id=i, section='團隊') for i in dragged])); self.store.save()
        self.assertEqual([x['id'] for x in self.store.data['bots']], dragged)
        self.store.save(); self.assertEqual([x['id'] for x in self.store.data['bots']], dragged)
        self.a['messages'].append(msg('user')); self.store.save()
        self.assertEqual(self.store.data['bots'][0]['id'], self.a['id'])

    def test_group_moves_to_top(self):
        groups = self.store.data['groups']
        for name in ('g1', 'g2'): groups.append(dict(id=m.ID(), name=name, memberIds=[], messages=[]))
        self.store.save()
        g1, g2 = groups
        g2['messages'].append(msg('user')); self.store.save()
        self.assertEqual([g['name'] for g in groups], ['g2', 'g1'])
        g1['messages'].append(dict(msg('assistant', status='completed'), botId=self.a['id'])); self.store.save()
        self.assertEqual([g['name'] for g in groups], ['g1', 'g2'])

    def test_old_data_sorted_once_by_last_message(self):
        d = pathlib.Path(self.tmp.name) / 'old'; d.mkdir()
        bots = [dict(id='b%d' % i, name='n%d' % i, section='一人公司', pinned=False, messages=[]) for i in range(4)]
        bots[1]['messages'] = [msg('user', '2026-11-01T00:00:00+00:00')]
        bots[3]['messages'] = [msg('user', '2026-11-02T00:00:00+00:00'), msg('assistant', '2026-11-02T00:00:01+00:00', 'completed')]
        groups = [dict(id='g0', name='g0', messages=[]), dict(id='g1', name='g1', messages=[msg('user', '2026-11-03T00:00:00+00:00')])]
        (d / 'swarmr.json').write_text(json.dumps(dict(bots=bots, groups=groups, knowledge=[], settings={}, jobs=[])), encoding='utf-8')
        store = m.Store(d)
        self.assertEqual([b['id'] for b in store.data['bots']], ['b3', 'b1', 'b0', 'b2'])  # no messages: last, in their old order
        self.assertEqual([g['id'] for g in store.data['groups']], ['g1', 'g0'])
        ids = ['b0', 'b1', 'b2', 'b3']
        m.arrange_bots(store, dict(sections=['一人公司'], bots=[dict(id=i, section='一人公司') for i in ids])); store.save()
        self.assertEqual([b['id'] for b in m.Store(d).data['bots']], ids)  # sorted only the first time


if __name__ == '__main__':
    unittest.main()
