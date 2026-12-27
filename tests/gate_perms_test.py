# -*- coding: utf-8 -*-
"""Permissions changed all the way down a wide folder (the home folder, one above it, its everyday folders) are asked, and the card
names it; a project's own folders are not. And a key's place in an extra Antigravity account's home reads as ~/.ssh/… (#442).
Read with a made-up HOME, never run."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

FAKE = os.path.realpath(tempfile.mkdtemp(prefix='zook-perms-home-'))
os.environ['HOME'] = FAKE  # before the gate is read: its ~ is this folder
os.environ.pop('CDPATH', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import zook_gate as gate  # noqa: E402

for folder in ('Documents/proj/sub', 'Desktop', 'Library/LaunchAgents', 'Code/app/src', 'work/sub'): os.makedirs(os.path.join(FAKE, folder))


def system(line): return [t for k, t in gate.command_boundaries(line) if k == 'system']


class GatePerms(unittest.TestCase):
    def setUp(self):
        self.was = gate._CWD[0]; gate._CWD[0] = FAKE + '/work'

    def tearDown(self):
        gate._CWD[0] = self.was

    def asked(self, line, *shown):
        found = system(line)
        self.assertTrue(found, line)
        for word in shown: self.assertIn(word, ' '.join(found), line)

    def test_wide_folders_are_asked_and_named(self):
        for line, shown in (
                ('chmod -R 777 ~', '家目錄'), ('chmod -R 777 ~/', '家目錄'), ('chmod -R 777 $HOME', '家目錄'), ('chmod -R 777 "${HOME}"', '家目錄'),
                ('chmod -R 777 ' + FAKE, '家目錄'), ('cd ~ && chmod -R 777 .', '家目錄'), ('cd ~; chmod -R 777 .', '家目錄'), ('cd ~ && chmod -R 777 ./*', '~/*'),
                ('chmod -R 777 ..', '家目錄'), ('chmod -R 777 ~/*', '~/*'), ('chmod -R 777 ~/.*', '~/.*'), ('chmod -R 777 ~/D*', '~/D*'), ('chmod -R 777 /', ' / '),
                ('chmod -R 777 /*', '/*'), ('chmod -R 777 /Users', '/Users'), ('chmod -R 777 /Users/*', '/Users/*'), ('chmod -R 777 ~/Library', '~/Library'),
                ('chmod -R 777 ~/Documents', '~/Documents'), ('chmod -R 777 ~/documents/', '~/documents'), ('chmod -R 777 ~/Documents/*', '~/Documents/*'),
                ('cd ~/Documents && chmod -R 777 *', '~/Documents/*'), ('cd ~ && chmod -R 777 Desktop', '~/Desktop'), ('D=~; chmod -R 777 "$D"', '家目錄'),
                ('for d in ~/Music ~/x; do chmod -R 777 "$d"; done', '~/Music'), ('chmod -R 777 ~/{Movies,x}', '~/Movies')):
            self.asked(line, shown)
        for name in ('Desktop', 'Downloads', 'Pictures', 'Movies', 'Music', 'Public'): self.asked('chmod -R go-rwx ~/' + name, '~/' + name)

    def test_every_way_to_say_recursive_and_every_program(self):
        for line in ('chmod -Rv 777 ~', 'chmod -vR 777 ~', 'chmod -v -R 777 ~', 'chmod --recursive 777 ~', 'chmod 777 -R ~', 'chmod 777 ~ -R', 'chmod -R -- 777 ~',
                     'chmod -R -w ~', 'chmod -RN ~', 'chmod -R +a "everyone deny write" ~', 'chmod -R --reference=a.txt ~', 'chmod -R --reference a.txt ~', 'gchmod -R 777 ~',
                     'chown -R me:staff ~', 'chown -RH me ~', 'chgrp -R staff ~', 'chflags -R hidden ~', '/bin/chmod -R 777 ~', 'sudo chmod -R 777 ~', 'env chmod -R 777 ~',
                     "bash -c 'chmod -R 777 ~'", 'true && chmod -R 777 ~'):
            self.asked(line, '家目錄')
        self.asked('chown -R me ~', '擁有者'); self.asked('chflags -R hidden ~', '檔案旗標')

    def test_a_place_not_known_is_asked(self):
        for line in ('chmod -R 777 "$X"', 'chmod -R 777 "$X/a"', 'chmod -R -w "$X" a', 'chmod -RN "$X"', 'chmod -R 777 $(cat where.txt)', 'cd "$X" && chmod -R 777 .',
                     'ls -d ~ | xargs chmod -R 777', 'ls -d ~ | xargs -I{} chmod -R 777 {}'):
            self.asked(line)
            self.assertNotIn('$', ' '.join(system(line)), line)

    def test_home_and_a_system_folder_are_both_named_once(self):
        found = ' '.join(system('chmod -R 777 ~ /usr/local'))
        self.assertIn('家目錄', found); self.assertEqual(found.count('/usr/local'), 1, found)
        self.assertEqual(len(system('chmod -R 777 /usr/local')), 1)
        self.assertEqual(len(system('chmod 777 /usr/local/bin/x')), 1)  # a system folder is asked with or without -R

    def test_a_project_is_not_asked(self):
        for line in ('chmod -R u+w sub', 'chmod -R u+w .', 'chmod -R u+w *', 'chmod -R u+w ./*', 'chmod -R 755 ~/Documents/proj', 'chmod -R 755 ~/Documents/proj/*', 'chmod -R 755 ~/Code/app',
                     'cd ~/Code/app && chmod -R u+w .', 'cd ~/Code/app && chmod -R u+w src', 'D=sub; chmod -R u+w "$D"',
                     'chmod 700 ~', 'chmod 755 ~/Documents', 'chmod +x a.sh', 'chmod u+w ~/Documents/a.txt', 'chflags hidden ~/Documents/a.txt', 'chmod -- 755 -R'):
            self.assertEqual(gate.command_boundaries(line), [], line)
        for line in ('chmod -R "$MODE" sub', 'chown -R "$USER" sub', 'chmod 644 "$X"'):  # asked before for a place not known, not as a wide folder
            self.assertEqual(system(line), [], line)


class MirroredHome(unittest.TestCase):
    """The check run as an extra Antigravity account runs it: HOME is the account's folder in Zook's data."""

    def said(self, *lines):
        data = os.path.join(FAKE, 'data'); home = os.path.join(data, 'accounts', 'abc'); os.makedirs(home, exist_ok=True)
        code = 'import json, sys; sys.path.insert(0, sys.argv[1]); import zook_gate as g; print(json.dumps([g.command_boundaries(x) for x in json.loads(sys.argv[2])]))'
        env = dict(os.environ, HOME=home, ZOOK_DATA_DIR=data)
        out = subprocess.run([sys.executable, '-c', code, str(ROOT / 'backend'), json.dumps(lines)], env=env, cwd=FAKE, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_a_key_is_named_where_the_command_says(self):
        ssh, aws, signin, keychain, other = self.said('cat ~/.ssh/id_rsa', 'cat ~/.aws/credentials', 'cat ~/.gemini/oauth_creds.json', 'cat ~/Library/Keychains/a.keychain-db', 'cat data/accounts/xyz/.ssh/id_rsa')
        self.assertEqual(ssh, [['secret', '動到金鑰或密碼 ~/.ssh/id_rsa']])
        self.assertEqual(aws, [['secret', '動到金鑰或密碼 ~/.aws/credentials']])
        for card in (signin, keychain, other):  # the account's own sign-in and keychain, another account's folder: Zook's data
            self.assertEqual([k for k, _ in card], ['secret']); self.assertIn('Zook 的資料', card[0][1])


if __name__ == '__main__':
    unittest.main()
