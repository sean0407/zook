# -*- coding: utf-8 -*-
"""zook-remote on its own: built from source here, with this test standing in for the relay and for Zook's backend.
A phone's connection is closed only when Zook says it does not know the phone (the phone then deletes its pairing), a connection
that never says anything gives its place back, the pairing link is read from standard input, and a damaged identity file is kept."""
import base64, hashlib, json, os, shutil, socket, struct, subprocess, tempfile, threading, time, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SWIFTC = '/usr/bin/swiftc'
SOURCES = [str(ROOT / 'native/remote/RemoteCore.swift'), str(ROOT / 'native/remote/main.swift')]


class Relay:
    """Takes the Mac side's WebSocket and speaks the relay's messages to it."""
    def __init__(self):
        self.listener = socket.socket(); self.listener.bind(('127.0.0.1', 0)); self.listener.listen(4)
        self.url = 'ws://127.0.0.1:%d' % self.listener.getsockname()[1]
        self.sock, self.got, self.ready = None, [], threading.Event()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            self.sock, _ = self.listener.accept(); head = b''
            while b'\r\n\r\n' not in head: head += self.sock.recv(4096)
            key = next(line.split(b':', 1)[1].strip() for line in head.split(b'\r\n') if line.lower().startswith(b'sec-websocket-key'))
            accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
            self.sock.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + b'\r\n\r\n')
            self.ready.set()
            while True:
                kind, size = self.take(2); kind &= 15; size &= 127
                if size == 126: size = struct.unpack('>H', self.take(2))[0]
                elif size == 127: size = struct.unpack('>Q', self.take(8))[0]
                mask = self.take(4); data = bytes(b ^ mask[i % 4] for i, b in enumerate(self.take(size)))
                if kind == 1: self.got.append(json.loads(data))
                elif kind == 9: self.frame(10, data)
        except (OSError, EOFError): pass

    def take(self, count):
        data = b''
        while len(data) < count:
            more = self.sock.recv(count - len(data))
            if not more: raise EOFError
            data += more
        return data

    def frame(self, kind, data): self.sock.sendall(bytes([128 | kind]) + (bytes([len(data)]) if len(data) < 126 else b'\x7e' + struct.pack('>H', len(data))) + data)
    def send(self, message): self.frame(1, json.dumps(message).encode())

    def greet(self, conn, device):
        hello = dict(v=1, device=device, nonce=base64.b64encode(b'n' * 16).decode())
        self.send({'c': conn, 'd': 'H' + base64.b64encode(json.dumps(hello).encode()).decode()})

    def heard(self, conn): return ['closed' if m.get('event') == 'close' else 'answered' for m in self.got if m.get('c') == conn]

    def close(self):
        for s in (self.sock, self.listener):
            if s: s.close()


class Backend:
    """Zook's own side: which phones are paired, or no usable answer (status 500)."""
    def __init__(self):
        backend = self; self.devices, self.status = [], 200

        class Handler(BaseHTTPRequestHandler):
            def answer(self):
                self.rfile.read(int(self.headers.get('Content-Length') or 0))
                if self.path.endswith('/status'): code, body = 200, dict(enabled=True, devices=[d['id'] for d in backend.devices])
                else: code, body = backend.status, dict(list=backend.devices) if backend.status == 200 else dict(error='x')
                raw = json.dumps(body).encode()
                self.send_response(code); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
            do_GET = do_POST = answer
            def log_message(self, *args): pass

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler); self.url = 'http://127.0.0.1:%d' % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self): self.server.shutdown(); self.server.server_close()


