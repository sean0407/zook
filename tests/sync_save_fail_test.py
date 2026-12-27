# -*- coding: utf-8 -*-
"""#446: when the sync settings cannot be saved (a read-only or full disk), 多台 Mac 同步 still answers, says so and stays paused.
It tries to save again next time, and switching it back on does not go on in memory either."""
import errno, http.client, importlib.util, json, os, re, shutil, subprocess, tempfile, threading, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
os.environ['ZOOK_CLI_DIRS'] = ''  # no real CLI here is ever found
spec = importlib.util.spec_from_file_location('zook_sync_save_fail_test', SERVER)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


class SaveFailTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve()
        self.folder = self.root / 'cloud'; self.folder.mkdir()
        (self.root / 'data').mkdir(); self.store = m.Store(self.root / 'data')
        self.store.data['sync'] = dict(deviceId='0123456789abcdef', deviceName='Mac', folder=str(self.folder))  # syncing on, from before #421: no home yet
        self.broken = True; real = self.store.save
        def save(*a, **k):
            if self.broken: raise OSError(errno.EROFS, 'Read-only file system')
            return real(*a, **k)
        self.store.save = save
        self.app = m.App(('127.0.0.1', 0), self.store, str(self.root / 'data'), 'local-token')
        threading.Thread(target=self.app.serve_forever, daemon=True).start()

    def tearDown(self):
        self.app.shutdown(); self.app.server_close(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=15)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer local-token'})
        resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def test_answers_paused_and_saves_next_time(self):
        status, view = self.req('GET', '/api/sync')
        self.assertEqual(status, 200, view)
        self.assertFalse(view['on']); self.assertTrue(view['moved']); self.assertIn('沒能存檔', view['saveError'])
        self.assertEqual(m.sync_pass(self.app), dict(on=False))  # paused: nothing written into the sync folder
        self.assertEqual(list(self.folder.iterdir()), [])
        self.broken = False  # the disk can be written again
        status, view = self.req('GET', '/api/sync')
        self.assertEqual(status, 200, view)
        self.assertTrue(view['on']); self.assertFalse(view['moved']); self.assertEqual(view['saveError'], '')
        saved = json.loads((self.root / 'data/swarmr.json').read_text(encoding='utf-8'))
        self.assertEqual(saved['sync']['home'], str(self.root / 'data'))

    def test_switching_back_on_while_it_cannot_save_stays_paused(self):
        self.req('GET', '/api/sync')
        status, out = self.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'merge'})  # 接回同步
        self.assertGreaterEqual(status, 400); self.assertEqual(out['error'], '同步設定沒能存檔（資料夾唯讀或磁碟滿），已維持暫停。')  # #466: not the general 處理要求時發生錯誤
        view = self.req('GET', '/api/sync')[1]
        self.assertFalse(view['on']); self.assertTrue(view['moved'])
        self.assertEqual(m.sync_pass(self.app), dict(on=False))
        self.assertEqual([p.name for p in self.folder.iterdir()], [])

    def test_replace_that_cannot_save_keeps_this_macs_data(self):
        self.broken = False; bot = self.req('POST', '/api/bots', {'name': '留著', 'provider': 'codex'})[1]; self.broken = True; self.req('GET', '/api/sync')
        with self.store.lock: self.store.data['memories'] = [dict(id='m1', content='記得')]; bots = [b['id'] for b in self.store.data['bots']]; kept = json.dumps([self.store.data.get(k) for k in ('groups', 'knowledge', 'deletedBots', 'sync')])
        self.assertIn(bot['id'], bots)
        other = self.folder / 'zook-sync-fedcba9876543210.json'  # another Mac is there to take its place from
        other.write_text(json.dumps(dict(format=1, device=dict(name='別台'), items={})), encoding='utf-8')
        status, out = self.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'replace'})  # 換成同步資料夾的內容
        self.assertGreaterEqual(status, 400); self.assertEqual(out['error'], '同步設定沒能存檔（資料夾唯讀或磁碟滿），已維持暫停。')
        with self.store.lock: self.assertEqual(([b['id'] for b in self.store.data['bots']], len(self.store.data['memories'])), (bots, 1))
        with self.store.lock: self.assertEqual(json.dumps([self.store.data.get(k) for k in ('groups', 'knowledge', 'deletedBots', 'sync')]), kept)  # nothing went to the trash, still not switched on
        self.assertTrue(self.req('GET', '/api/sync')[1]['moved'])

    def test_safety_copy_that_cannot_be_written_says_why(self):
        """#470①: the copy made before joining is written first; a read-only folder there gets the same plain words and rollback."""
        self.broken = False; self.req('GET', '/api/sync'); was = json.dumps(self.store.data.get('sync'), sort_keys=True)
        real = m.backup_write
        def backup_write(*a, **k): raise OSError(errno.EROFS, 'Read-only file system')
        m.backup_write = backup_write
        try: status, out = self.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'merge'})
        finally: m.backup_write = real
        self.assertEqual((status, out['error']), (500, '開始同步之前，這台 Mac 的「還原前」備份沒有存好：寫不進這台 Mac 的備份資料夾。還沒有開始同步，設定和資料都沒有變動。請到「設定 > 資料控管」確認備份位置還在、可以寫入。'))
        with self.store.lock: self.assertEqual(json.dumps(self.store.data.get('sync'), sort_keys=True), was)
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_errors_are_answered_after_the_lock_is_let_go(self):
        """#470③: a slow connection never holds the lock while the refusal is sent."""
        self.broken = False; self.req('GET', '/api/sync'); free = []
        real = m.Handler.error
        def error(handler, code, message):
            took = []
            def take():
                took.append(self.store.lock.acquire(timeout=2))
                if took[0]: self.store.lock.release()
            t = threading.Thread(target=take); t.start(); t.join()
            free.append((code, took[0])); return real(handler, code, message)
        (self.folder / 'zook-sync-fedcba9876543210.json').write_text(json.dumps(dict(format=1, device=dict(name='別台'), items={})), encoding='utf-8')
        m.Handler.error = error
        try:
            with self.store.lock: self.store.data['jobs'].append(dict(id='j1', status='running'))
            self.assertEqual(self.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'replace'})[0], 409)
            with self.store.lock: self.store.data['jobs'].clear()
            self.broken = True
            self.assertEqual(self.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'merge'})[0], 500)
        finally: m.Handler.error = real
        self.assertEqual(free, [(409, True), (500, True)])


    def repick_that_cannot_save_keeps_marks(self, join):
        self.broken = False
        bot = self.req('POST', '/api/bots', {'name': '本機', 'provider': 'codex'})[1]
        self.assertEqual(self.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'merge'})[0], 200)  # syncing, with marks
        self.req('PATCH', '/api/bots/' + bot['id'], {'name': '本機較新'})
        m.sync_pass(self.app)
        marks = self.store.dir / 'sync-marks.json'
        with self.store.lock: before, on_disk = json.dumps(m.sync_marks(self.store), sort_keys=True), marks.read_bytes()
        self.assertIn('bots:' + bot['id'], json.loads(before)['stamps'])
        other = self.root / 'cloud2'; other.mkdir()
        (other / 'zook-sync-fedcba9876543210.json').write_text(json.dumps(dict(format=1, device=dict(name='別台'), items={})), encoding='utf-8')
        self.broken = True
        self.assertGreaterEqual(self.req('POST', '/api/sync', {'folder': str(other), 'join': join})[0], 400)  # 改選資料夾, not saved
        with self.store.lock:
            self.assertEqual(json.dumps(m.sync_marks(self.store), sort_keys=True), before)  # not taken for a first join next round
            self.assertEqual(self.store.find('bots', bot['id'])['name'], '本機較新')
        self.assertEqual(marks.read_bytes(), on_disk)
        self.assertEqual(self.req('GET', '/api/sync')[1]['folder'], str(self.folder))

    def test_repick_merge_that_cannot_save_keeps_marks(self): self.repick_that_cannot_save_keeps_marks('merge')

    def test_repick_replace_that_cannot_save_keeps_marks(self): self.repick_that_cannot_save_keeps_marks('replace')


