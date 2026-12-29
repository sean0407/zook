# -*- coding: utf-8 -*-
"""An install says how much it has downloaded and how long it has run (0.25.112): the CLIs print nothing meanwhile, and a slow line looked like a hang."""
import http.server, os, pathlib, re, subprocess, threading, time, unittest

SOURCE = pathlib.Path(__file__).resolve().parents[1] / 'backend/zook/dlmeter.py'
Z = dict(re=re, subprocess=subprocess, threading=threading, time=time)
exec(compile(SOURCE.read_text(encoding='utf-8'), str(SOURCE), 'exec'), Z)


class Slow(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args): pass

    def do_GET(self):
        self.send_response(200); self.end_headers()
        try:
            for _ in range(200): self.wfile.write(b'x' * 100_000); self.wfile.flush(); time.sleep(0.05)
        except OSError: pass


class DownloadMeterTest(unittest.TestCase):
    def test_only_the_install_and_what_it_started_is_counted(self):
        listing = '    1     0\n  100     1\n  101   100\n  102   101\n  200     1\n  201   200\n'
        self.assertEqual(Z['dl_tree'](listing, {100}), {100, 101, 102})
        self.assertEqual(Z['dl_tree']('    1     0\n  102     1\n  103   102\n', {100, 101, 102}), {102, 103})  # its starter ended: still counted
        self.assertEqual(Z['dl_tree']('    1     0\n', {100}), set())

    def test_names_with_dots_and_commas(self):
        self.assertEqual(Z['dl_received'](',bytes_in,\ncurl.93968,1742216,\n2.1.358.77,5,\nodd, name.88,9,\n'), {93968: 1742216, 77: 5, 88: 9})

    def test_a_program_that_ended_keeps_what_it_received(self):
        meter = Z['DownloadMeter'](100); out = {'/bin/ps': '100 1\n101 100\n', '/usr/bin/nettop': 'curl.101,5000000,\nother.999,7,\n'}
        real, subprocess.run = subprocess.run, lambda args, **k: subprocess.CompletedProcess(args, 0, out[args[0]].encode())
        try:
            meter.look(); self.assertEqual(meter.shown['received'], 5000000)
            out.update({'/bin/ps': '100 1\n102 100\n', '/usr/bin/nettop': 'curl.102,1000,\n'}); meter.look()
            self.assertEqual(meter.shown['received'], 5001000)
            def broken(args, **k): raise OSError('no nettop')
            subprocess.run = broken; meter.started -= 65; meter.look()
            self.assertEqual(meter.shown['received'], 5001000); self.assertGreaterEqual(meter.shown['elapsed'], 65)  # the time goes on without it
        finally: subprocess.run = real

    @unittest.skipUnless(os.path.exists('/usr/bin/nettop'), 'needs macOS')
    def test_a_real_download_is_followed_until_it_ends(self):
        web = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Slow); threading.Thread(target=web.serve_forever, daemon=True).start()
        flow = type('Flow', (), {})(); flow.state = 'running'
        flow.proc = subprocess.Popen(['/bin/bash', '-c', '/usr/bin/curl -s -o /dev/null http://127.0.0.1:%d/; true' % web.server_port])
        try:
            Z['dl_watch'](flow); seen, end = [], time.time() + 30
            while time.time() < end and len([x for x in seen if x]) < 2:
                got = flow.meter.shown['received']
                if got not in seen: seen.append(got)
                time.sleep(0.1)
            self.assertGreater(seen[-1], 100_000); self.assertEqual(seen, sorted(seen))
        finally:
            flow.state = 'succeeded'; subprocess.run(['/usr/bin/pkill', '-P', str(flow.proc.pid)]); flow.proc.wait(timeout=10); web.shutdown(); web.server_close()


if __name__ == '__main__': unittest.main()
