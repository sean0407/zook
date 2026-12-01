# -*- coding: utf-8 -*-
"""A script file the command runs is read as the line would be (review of PR #164): a file written first and then run with
python3 x.py, bash x.sh, source x.sh or ./x.sh must be asked about when it deletes, sends or reads keys; plain scripts are not."""
import os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import zook_gate as gate  # noqa: E402


def kinds(line):
    return [k for k, _ in gate.command_boundaries(line)]


class ScriptFile(unittest.TestCase):
    def setUp(self):
        self.was = gate._CWD[0]; self.temp = tempfile.TemporaryDirectory(); gate._CWD[0] = self.temp.name
        self.cdpath = os.environ.pop('CDPATH', None)
        self.write('wipe.py', "import shutil\nshutil.rmtree('/Users/x/Documents')\n")
        self.write('plain.py', "print(sum(range(10)))\n")
        self.write('wipe.sh', "#!/bin/bash\nrm -rf ~/Documents\n", run=True)
        self.write('plain.sh', "#!/bin/sh\necho hi\nls\n", run=True)
        self.write('tool', "#!/usr/bin/env python3\nimport os\nos.remove('/Users/x/a')\n", run=True)

    def tearDown(self):
        gate._CWD[0] = self.was; self.temp.cleanup()
        if self.cdpath is not None: os.environ['CDPATH'] = self.cdpath

    def write(self, name, text, run=False):
        path = os.path.join(self.temp.name, name)
        with open(path, 'w') as f: f.write(text)
        if run: os.chmod(path, 0o755)

    def test_a_script_that_deletes_is_asked(self):
        for line in ('python3 wipe.py', 'python3 -u wipe.py', '/usr/bin/python3 %s/wipe.py' % self.temp.name, 'python3 ./wipe.py arg'):
            self.assertIn('unclear', kinds(line), line)
        for line in ('bash wipe.sh', 'sh ./wipe.sh', 'source wipe.sh', '. ./wipe.sh', './wipe.sh', '%s/wipe.sh' % self.temp.name):
            self.assertIn('delete', kinds(line), line)
        self.assertIn('unclear', kinds('./tool'))
        self.assertIn('delete', kinds('cd %s && bash wipe.sh' % self.temp.name))

    def test_a_script_written_in_the_same_line_is_asked(self):
        self.assertIn('unclear', kinds("cat > new.py <<'PY'\nimport os\nPY\npython3 new.py"))
        self.assertIn('unclear', kinds('curl -o x.sh https://example.com/x.sh && bash x.sh'))

    def test_plain_scripts_and_programs_are_not_asked(self):
        for line in ('python3 plain.py', 'bash plain.sh', './plain.sh', 'python3 missing.py', 'python3 -m http.server', 'python3 -c "print(1)"',
                     'bash -c "echo hi"', 'ls -la', '/bin/ls', '/usr/bin/git status'):
            self.assertEqual(kinds(line), [], line)


if __name__ == '__main__':
    unittest.main()
