# -*- coding: utf-8 -*-
"""A phone paired with two Macs (#414): the Mac that takes a phone's message syncs first, so it has what the other Mac wrote
last, and Zook syncs once more as it closes. With 多台 Mac 同步 off nothing changes."""
import base64, hashlib, http.client, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, time, unittest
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
        # #458: a reply may still be writing into the folder as it is removed ("Directory not empty"): try again, then leave it.
        for _ in range(30):
            shutil.rmtree(self.temp.name, ignore_errors=True)
            if not os.path.exists(self.temp.name): break
            time.sleep(0.1)
        try: self.temp.cleanup()  # whatever is left; a folder already gone is fine
        except OSError: pass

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

    # What you see is what you send (#190, decided 2026-12-10): the phone names the conversation on its screen and its last message;
    # the Mac compares them with its open conversation where the message is written in, and refuses when they differ. It never
    # opens, switches to or makes another conversation.
    def screen(self, mac, bot_id):
        view = mac.phone('GET', '/api/mobile/bots/' + bot_id)[1]
        with mac.store.lock: self.assertEqual(view['openChatId'], mac.store.find('bots', bot_id)['chatId'])  # said apart from the list of 50
        return dict(chatId=view['openChatId'], lastId=view['messages'][-1]['id'] if view['messages'] else '')

    def everywhere(self, mac, bot_id):
        with mac.store.lock:
            bot = mac.store.find('bots', bot_id)
            return bot['chatId'], {c['id']: [x['content'] for x in (bot['messages'] if c['id'] == bot['chatId'] else c.get('messages') or [])] for c in bot['chats']}

    def two_macs(self):
        bot = self.a.req('POST', '/api/bots', {'name': '企劃', 'provider': 'codex'})[1]
        self.write(self.a, bot['id'], 'OLD-薪資討論')
        self.assertEqual(self.a.req('POST', '/api/bots/%s/chats' % bot['id'], {})[0], 201)
        self.write(self.a, bot['id'], 'NEW-給客戶的信')
        for mac, how in ((self.a, 'merge'), (self.b, 'replace')): self.assertEqual(mac.req('POST', '/api/sync', {'folder': str(self.folder), 'join': how})[0], 200)
        with self.a.store.lock: shown = self.a.store.find('bots', bot['id'])['chatId']
        self.assertEqual(self.b.phone('POST', '/api/mobile/bots/%s/chats' % bot['id'], {'chatId': shown})[0], 200)
        return bot['id']

    def refused(self, bot_id, body):
        status, out = self.b.phone('POST', '/api/chat', dict(body, botId=bot_id)); self.wait_idle(self.b)
        self.assertEqual((status, out.get('error')), (409, m.MOBILE_MOVED))
        self.assertFalse(any(body['content'] in said for said in self.everywhere(self.b, bot_id)[1].values()), 'written into no conversation')

    def test_the_conversation_deleted_on_the_other_mac_takes_no_message(self):
        bot_id = self.two_macs(); shown = self.screen(self.b, bot_id)
        self.assertEqual(self.a.req('DELETE', '/api/bots/%s/chats/%s' % (bot_id, shown['chatId']))[0], 200); self.a.req('POST', '/api/sync/now', {})
        self.refused(bot_id, dict(shown, content='好，照這樣寄出', clientId='deleted-0001'))  # B syncs first, and its open one is another now

    def test_a_message_never_follows_words_the_phone_has_not_shown(self):
        bot_id = self.two_macs()
        self.write(self.b, bot_id, 'B-方案乙'); self.b.req('POST', '/api/sync/now', {}); time.sleep(0.05)
        shown = self.screen(self.b, bot_id)
        self.write(self.a, bot_id, 'A-方案甲：全部取消'); self.a.req('POST', '/api/sync/now', {})
        self.refused(bot_id, dict(shown, content='好，就照這個做', clientId='both-wrote-02'))
        self.assertEqual(self.everywhere(self.b, bot_id)[1][shown['chatId']][-1], 'A-方案甲：全部取消')  # now on the screen after a refresh
        status, out = self.b.phone('POST', '/api/chat', dict(self.screen(self.b, bot_id), botId=bot_id, content='看過了，照甲', clientId='both-wrote-03'))
        self.assertEqual(status, 202, out); self.wait_idle(self.b)
        self.assertEqual(self.b.said(bot_id)[-3:], ['A-方案甲：全部取消', '看過了，照甲', 'reply'])

    def test_any_other_conversation_named_opens_and_makes_none(self):
        bot = self.b.req('POST', '/api/bots', {'name': '企劃', 'provider': 'codex'})[1]
        self.write(self.b, bot['id'], 'OLD-topic')
        with self.b.store.lock: old = self.b.store.find('bots', bot['id'])['chatId']
        self.assertEqual(self.b.phone('POST', '/api/mobile/bots/%s/chats' % bot['id'], {'new': True})[0], 200)
        before = self.everywhere(self.b, bot['id'])
        for n, chat in enumerate((old, old.upper(), 'fresh0123456789', 123, None)):
            self.refused(bot['id'], dict(chatId=chat, lastId='', content='追問%d' % n, clientId='other-msg-%04d' % n))
        self.assertEqual(self.everywhere(self.b, bot['id']), before)
        self.b.phone('POST', '/api/chat', {'botId': bot['id'], 'content': '舊版手機', 'clientId': 'older-phone-01'}); self.wait_idle(self.b)  # names none: as before
        self.assertEqual(self.b.said(bot['id']), ['舊版手機', 'reply'])

    def test_messages_waiting_in_line_are_not_the_last_one_shown(self):
        bot = self.b.req('POST', '/api/bots', {'name': '企劃', 'provider': 'codex'})[1]
        self.write(self.b, bot['id'], 'TOPIC')
        with self.b.store.lock: self.b.store.data['jobs'].append(dict(id='busy1', botId=bot['id'], chatId=self.b.store.find('bots', bot['id'])['chatId'], status='running', createdAt=m.NOW()))
        self.assertEqual(self.b.phone('POST', '/api/chat', dict(self.screen(self.b, bot['id']), botId=bot['id'], content='第一則等待', clientId='queued-msg-01'))[1].get('queued'), True)
        view = self.b.phone('GET', '/api/mobile/bots/' + bot['id'])[1]
        self.assertEqual(view['messages'][-1]['status'], 'queued')  # on the screen, but not in the conversation yet: the phone skips it
        shown = dict(chatId=next(c['id'] for c in view['chats'] if c['open']), lastId=[x for x in view['messages'] if x['status'] != 'queued'][-1]['id'])
        self.assertEqual(self.b.phone('POST', '/api/chat', dict(shown, botId=bot['id'], content='第二則等待', clientId='queued-msg-02'))[1].get('queued'), True)
        with self.b.store.lock: self.b.store.data['jobs'] = [j for j in self.b.store.data['jobs'] if j['id'] != 'busy1']

    def test_refused_after_saying_accepted_the_phone_hears_it_did_not_go(self):
        bot = self.b.req('POST', '/api/bots', {'name': '企劃', 'provider': 'codex'})[1]
        self.write(self.b, bot['id'], 'TOPIC'); shown = self.screen(self.b, bot['id'])
        self.write(self.b, bot['id'], '在 Mac 上剛打的')
        real = m.send_order_wait; m.send_order_wait = lambda app, body: (time.sleep(m.SEND_ANSWER_WAIT + 0.6), real(app, body))[1]
        try: first = self.b.phone('POST', '/api/chat', dict(shown, botId=bot['id'], content='晚到的', clientId='late-msg-0001'))
        finally: m.send_order_wait = real
        self.assertEqual(first, (202, {'accepted': True}))
        time.sleep(1.0); self.wait_idle(self.b)
        self.assertEqual(self.b.said(bot['id']), ['TOPIC', '在 Mac 上剛打的'], 'nothing written, not even a note')
        status, again = self.b.phone('POST', '/api/chat', dict(shown, botId=bot['id'], content='晚到的', clientId='late-msg-0001'))
        self.assertEqual((status, again.get('error')), (409, m.MOBILE_MOVED))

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

    def test_the_phone_is_cut_off_before_the_last_sync(self):
        # No phone message may come in after the last words went out to the other Macs.
        code = (SERVER.parent / 'zook/handler.py').read_text(encoding='utf-8')
        stop, last = code.index('app.stop_remote()'), code.index('sync_within(app, 10)')
        self.assertLess(stop, last)


if __name__ == '__main__': unittest.main()
