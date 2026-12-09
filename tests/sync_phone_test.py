# -*- coding: utf-8 -*-
"""A phone paired with two Macs (#414): the Mac that takes a phone's message syncs first, so it has what the other Mac wrote
last, and Zook syncs once more as it closes. With 多台 Mac 同步 off nothing changes."""
import base64, hashlib, http.client, importlib.util, json, os, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
os.environ['ZOOK_CLI_DIRS'] = ''  # before loading: the CLI search folders are read once, then (#190) no real CLI here is ever found
spec = importlib.util.spec_from_file_location('zook_sync_phone_test', SERVER)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


CLI = '''#!/usr/bin/env python3
import json, sys
sys.stdin.read()
open(__file__ + '.called', 'a').write('x')
print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'reply'}}))
'''


class Mac:
    """A Zook in this process, reachable as this Mac's window and as a paired phone through the bridge."""
    def __init__(self, root):
        root.mkdir()
        self.store = m.Store(root)
        self.app = m.App(('127.0.0.1', 0), self.store, str(root), 'local-token'); self.app.bridge_token = 'bridge-token'
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        key = base64.b64encode(os.urandom(32)).decode(); self.device = hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
        self.app.pairing = dict(secret='one-time', expiresAt=time.time() + 60, lookups=0)
        status, out = self.req('POST', '/api/remote/bridge/paired', {'id': self.device, 'publicKey': key, 'name': 'iPhone', 'secret': 'one-time'}, token='bridge-token')
        assert status == 200, out

    def close(self): self.app.shutdown(); self.app.server_close()

    def req(self, method, path, body=None, token='local-token', device=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=15)
        headers = {'Authorization': 'Bearer ' + token}
        if device is not None: headers['X-Zook-Device'] = device
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, headers)
        resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def phone(self, method, path, body=None): return self.req(method, path, body, token='bridge-token', device=self.device)

    def said(self, bot_id):
        with self.store.lock: return [x['content'] for x in self.store.find('bots', bot_id)['messages']]


class PhoneSyncTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve()
        self.folder = self.root / 'cloud'; self.folder.mkdir()
        # Only a pretend codex can be found: a real one on this machine is never called (both Macs share this process).
        bin_dir = self.root / 'bin'; bin_dir.mkdir(); self.cli = bin_dir / 'codex'; self.cli.write_text(CLI); self.cli.chmod(0o755)
        self.env = {k: os.environ.get(k) for k in ('PATH', 'ZOOK_NO_INTRO', 'ZOOK_SHELL_ENV')}
        os.environ.update(PATH=str(bin_dir) + os.pathsep + '/usr/bin:/bin', ZOOK_NO_INTRO='1', ZOOK_SHELL_ENV='0')
        self.a, self.b = Mac(self.root / 'a'), Mac(self.root / 'b')

    def tearDown(self):
        self.a.close(); self.b.close()
        for k, v in self.env.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        self.temp.cleanup()

    def wait_idle(self, mac):
        end = time.time() + 15
        while time.time() < end:
            with mac.store.lock:
                if not any(j['status'] == 'running' for j in mac.store.data['jobs']): return
            time.sleep(0.1)
        raise AssertionError('still answering')

    def write(self, mac, bot_id, text):
        with mac.store.lock:
            bot = mac.store.find('bots', bot_id)
            bot['messages'].append(dict(id=m.ID(), role='user', content=text, status='completed', createdAt=m.NOW())); mac.store.save()

    def test_the_mac_that_takes_a_phone_message_has_the_other_macs_last_words(self):
        bot = self.a.req('POST', '/api/bots', {'name': '企劃', 'provider': 'codex'})[1]
        self.write(self.a, bot['id'], '在辦公室說的第一句')
        for mac, how in ((self.a, 'merge'), (self.b, 'replace')): self.assertEqual(mac.req('POST', '/api/sync', {'folder': str(self.folder), 'join': how})[0], 200)
        self.write(self.a, bot['id'], '辦公室關機前最後一句')
        self.a.req('POST', '/api/sync/now', {})  # A wrote it into the folder; B has not had its half-minute round yet
        self.assertNotIn('辦公室關機前最後一句', self.b.said(bot['id']))
        self.b.phone('POST', '/api/chat', {'botId': bot['id'], 'content': '從手機接著問', 'clientId': 'c1'})
        said = self.b.said(bot['id'])
        self.assertIn('辦公室關機前最後一句', said)
        self.assertLess(said.index('辦公室關機前最後一句'), said.index('從手機接著問'))
        self.wait_idle(self.b)
        self.assertTrue(Path(str(self.cli) + '.called').exists(), 'answered by the pretend CLI')

    def test_the_phone_message_goes_into_the_conversation_the_phone_has_open(self):
        bot = self.a.req('POST', '/api/bots', {'name': '企劃', 'provider': 'codex'})[1]
        self.write(self.a, bot['id'], 'OLD-topic')
        for mac, how in ((self.a, 'merge'), (self.b, 'replace')): self.assertEqual(mac.req('POST', '/api/sync', {'folder': str(self.folder), 'join': how})[0], 200)
        self.assertEqual(self.a.req('POST', '/api/mobile/bots/%s/chats' % bot['id'], {'new': True})[0], 200)  # A starts a new conversation
        self.write(self.a, bot['id'], 'NEW-topic'); self.a.req('POST', '/api/sync/now', {})
        with self.a.store.lock: open_on_a = self.a.store.find('bots', bot['id'])['chatId']
        self.b.phone('POST', '/api/chat', {'botId': bot['id'], 'content': '手機的追問', 'clientId': 'phone-msg-0003', 'chatId': open_on_a})
        self.wait_idle(self.b)
        self.assertEqual(self.b.said(bot['id']), ['NEW-topic', '手機的追問', 'reply'])
        with self.b.store.lock: old_chat = next(c['id'] for c in self.b.store.find('bots', bot['id'])['chats'] if c['id'] != open_on_a)
        def now_on_b():
            with self.b.store.lock: found = self.b.store.find('bots', bot['id']); return found['chatId'], sorted(c['id'] for c in found['chats'])
        before = now_on_b()
        # The phone's id never makes a conversation (#190): one not here yet, the same id in other letters (one file on the Mac's
        # disk), or a blank message switches and makes nothing.
        for n, (chat, content) in enumerate((('fresh0123456789', '新話題'), (old_chat.upper(), '大寫'), (old_chat, '   '), (123, '不是字串'))):
            status, out = self.b.phone('POST', '/api/chat', {'botId': bot['id'], 'content': content, 'clientId': 'never-made-%04d' % n, 'chatId': chat})
            self.assertIn(status, (400, 409), out); self.assertEqual(now_on_b(), before, chat)
        # Refused for another reason after the switch (a photo that is not there): switched back.
        status, out = self.b.phone('POST', '/api/chat', {'botId': bot['id'], 'content': '附照片', 'attachments': ['nophoto01'], 'clientId': 'never-made-0008', 'chatId': old_chat})
        self.assertIn(status, (400, 409), out); self.assertEqual(now_on_b(), before)
        self.assertIn('還沒同步到這台 Mac', self.b.phone('POST', '/api/chat', {'botId': bot['id'], 'content': '新話題', 'clientId': 'never-made-0009', 'chatId': 'fresh0123456789'})[1]['error'])
        # The same message again (its answer was lost): taken once, nothing switched.
        status, again = self.b.phone('POST', '/api/chat', {'botId': bot['id'], 'content': '手機的追問', 'clientId': 'phone-msg-0003', 'chatId': old_chat})
        self.assertEqual((status, again.get('duplicate')), (202, True)); self.assertEqual(now_on_b(), before)
        # Still answering in one conversation: a message for another is refused, and nothing is switched.
        with self.b.store.lock: self.b.store.data['jobs'].append(dict(id='busy1', botId=bot['id'], status='running', createdAt=m.NOW()))
        status, out = self.b.phone('POST', '/api/chat', {'botId': bot['id'], 'content': '換回去', 'clientId': 'busy-msg-0005', 'chatId': old_chat})
        with self.b.store.lock: self.b.store.data['jobs'] = [j for j in self.b.store.data['jobs'] if j['id'] != 'busy1']
        self.assertEqual(status, 409, out); self.assertEqual(now_on_b(), before)
        # This Mac's own window names no conversation to open: a chatId from it is ignored.
        self.b.req('POST', '/api/chat', {'botId': bot['id'], 'content': '視窗', 'clientId': 'window-msg-06', 'chatId': old_chat}); self.wait_idle(self.b)
        self.assertEqual(now_on_b()[0], before[0])
        # A conversation deleted here does not come back from a phone that still shows it.
        self.assertEqual(self.b.req('DELETE', '/api/bots/%s/chats/%s' % (bot['id'], old_chat))[0], 200)
        status, out = self.b.phone('POST', '/api/chat', {'botId': bot['id'], 'content': '晚到的', 'clientId': 'deleted-msg-07', 'chatId': old_chat})
        self.assertEqual(status, 409, out); self.assertNotIn(old_chat, now_on_b()[1])

    def test_without_sync_a_phone_message_reads_no_folder(self):
        bot = self.b.req('POST', '/api/bots', {'name': '企劃', 'provider': 'codex'})[1]
        rounds = []
        real = m.sync_pass; m.sync_pass = lambda app: rounds.append(app) or real(app)  # looked up by name when called: count the calls
        try: self.b.phone('POST', '/api/chat', {'botId': bot['id'], 'content': '你好', 'clientId': 'c2'})
        finally: m.sync_pass = real
        self.assertEqual(rounds, [])
        self.assertNotIn('sync', self.b.store.data)  # nothing about syncing written down either


class ClosingSyncTest(unittest.TestCase):
    def test_zook_syncs_once_more_as_it_closes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve(); folder = root / 'cloud'; folder.mkdir(); (root / 'assets').mkdir(); (root / 'assets/index.html').write_text('x')
            env = dict(os.environ, ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0', ZOOK_SECRETS_DIR=str(root))
            proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(root / 'data'), '--assets', str(root / 'assets')], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
            try:
                ready = json.loads(proc.stdout.readline())
                def req(method, path, body=None):
                    conn = http.client.HTTPConnection('127.0.0.1', ready['port'], timeout=15)
                    conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + ready['token']})
                    resp = conn.getresponse(); out = json.loads(resp.read()); conn.close(); return resp.status, out
                self.assertEqual(req('POST', '/api/sync', {'folder': str(folder)})[0], 200)
                bot = req('POST', '/api/bots', {'name': '關機前才建的', 'provider': 'codex'})[1]
                self.assertEqual(bot['name'], '關機前才建的')
            finally:
                proc.terminate(); proc.wait(timeout=30); proc.stdout.close(); proc.stderr.close()
            written = [json.loads(p.read_text(encoding='utf-8')) for p in folder.glob('zook-sync-*.json')]
            self.assertEqual(len(written), 1)
            self.assertIn('bots:' + bot['id'], written[0]['items'])


if __name__ == '__main__': unittest.main()