JS = ''.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'frontend/js').glob('*.js')))
NODE = shutil.which('node')


@unittest.skipUnless(NODE, 'needs node')
class PausedSectionTest(unittest.TestCase):
    """The paused section as the page draws it (#421, #446), not as its source reads."""
    def draw(self, sync):
        fn = re.search(r'\n  function syncSection\(\) \{.*?\n  \}\n', JS, re.S).group(0)
        stubs = ("const state = {sync: %s}; const esc = x => String(x), loadingBlock = x => x, formatDate = x => x;"
                 "const settingRow = (a, b, c) => '<row>' + a + '|' + b + '|' + c + '</row>'; const toggle = (attr, on, label) => '<input ' + attr + '>';") % json.dumps(sync)
        out = subprocess.run([NODE, '-e', stubs + fn + 'console.log(JSON.stringify(syncSection()))'], capture_output=True, text=True, timeout=30)
        if out.returncode: raise AssertionError(out.stderr)
        return json.loads(out.stdout)

    def test_paused_copy_offers_resume_pick_and_stop(self):
        html = self.draw(dict(on=False, moved=True, folder='/cloud', saveError=''))
        for part in ('data-sync-resume', 'data-up="sync-pick"', 'data-up="sync-stop"', '複本或搬過位置'): self.assertIn(part, html)

    def test_paused_because_it_cannot_save_says_so(self):
        html = self.draw(dict(on=False, moved=True, folder='/cloud', saveError='同步設定沒能存檔，已暫停同步；會再試著存。'))
        self.assertIn('沒能存檔', html); self.assertNotIn('複本或搬過位置', html)
        self.assertIn('data-up="sync-stop"', html)


if __name__ == '__main__':
    unittest.main()
