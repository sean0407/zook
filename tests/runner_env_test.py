# -*- coding: utf-8 -*-
"""The test runner: finds what a test left running (also on Linux), does not wait when nothing is left, runs the tests
without the caller's API keys, and with --strict counts a file that only passed on its second run as failed."""
import importlib.util, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/run_tests.py'
spec = importlib.util.spec_from_file_location('zook_run_tests_env', str(SCRIPT))
runner = importlib.util.module_from_spec(spec); spec.loader.exec_module(runner)
KEYS = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'CLAUDE_CODE_OAUTH_TOKEN', 'OPENAI_API_KEY', 'CODEX_API_KEY',
        'XAI_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'CURSOR_API_KEY')
FLAKY = ('import pathlib, unittest\nclass T(unittest.TestCase):\n    def test_it(self):\n'
         '        seen = pathlib.Path(__file__).with_name("seen")\n        first = not seen.exists(); seen.write_text("1")\n        self.assertFalse(first)\n')


class Leftovers(unittest.TestCase):
    def test_finds_a_process_by_its_mark(self):
        mark = 'zt-selftest-%d' % os.getpid()
        child = subprocess.Popen([sys.executable, '-c', 'import time; print(1, flush=True); time.sleep(30)'],
                                 env=dict(os.environ, ZOOK_TEST_RUN=mark), stdout=subprocess.PIPE)
        self.addCleanup(child.stdout.close); self.addCleanup(child.wait); self.addCleanup(child.kill)
        child.stdout.readline()
        self.assertEqual([p for p, _ in runner.leftovers(mark)], [child.pid])
        self.assertIn('python', runner.leftovers(mark)[0][1].lower())
        self.assertEqual(runner.leftovers(mark[:-1]), [])  # a mark that only begins the same is another file's

    def test_nothing_left_means_no_waiting(self):
        with mock.patch.object(runner.time, 'sleep') as slept:
            self.assertEqual(runner.sweep('zt-selftest-nothing'), [])
        slept.assert_not_called()


class Command(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='zook-runner-'); self.addCleanup(self.tmp.cleanup); self.root = Path(self.tmp.name)
        (self.root / 'scripts').mkdir(); (self.root / 'tests').mkdir(); shutil.copy(str(SCRIPT), str(self.root / 'scripts'))

    def run_it(self, *args, **env):
        done = subprocess.run([sys.executable, str(self.root / 'scripts/run_tests.py'), *args], stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=120, env=dict(os.environ, **env))
        return done.returncode, done.stdout.decode('utf-8', 'replace')

    def test_api_keys_are_cleared(self):
        (self.root / 'tests/a_test.py').write_text(
            'import os, unittest\nclass T(unittest.TestCase):\n    def test_it(self):\n'
            '        self.assertEqual([k for k in %r if k in os.environ], [])\n' % (KEYS,), encoding='utf-8')
        code, out = self.run_it(**{k: 'not-a-real-key' for k in KEYS})
        self.assertEqual(code, 0, out)

    def test_flaky_passes_without_strict_and_fails_with_it(self):
        file = self.root / 'tests/a_test.py'; file.write_text(FLAKY, encoding='utf-8')
        code, out = self.run_it()
        self.assertEqual(code, 0, out); self.assertIn('不穩定', out)
        (self.root / 'tests/seen').unlink()
        code, out = self.run_it('--strict')
        self.assertEqual(code, 1, out); self.assertIn('FAILED: a_test', out)


if __name__ == '__main__': unittest.main()
