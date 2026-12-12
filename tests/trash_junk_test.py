# -*- coding: utf-8 -*-
"""#467: items in deletedBots that are not Bots never keep a Bot from being deleted or the page from loading.
#463: a 取代 join is waited for only when its Bots were set aside in the last few minutes, never from the future."""
import datetime, importlib.util, json, os, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ['ZOOK_CLI_DIRS'] = ''  # no real CLI here is ever found
spec = importlib.util.spec_from_file_location('zook_trash_junk_test', ROOT / 'backend/server.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
JUNK = ['x', 5, None]


class TrashJunkTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.dir = Path(self.temp.name).resolve()

    def tearDown(self): self.temp.cleanup()

    def store(self, trash):
        store = m.Store(self.dir); store.data['settings']['addedProviders'] = ['codex']
        bot = dict(id='b1', name='小幫手', provider='codex', messages=[]); m.ensure_chats(bot); store.data['bots'].append(bot)
        store.data['deletedBots'] = list(trash); return store

    def test_loading_drops_what_is_not_a_bot(self):
        self.store(JUNK + [dict(id='b2', name='留著', deletedAt=m.NOW())]).save()
        self.assertEqual([b['id'] for b in m.Store(self.dir).data['deletedBots']], ['b2'])

    def test_loading_drops_a_bot_whose_id_is_not_text(self):  # #470②
        self.store([dict(id=['x'], name='壞'), dict(id=None), dict(id='b2', name='留著', deletedAt=m.NOW())]).save()
        self.assertEqual([b['id'] for b in m.Store(self.dir).data['deletedBots']], ['b2'])

    def test_page_usage_and_delete_get_past_junk(self):
        store = self.store(JUNK)
        with store.lock:
            self.assertEqual(m.state_view(store)['deletedBots'], [])
            m.bot_usage(store)
            bot = store.find('bots', 'b1'); m.trash_bot(store, bot)
        self.assertEqual([b['id'] for b in store.data['deletedBots'] if isinstance(b, dict)], ['b1'])

    def joining_at(self, seconds):
        store = self.store([dict(id='b1', name='小幫手')])
        store.data['bots'] = []; store.data['sync'] = dict(deviceId='0123456789abcdef', deviceName='Mac', folder=str(self.dir), home=str(self.dir))
        store.data['deletedBots'][0]['deletedAt'] = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=seconds)).isoformat()
        with store.lock: return m.joining(store, 'b1')

    def test_join_wait_has_a_floor(self):
        self.assertTrue(self.joining_at(-60))
        self.assertFalse(self.joining_at(-m.JOIN_WAIT - 60))
        self.assertFalse(self.joining_at(86400))  # set aside "tomorrow": a clock put back or a hand-edited file is not waited for


if __name__ == '__main__':
    unittest.main()
