# -*- coding: utf-8 -*-
"""Stopping a reply also ends what its CLI started in a session of its own, and never a process that only has the same number."""
import importlib.util, os, signal, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
# A CLI that starts a command in a session of its own, says its number and waits.
CLI = ("import subprocess, sys, time\n"
       "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True, stdout=subprocess.DEVNULL)\n"
       "print(p.pid, flush=True); time.sleep(60)")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


M, R = load('zook_server_for_stop_left', SERVER), load('zook_runner_for_stop_left', SERVER.with_name('runner.py'))


class StopLeftGroupTest(unittest.TestCase):
    def setUp(self):
        self.cli = subprocess.Popen([sys.executable, '-c', CLI], stdout=subprocess.PIPE, start_new_session=True)
        self.child = int(self.cli.stdout.readline())
        self.table = {self.cli.pid: (os.getpid(), self.cli.pid, 'a'), self.child: (self.cli.pid, self.child, 'b')}
        for module in (M, R):  # the real list of processes where it can be read, else the same thing written out
            if not module.process_table(): patch = mock.patch.object(module, 'process_table', lambda: dict(self.table)); patch.start(); self.addCleanup(patch.stop)

    def tearDown(self):
        for pid in (self.child, self.cli.pid):
            try: os.kill(pid, signal.SIGKILL)
            except OSError: pass
        self.cli.wait(timeout=5); self.cli.stdout.close()

    def running(self, pid):
        try: os.kill(pid, 0); return True
        except OSError: return False

    def gone(self):
        end = time.time() + 8
        while time.time() < end and self.running(self.child): time.sleep(0.05)
        return not self.running(self.child)

    def test_a_command_in_its_own_session_ends_too(self):
        M.terminate_tree(self.cli); self.assertTrue(self.gone())

    def test_the_same_under_a_runner(self):
        with tempfile.TemporaryDirectory() as folder:
            run = R.Run(dict(dir=folder)); run.proc, run.group = self.cli, self.cli.pid
            run.stop('stopped'); self.assertTrue(self.gone())

    def test_closing_an_idle_cli_leaves_it(self):
        M.terminate_tree(self.cli, False); self.cli.wait(timeout=5); time.sleep(0.3); self.assertTrue(self.running(self.child))

    def test_a_number_used_again_is_left_alone(self):
        left = {self.child: 'started at another time'}
        M.signal_left(left, signal.SIGKILL); run = R.Run(dict(dir='/x')); run.left = left; run.kill_left(signal.SIGKILL)
        time.sleep(0.3); self.assertTrue(self.running(self.child))

    def test_only_what_the_cli_started_is_found(self):
        table = {10: (1, 10, 'a'), 11: (10, 10, 'b'), 12: (11, 12, 'c'), 13: (12, 12, 'd'), 14: (1, 14, 'e'), 15: (14, 14, 'f')}
        with mock.patch.object(M, 'process_table', lambda: table): self.assertEqual(M.left_group(10, 10), {12: 'c', 13: 'd'})


if __name__ == '__main__': unittest.main()
