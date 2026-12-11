# -*- coding: utf-8 -*-
"""#421: a copy of Zook's folder never writes into the real sync file; backups do not carry the sync settings."""
import gzip, json, shutil, tempfile, unittest, zipfile
from pathlib import Path

from sync_test import Mac


class SyncCopyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve()
        self.folder = self.root / 'cloud'; self.folder.mkdir()
        self.macs = []

    def tearDown(self):
        for mac in self.macs:
            if mac.proc.poll() is None: mac.close()
        self.temp.cleanup()

    def start(self, name):
        mac = Mac(self.root, name); self.macs.append(mac); return mac

    def joined(self):
        a = self.start('a')
        self.assertEqual(a.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'merge'})[0], 200)
        a.sync()
        files = list(self.folder.glob('zook-sync-*.json')); self.assertEqual(len(files), 1)
        return a, files[0]

    def test_a_copy_pauses_writes_nothing_and_rejoins_as_another_mac(self):
        a, real = self.joined(); a.close()
        before = real.read_bytes()
        (self.root / 'c').mkdir(); shutil.copytree(str(self.root / 'a/data'), str(self.root / 'c/data'))
        c = self.start('c')
        view = c.req('GET', '/api/sync')[1]
        self.assertTrue(view['moved']); self.assertFalse(view['on'])
        c.req('POST', '/api/bots', {'name': '巡-測試', 'provider': 'codex'}); c.sync()
        self.assertEqual(real.read_bytes(), before)  # the real Mac's file is untouched
        self.assertEqual(len(list(self.folder.glob('zook-sync-*.json'))), 1)
        view = c.req('DELETE', '/api/sync', {})[1]  # 停止同步 on the copy does not take the real Mac's file away either
        self.assertFalse(view['on']); self.assertFalse(view['moved'])
        self.assertTrue(real.exists()); self.assertEqual(real.read_bytes(), before)
        # The user switches it back on: it joins as a Mac of its own, and the original's file stays as it was.
        status, view = c.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'merge'})
        self.assertEqual(status, 200, view); self.assertFalse(view['moved']); self.assertTrue(view['on'])
        self.assertEqual(real.read_bytes(), before)
        self.assertEqual(len(list(self.folder.glob('zook-sync-*.json'))), 2)

    def test_same_folder_after_restart_or_upgrade_keeps_syncing(self):
        a, real = self.joined(); a.close()
        data = self.root / 'a/data/swarmr.json'
        raw = json.loads(data.read_text(encoding='utf-8'))
        self.assertEqual(raw['sync']['home'], str((self.root / 'a/data').resolve()))
        raw['sync'].pop('home'); data.write_text(json.dumps(raw), encoding='utf-8')  # data from a Zook before #421
        shutil.rmtree(str(self.root / 'a/assets')); shutil.rmtree(str(self.root / 'a/bin'))
        a = self.start('a')
        view = a.req('GET', '/api/sync')[1]
        self.assertFalse(view['moved']); self.assertTrue(view['on'])
        before = real.read_bytes()
        a.req('POST', '/api/bots', {'name': '新的', 'provider': 'codex'}); a.sync()
        self.assertNotEqual(real.read_bytes(), before)
        self.assertIn('新的', real.read_text(encoding='utf-8'))

    def test_backup_and_export_leave_sync_out_and_restore_is_off(self):
        a, _ = self.joined()
        self.assertNotIn('sync', a.req('POST', '/api/export', {})[1])
        made = a.req('POST', '/api/backups', {})[1]['name']
        path = self.root / 'a/data/backups' / made
        for _ in range(100):
            if path.exists(): break
            __import__('time').sleep(0.1)
        if made.endswith('.zip'):
            with zipfile.ZipFile(str(path)) as z: saved = json.loads(z.read('data.json'))
        else: saved = json.loads(gzip.decompress(path.read_bytes()))
        self.assertNotIn('sync', saved)
        a.req('POST', '/api/backups/%s/restore' % made, {})
        self.assertFalse(a.req('GET', '/api/sync')[1]['on'])

    def test_an_older_backup_put_back_at_startup_starts_with_syncing_off(self):
        a, real = self.joined()
        a.req('POST', '/api/backups', {}); a.close()
        data = self.root / 'a/data'; sync = json.loads((data / 'swarmr.json').read_text(encoding='utf-8'))['sync']
        sync.pop('home')  # as a backup from before #421 held it
        for path in (data / 'backups').glob('*.json.gz'):
            saved = json.loads(gzip.decompress(path.read_bytes())); saved['sync'] = sync
            path.write_bytes(gzip.compress(json.dumps(saved).encode()))
        (data / 'swarmr.json').write_text('{broken', encoding='utf-8')  # startup puts the newest backup back
        shutil.rmtree(str(self.root / 'a/assets')); shutil.rmtree(str(self.root / 'a/bin'))
        a = self.start('a')
        self.assertFalse(a.req('GET', '/api/sync')[1]['on'])
        self.assertTrue(real.exists())  # not known to be this folder's: the file is left alone

    def test_a_copy_made_right_after_the_upgrade_is_still_told(self):
        a, real = self.joined(); a.close()
        data = self.root / 'a/data/swarmr.json'
        raw = json.loads(data.read_text(encoding='utf-8')); raw['sync'].pop('home'); data.write_text(json.dumps(raw), encoding='utf-8')  # before #421
        shutil.rmtree(str(self.root / 'a/assets')); shutil.rmtree(str(self.root / 'a/bin'))
        a = self.start('a')
        a.req('GET', '/api/sync')  # 設定 opened before any round
        (self.root / 'c').mkdir(); shutil.copytree(str(self.root / 'a/data'), str(self.root / 'c/data'))  # copied while it runs
        before = real.read_bytes()
        c = self.start('c')
        self.assertTrue(c.req('GET', '/api/sync')[1]['moved'])
        c.req('POST', '/api/bots', {'name': '巡-測試', 'provider': 'codex'}); c.sync()
        self.assertEqual(real.read_bytes(), before)

    def test_a_paused_copy_whose_folder_is_gone_can_pick_another(self):
        a, real = self.joined(); a.close()
        (self.root / 'c').mkdir(); shutil.copytree(str(self.root / 'a/data'), str(self.root / 'c/data'))
        moved = self.root / 'gone'; self.folder.rename(moved)  # the old sync folder is not there for the copy
        c = self.start('c')
        status, out = c.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'merge'})
        self.assertEqual(status, 400); self.assertIn('資料夾', out['error'])  # said, not a silent failure
        self.assertTrue(c.req('GET', '/api/sync')[1]['moved'])
        other = self.root / 'other'; other.mkdir()
        status, view = c.req('POST', '/api/sync', {'folder': str(other), 'join': 'merge'})  # 改選資料夾 (the folder chooser)
        self.assertEqual(status, 200, view); self.assertTrue(view['on']); self.assertFalse(view['moved'])
        self.assertEqual(len(list(other.glob('zook-sync-*.json'))), 1)
        self.assertNotEqual(next(other.glob('zook-sync-*.json')).name, real.name)  # as a Mac of its own
        js = ''.join(p.read_text(encoding='utf-8') for p in sorted((Path(__file__).resolve().parents[1] / 'frontend/js').glob('*.js')))
        paused = js[js.index('if (s.moved)'):]; paused = paused[:paused.index('\n')]
        self.assertIn('data-up="sync-pick"', paused); self.assertIn('data-up="sync-stop"', paused)  # the paused section offers the folder chooser and 停止同步 too

    def test_a_copy_of_older_data_that_never_synced_joins_as_another_mac(self):
        a = self.start('a'); a.req('GET', '/api/sync'); a.close()
        data = self.root / 'a/data/swarmr.json'
        raw = json.loads(data.read_text(encoding='utf-8')); raw['sync'].pop('home'); data.write_text(json.dumps(raw), encoding='utf-8')  # before #421, syncing never on
        shutil.rmtree(str(self.root / 'a/assets')); shutil.rmtree(str(self.root / 'a/bin'))
        a = self.start('a'); a.req('GET', '/api/sync')  # 設定 opened
        (self.root / 'c').mkdir(); shutil.copytree(str(self.root / 'a/data'), str(self.root / 'c/data'))  # copied while it runs
        c = self.start('c')
        for mac in (a, c): self.assertEqual(mac.req('POST', '/api/sync', {'folder': str(self.folder), 'join': 'merge'})[0], 200)
        self.assertEqual(len(list(self.folder.glob('zook-sync-*.json'))), 2)  # two Macs, never one file written by both


if __name__ == '__main__':
    unittest.main()