@unittest.skipUnless(os.path.exists(SWIFTC) and shutil.which('xcrun'), 'no swiftc on this machine')
class RemoteProgram(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(); cls.tool = os.path.join(cls.temp.name, 'zook-remote')
        env = dict(os.environ, CLANG_MODULE_CACHE_PATH=os.path.join(cls.temp.name, 'mc'))
        made = subprocess.run([SWIFTC, '-swift-version', '5', '-framework', 'AppKit', '-framework', 'CoreImage'] + SOURCES + ['-o', cls.tool], capture_output=True, text=True, timeout=600, env=env)
        if made.returncode: cls.temp.cleanup(); raise AssertionError(made.stderr[-3000:])

    @classmethod
    def tearDownClass(cls): cls.temp.cleanup()

    def folder(self):
        folder = tempfile.mkdtemp(dir=self.temp.name)
        return folder

    def info(self, folder):
        out = subprocess.run([self.tool, 'info', '--state-dir', folder], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def host(self):
        relay, backend = Relay(), Backend()
        proc = subprocess.Popen([self.tool, 'host', '--state-dir', self.folder(), '--relay', relay.url, '--backend', backend.url, '--token-stdin'],
                                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        proc.stdin.write(b'token\n'); proc.stdin.close()
        def stop():
            if proc.poll() is None: proc.kill()
            proc.wait(10); relay.close()
            if backend.server: backend.close()
        self.addCleanup(stop)
        self.assertTrue(relay.ready.wait(15), 'the Mac side did not connect')
        return relay, backend, proc

    def until(self, check, seconds=8):
        end = time.time() + seconds
        while time.time() < end and not check(): time.sleep(0.05)
        return check()

    def phone(self): return dict(id='a' * 32, publicKey=self.info(self.folder())['publicKey'])

    def test_known_and_unknown_phones(self):
        relay, backend, _ = self.host(); backend.devices = [self.phone()]
        for conn, device in (('known', 'a' * 32), ('other', 'b' * 32)): relay.send({'c': conn, 'event': 'open'}); relay.greet(conn, device)
        self.assertTrue(self.until(lambda: relay.heard('known') and relay.heard('other')))
        self.assertEqual((relay.heard('known'), relay.heard('other')), (['answered'], ['closed']))

    def test_no_answer_from_zook_is_not_a_refusal(self):
        relay, backend, _ = self.host(); backend.devices = [self.phone()]; backend.status = 500
        for conn in ('waiting', 'silent'): relay.send({'c': conn, 'event': 'open'})
        relay.greet('waiting', 'a' * 32)
        self.assertTrue(self.until(lambda: relay.heard('silent'), 20), 'a connection that says nothing gives its place back')
        self.assertEqual(relay.heard('silent'), ['closed'])
        self.assertEqual(relay.heard('waiting'), [])  # longer than the 15 seconds, and still waiting
        backend.status = 200
        self.assertTrue(self.until(lambda: relay.heard('waiting'))); self.assertEqual(relay.heard('waiting'), ['answered'])

    def test_zook_gone_ends_the_program_without_a_refusal(self):
        relay, backend, proc = self.host(); backend.close(); backend.server = None
        relay.send({'c': 'phone', 'event': 'open'}); relay.greet('phone', 'a' * 32)
        self.assertEqual(proc.wait(30), 0)
        self.assertEqual(relay.heard('phone'), [])

    def test_damaged_identity_is_kept(self):
        folder = self.folder(); path = Path(folder, 'remote-host.json'); first = self.info(folder)
        self.assertEqual(self.info(folder), first); self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(os.listdir(folder), ['remote-host.json'])  # nothing left over from writing it
        half = path.read_bytes()[:90]; path.write_bytes(half)
        second = self.info(folder); self.assertNotEqual(second, first); self.assertEqual(self.info(folder), second)
        kept = list(Path(folder).glob('remote-host.damaged-*.json'))
        self.assertEqual([p.read_bytes() for p in kept], [half])

    def test_qr_text_comes_from_standard_input(self):
        out = subprocess.run([self.tool, 'qr'], input=b'zook://pair?d=abc', capture_output=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr); self.assertTrue(out.stdout.startswith(b'\x89PNG'))
        self.assertNotEqual(subprocess.run([self.tool, 'qr'], input=b'', capture_output=True, timeout=60).returncode, 0)


if __name__ == '__main__': unittest.main()
