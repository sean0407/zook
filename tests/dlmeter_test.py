# -*- coding: utf-8 -*-
"""An install says how much it has downloaded and how long it has run (0.25.112): the CLIs print nothing meanwhile, and a slow line looked like a hang."""
import http.server, os, pathlib, re, subprocess, threading, time, unittest

SOURCE = pathlib.Path(__file__).resolve().parents[1] / 'backend/zook/dlmeter.py'
Z = dict(re=re, subprocess=subprocess, threading=threading, time=time)
exec(compile(SOURCE.read_text(encoding='utf-8'), str(SOURCE), 'exec'), Z)


SIZE = 8_000_000


class Slow(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass

    def do_GET(self):
        self.send_response(200); self.end_headers()
        try:
            for _ in range(80): self.wfile.write(b'x' * (SIZE // 80)); self.wfile.flush(); time.sleep(0.05)
        except OSError: pass


class DownloadMeterTest(unittest.TestCase):
    def test_only_the_install_and_what_it_started_is_counted(self):
        listing = '    1     0\n  100     1\n  101   100\n  102   101\n  200     1\n  201   200\n'
        self.assertEqual(Z['dl_tree'](listing, {100}), {100, 101, 102})
        self.assertEqual(Z['dl_tree']('    1     0\n  102     1\n  103   102\n', {100, 101, 102}), {102, 103})  # its starter ended: still counted
        self.assertEqual(Z['dl_tree']('    1     0\n', {100}), set())

    def test_connections_are_counted_and_not_the_sum_line_of_the_program(self):
        self.assertEqual(Z['dl_received'](',bytes_in,\ncurl.10320,150,\ntcp6 ::1.51837<->::1.443,70,\ntcp4 127.0.0.1:51836<->127.0.0.1:443,80,\n'),
                         {'tcp6 ::1.51837<->::1.443': 70, 'tcp4 127.0.0.1:51836<->127.0.0.1:443': 80})

    def test_a_connection_that_closed_keeps_what_it_received(self):
        meter = Z['DownloadMeter'](100); out = {'/bin/ps': '100 1\n101 100\n', '/usr/bin/nettop': 'curl.101,5000000,\ntcp4 a:1<->b:443,5000000,\n'}
        real, subprocess.run = subprocess.run, lambda args, **k: subprocess.CompletedProcess(args, 0, out[args[0]].encode())
        try:
            meter.look(); self.assertEqual(meter.shown['received'], 5000000)
            out.update({'/bin/ps': '100 1\n102 100\n', '/usr/bin/nettop': 'curl.102,1000,\ntcp4 a:2<->b:443,1000,\n'}); meter.look()
            self.assertEqual(meter.shown['received'], 5001000)
            def broken(args, **k): raise OSError('no nettop')
            subprocess.run = broken; meter.started -= 65; meter.look()
            self.assertEqual(meter.shown['received'], 5001000); self.assertGreaterEqual(meter.shown['elapsed'], 65)  # the time goes on without it
        finally: subprocess.run = real

    @unittest.skipUnless(os.path.exists('/usr/bin/nettop'), 'needs macOS')
    def test_a_real_download_is_followed_until_it_ends(self):
        # Two files one after the other by one program: the first connection is gone when the second one runs.
        web = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Slow); threading.Thread(target=web.serve_forever, daemon=True).start()
        flow = type('Flow', (), {})(); flow.state = 'running'; url = 'http://127.0.0.1:%d/' % web.server_port
        flow.proc = subprocess.Popen(['/usr/bin/curl', '-s', '-H', 'Connection: close', '-o', '/dev/null', url, '-o', '/dev/null', url])
        try:
            Z['dl_watch'](flow); seen = []
            while flow.proc.poll() is None: seen.append(flow.meter.shown['received']); time.sleep(0.1)
            self.assertEqual(seen, sorted(seen)); self.assertGreater(len(set(seen)), 3)
            self.assertGreater(seen[-1], 1.2 * SIZE); self.assertLess(seen[-1], 2.2 * SIZE)  # more than one connection ever had
            flow.state = 'succeeded'; time.sleep(Z['DL_EVERY'] + 0.7); ended = flow.meter.shown; time.sleep(Z['DL_EVERY'] + 0.3)
            self.assertIs(flow.meter.shown, ended)  # no more looks once the install is over
        finally:
            flow.state = 'succeeded'
            if flow.proc.poll() is None: flow.proc.terminate()
            flow.proc.wait(timeout=10); web.shutdown(); web.server_close()


if __name__ == '__main__': unittest.main()
