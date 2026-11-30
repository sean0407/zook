# -*- coding: utf-8 -*-
"""A group's host is told where the copies of attached files are. (#380: attaching from a typed path is gone.)"""
import importlib.util, os, sys, tempfile, unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
spec = importlib.util.spec_from_file_location('zook_attach_path', SERVER); m = importlib.util.module_from_spec(spec)
sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(m)


class AttachPath(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.home = Path(os.path.realpath(self.temp.name)) / 'home'; self.home.mkdir()
        self.old = os.environ.get('HOME'); os.environ['HOME'] = str(self.home)
        self.store = m.Store(self.home / 'Library' / 'Application Support' / 'zook'); m._active['data'] = self.store.data

    def tearDown(self):
        os.environ['HOME'] = self.old; self.temp.cleanup()

    def test_the_task_host_is_told_where_the_copies_are(self):
        group = dict(id='g', name='團隊', botIds=[], messages=[dict(id='m', role='user', content='資料在 /tmp/a.txt', attachments=[dict(id='a' * 32, name='a.txt')])])
        text = m.task_transcript(self.store, group, bot_id='h' * 32)
        self.assertIn(str(self.store.dir / 'workspaces' / ('h' * 32) / 'attachments' / ('a' * 8 + '-a.txt')), text)


if __name__ == '__main__': unittest.main()
