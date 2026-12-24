# -*- coding: utf-8 -*-
"""#465/#495: another Mac's untouched starter Bot is passed over only while it is truly unused, and never makes Bots come and go."""
import json, tempfile, time, unittest
from pathlib import Path

from sync_test import Mac

OTHER = 'zook-sync-00000000000000ee.json'


class SyncStarterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve()
        self.folder = self.root / 'cloud'; self.folder.mkdir()
        self.a, self.b = Mac(self.root, 'a'), Mac(self.root, 'b')

    def tearDown(self):
        self.a.close(); self.b.close(); self.temp.cleanup()

    def join(self, mac):
        status, out = mac.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'merge'}); self.assertEqual(status, 200, out)

    def both(self, rounds=2):
        for _ in range(rounds): self.a.sync(); self.b.sync()

    def ids(self, mac, name): return sorted(b['id'] for b in mac.state()['bots'] if b['name'] == name)

    def counts(self, mac):
        out = {}
        for b in mac.state()['bots']: out[b['name']] = out.get(b['name'], 0) + 1
        return out

    def starter(self, mac, name): return next(b for b in mac.state()['bots'] if b['name'] == name)

    def untouched(self, name):
        """A's own starter Bot exactly as A sends it: what another Mac's untouched one looks like."""
        self.join(self.a); self.a.sync()
        mine = json.loads(next(self.folder.glob('zook-sync-*.json')).read_text())['items']
        return next(e['v'] for k, e in mine.items() if k.startswith('bots:') and e['v']['name'] == name)

    def other_mac(self, items):
        now = time.time() + 5
        data = dict(format=1, device={'id': 'e' * 16, 'name': 'C'}, at='', tombs={}, items={k: dict(t=now, h='', p=[], v=v) for k, v in items.items()})
        (self.folder / OTHER).write_text(json.dumps(data, ensure_ascii=False)); self.a.sync(); self.a.sync()
        return {b['id']: b for b in self.a.state()['bots']}

    def test_a_starter_bot_named_by_knowledge_or_a_memory_arrives(self):
        seed = self.untouched('研究助手')
        got = self.other_mac({'bots:zzzknow00001': seed, 'bots:zzzmemo00001': seed, 'bots:zzzidle00001': seed,
                              'knowledge:zzznote00001': dict(title='筆記', content='給它看', botId='zzzknow00001', tags=[], createdAt='', updatedAt=''),
                              'memories:zzzmind00001': dict(content='記得這件事', botId='zzzmemo00001', createdBy='', createdAt='')})
        self.assertIn('zzzknow00001', got); self.assertIn('zzzmemo00001', got)
        self.assertNotIn('zzzidle00001', got)  # one with nothing of its own is still passed over
        state = self.a.state()
        self.assertEqual([k['botId'] for k in state['knowledge'] if k['id'] == 'zzznote00001'], ['zzzknow00001'])  # still pointed at its Bot, not made 所有 Bot
        self.assertEqual([m['botId'] for m in state['memories'] if m['id'] == 'zzzmind00001'], ['zzzmemo00001'])

    def test_a_starter_bot_with_only_a_schedule_conversation_arrives(self):
        seed = self.untouched('工程師')
        got = self.other_mac({'bots:zzzsche00001': seed, 'chats:zzzsche00001:zzzchat00001': dict(title='排程', kind='schedule', createdAt='', updatedAt='', messages=[])})
        self.assertIn('zzzsche00001', got)
        self.assertIn('schedule', [c.get('kind') for c in got['zzzsche00001']['chats']])

    def test_a_pinned_or_fixed_model_starter_bot_arrives(self):
        theirs = self.starter(self.b, '研究助手')
        self.assertEqual(self.b.req('PATCH', '/api/bots/' + theirs['id'], {'pinned': True})[0], 200)
        self.join(self.b); self.b.sync()
        seed = self.untouched('工程師')
        got = self.other_mac({'bots:zzzfixd00001': dict(seed, provider='codex', fixedModel=True)})
        self.assertIn(theirs['id'], got); self.assertTrue(got[theirs['id']]['pinned'])
        self.assertIn('zzzfixd00001', got)
        self.assertEqual(self.counts(self.a)['管理員'], 1)  # B's untouched 管理員 is still passed over

    def test_rounds_back_and_forth_never_change_how_many_bots(self):
        self.join(self.a); self.join(self.b); self.both(2)
        self.a.ask(self.starter(self.a, '研究助手')['id'], '用過了'); self.both(2)
        before = (self.counts(self.a), self.counts(self.b))
        self.assertEqual(before[0]['研究助手'], 1)  # B's untouched one stays passed over on A
        self.assertEqual(before[1]['研究助手'], 2)  # A's, now in use, arrives on B next to B's own
        files = lambda: {p.name: sorted(json.loads(p.read_text())['items']) for p in self.folder.glob('zook-sync-*.json')}
        keys = files()
        for _ in range(4):
            self.both(1)
            self.assertEqual((self.counts(self.a), self.counts(self.b)), before)
            self.assertEqual(files(), keys)  # nothing is sent, taken back or marked gone round after round
        for path in self.folder.glob('zook-sync-*.json'): self.assertEqual(json.loads(path.read_text())['tombs'], {})

    def test_deleting_a_starter_bot_after_merging(self):
        self.join(self.a); self.join(self.b); self.both(2)
        a_own, b_own = self.ids(self.a, '研究助手'), self.ids(self.b, '研究助手')
        self.assertNotEqual(a_own, b_own)
        # A deletes its own: the one B still has is no longer a duplicate here, so it arrives. One 研究助手 is left, the same on both.
        self.assertEqual(self.a.req('DELETE', '/api/bots/' + a_own[0])[0], 200); self.both(3)
        self.assertEqual(self.ids(self.a, '研究助手'), b_own); self.assertEqual(self.ids(self.b, '研究助手'), b_own)
        # Deleted again, the last one is gone on both and does not come back.
        self.assertEqual(self.a.req('DELETE', '/api/bots/' + b_own[0])[0], 200); self.both(3)
        for mac in (self.a, self.b): self.assertEqual(self.ids(mac, '研究助手'), [])
        self.both(2)
        for mac in (self.a, self.b): self.assertEqual(self.ids(mac, '研究助手'), [])
        self.assertEqual(self.counts(self.a), self.counts(self.b))


if __name__ == '__main__':
    unittest.main()
