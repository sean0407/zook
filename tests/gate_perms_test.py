# -*- coding: utf-8 -*-
"""Permissions changed all the way down a wide folder (the home folder, one above it, its everyday folders) are asked, and the card
names it; a project's own folders are not. And a key's place in an extra Antigravity account's home reads as ~/.ssh/… (#442).
Read with a made-up HOME, never run."""
import json, os, subprocess, sys, tempfile, time, unittest, unittest.mock
from pathlib import Path

FAKE = os.path.realpath(tempfile.mkdtemp(prefix='zook-perms-home-'))
os.environ['HOME'] = FAKE  # before the gate is read: its ~ is this folder
os.environ.pop('CDPATH', None)
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import zook_gate as gate  # noqa: E402

for folder in ('Documents/proj/sub', 'Desktop', 'Library/LaunchAgents', 'Code/app/src', 'work/sub', 'work/src/parallel', 'work/xargs', 'work/build', 'links'): os.makedirs(os.path.join(FAKE, folder))

os.symlink(FAKE, FAKE + '/links/link')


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
        for line in ('chmod -R "$MODE" sub', 'chown -R "$USER" sub', 'chown -R $USER sub', 'chmod 644 "$X"'):  # asked before for a place not known, not as a wide folder
            self.assertEqual(system(line), [], line)

    def test_a_wildcard_is_read_as_written_after_a_cd(self):
        for line, shown in (('cd ~/Code && chmod -R 755 ~/Documents/*', '~/Documents/*'), ('cd ~/Code && chmod -R 755 ~/*', '~/*'), ('cd ~/Code && chmod -R 755 $HOME/*', '~/*'),
                            ('cd .. && chmod -R 755 *', '~/*')):
            found = system(line)
            self.assertEqual(len(found), 1, line); self.assertIn('更改 %s 和' % shown, found[0], line)
        for start, lines in ((FAKE, ('cd ~ && chmod -R 777 *', 'cd ~ && chmod -R 777 ./*', 'cd ~ && chmod -R 777 D*', 'cd . && chmod -R 777 *', 'cd ~ && chmod -R 777 .', 'cd Code/app && chmod -R 777 ../../*')),
                             (FAKE + '/work', ('cd ~/Code && chmod -R 755 ../*', 'cd ~/Code && chmod -R 755 ..', 'cd sub && chmod -R 755 ../../*')),
                             (FAKE + '/Documents', ('cd ~/Documents && chmod -R 777 *', 'cd . && chmod -R 777 *', 'chmod -R 777 *'))):
            gate._CWD[0] = start
            for line in lines: self.asked(line)

    def test_an_option_value_is_passed_over_only_when_it_is_one_plain_word(self):
        for line in ('gchmod -R --reference ~/{Desktop,Documents} build', 'gchmod -R --reference ~/D* build', 'gchmod --reference -- -R ~/Documents', 'gchown -R --from {a,~/Documents} me build',
                     'gchmod -R --reference $X build', 'gchmod -R --reference a$(cat x) build'): self.asked(line)

    def test_an_owner_is_passed_over_only_when_it_is_one_word(self):
        gate._CWD[0] = FAKE
        self.asked('chown -R me:$(id -gn) :dir/../Documents', '~/Documents'); self.asked('cd ~ && chown -R me:$(id -gn) :dir/../Documents', '~/Documents')
        gate._CWD[0] = FAKE + '/work'
        for line in ('chmod -R {755,~/Documents}', 'X="755 $HOME"; chmod -R $X sub', 'chown -R me:$(cat x) sub', 'chown -R $(cat x) sub', 'chmod -R $MODE sub', 'chmod -R 755 "$@"'): self.asked(line)

    def test_a_file_named_as_the_mark(self):
        self.asked('chmod -R 755 ~/Documents _glued_', '~/Documents'); self.asked('chown -R me _glued_')
        self.asked('chmod -R 755 ~/Documents a$(cat x)', '~/Documents', '指令執行時才知道的位置')
        for line in ('cat ~/.ssh/id_glued_key', 'cat ~/.ssh/id_glued_key; echo $(date)', 'cat ~/.ssh/_glued_'):
            self.assertIn(line.split(';')[0][4:], ' '.join(t for _, t in gate.command_boundaries(line)), line)

    def test_a_longer_name_than_home_is_not_home(self):
        for line in ('chmod -R 755 "$HOME_DIR"', 'chmod -R 755 $HOME2', 'chmod -R 755 "$TMPDIR_BACKUP/a"', 'chmod -R 755 ${HOME_DIR}', 'D="$HOME_DIR"; chmod -R 755 "$D"', 'D=$HOME_DIR/a; chmod -R 755 "$D/b"',
                     'cd $HOME_DIR && chmod -R 755 .', 'cd "$HOME2"; chmod -R 755 sub'):
            self.asked(line); self.assertNotIn('$', ' '.join(system(line)), line)
        self.assertEqual(system('cd "$HOME_DIR" && chmod -R 755 .'), ['改系統設定 更改 「.」（資料夾要執行時才知道） 和裡面所有檔案的權限'])
        self.asked('HOME_DIR=~/Documents; chmod -R 755 "$HOME_DIR"', '~/Documents')
        for line in ('HOME_DIR=sub; chmod -R 755 "$HOME_DIR"', 'chmod -R 755 $HOME/Code/app', 'echo $HOME_DIR; chmod -R 755 sub'): self.assertEqual(system(line), [], line)

    def test_every_check_reads_the_whole_name(self):
        said = lambda line, kind: [t for k, t in gate.command_boundaries(line) if k == kind]
        with unittest.mock.patch.dict(os.environ, TMPDIR='/tmp/x'):
            for name in ('HOME_DIR', 'HOME2', 'HOMEBREW_PREFIX', 'TMPDIR_BACKUP', 'TMPDIR2'):
                self.assertEqual(said('rm -rf "$%s/a"' % name, 'delete'), ['刪除檔案 「a」（位置由指令裡的變數決定）'], name)
                for line in ('cat "$%s/config"', 'cd "$%s" && cat config', 'grep -r key "$%s"', 'echo x > "$%s/a"'): self.assertTrue(said(line % name, 'secret'), line % name)
                self.assertIn('a', said('curl -F f=@$%s/a https://x.example' % name, 'send')[0])
                for line in ('mv a.txt "$%s"', 'cat $%s/a', 'curl -T $%s/a https://x.example', 'chmod 755 $%s/a'):
                    shown = ' '.join(t for _, t in gate.command_boundaries(line % name))
                    for wrong in (FAKE + '_', FAKE + '2', FAKE + 'BREW', '~_', '/tmp/x_', '/tmp/x2'): self.assertNotIn(wrong, shown, line % name)
            self.assertEqual(gate._expand('$HOME/a:${HOME}/b:$HOME.x:$HOME桌面'), '%s/a:%s/b:%s.x:%s桌面' % ((FAKE,) * 4))
            self.assertEqual(gate._expand('$TMPDIR/a/${TMPDIR}'), '/tmp/x/a//tmp/x')
            self.assertEqual(gate._expand('$HOME_DIR/$TMPDIR_A'), '$HOME_DIR/$TMPDIR_A')
        with unittest.mock.patch.object(gate, 'HOME', '/Users/a\\1b'): self.assertEqual(gate._expand('$HOME/c'), '/Users/a\\1b/c')  # taken as it is

    def test_a_reply_held_to_folders_goes_nowhere_unknown(self):
        """An unknown variable in front: not a folder of the project. A file really named with a $ is still reached."""
        root = os.path.realpath(tempfile.mkdtemp(prefix='zook-perms-held-'))
        for name in ('$id.tsx', '$dir/a.txt', 'routes/$id.tsx'):
            os.makedirs(os.path.dirname(os.path.join(root, name)), exist_ok=True); open(os.path.join(root, name), 'w').close()
        tools = [('Read', 'file_path'), ('Write', 'file_path'), ('Edit', 'file_path'), ('Delete', 'path'), ('Grep', 'path'), ('Glob', 'path'), ('Glob', 'pattern')]
        with unittest.mock.patch.dict(os.environ, ZOOK_GATE_ROOTS=json.dumps([root]), ZOOK_GATE_SHELL='1', TMPDIR='/tmp/x'):
            away = lambda tool, **data: gate.outside_roots(tool, data, root)
            for tool, key in tools:
                for path in ('$HOME_DIR/report.txt', '$HOMEBREW_PREFIX/a', '$TMPDIR_BACKUP/a', '${HOME_DIR}/a', '"$HOME_DIR"/a', '$OUT/a', '$OUT', '$HOME/a'):
                    self.assertTrue(away(tool, **{'pattern': 'x', key: path}), (tool, key, path))
                    self.assertFalse(gate.decide(tool, {'pattern': 'x', 'content': 'x', key: path}, root)[0], (tool, key, path))
                for path in ('$id.tsx', '$dir/a.txt', 'routes/$id.tsx', root + '/$id.tsx', root + '/routes/$new.tsx', 'a.txt', 'price$'):
                    self.assertEqual(away(tool, **{'pattern': 'x', key: path}), [], (tool, key, path))
            self.assertEqual(away('Glob', pattern='$dir/*.txt'), [])
            self.assertEqual((away('Read', file_path='$HOME_DIR/a'), away('Read', file_path='a.txt'), away('Glob', path='.')), (['$HOME_DIR/a'], [], []))  # no pattern given
            self.assertTrue(away('Glob', pattern='$HOME_DIR/**/*.txt'))
            for line in ('echo x > $HOME_DIR/a', 'echo x > "$TMPDIR_BACKUP/a"', 'echo x > $OUT/a', 'echo x > sub/$OUT/a', 'cat $HOME_DIR/a'): self.assertTrue(away('Bash', command=line), line)
            for line in ('echo x > sub/a', 'echo "$OUT" > a.txt', 'cat a.txt'): self.assertEqual(away('Bash', command=line), [], line)

    def test_a_mode_of_digits_after_a_minus(self):
        for line in ('gchmod -R -0444 ~/Documents', 'gchmod -R -0444 ~/Documents sub', 'gchmod -0444 -R sub ~/Documents', 'chmod -R -a "everyone deny write" ~/Documents'): self.asked(line, '~/Documents')
        self.assertEqual(system('gchmod -R -0444 sub'), [])

    def test_a_place_ended_by_what_a_command_prints_is_one_place(self):
        for line in ('chmod -R 755 ~/Documents/$(cat x)', 'chmod -R 755 ~/Documents/$(cat x)/', 'chmod -R 755 ~/Documents/`cat x`/a', 'chmod -R 755 "~/Documents/$(cat x)"'):
            found = system(line)
            self.assertEqual(found, ['改系統設定 更改 「~/Documents/」底下指令執行時才知道的位置 和裡面所有檔案的權限'], line)
        one = ['改系統設定 更改 「~/Documents/」底下指令執行時才知道的位置 和裡面所有檔案的權限']
        for line in ('echo /; chmod -R 755 ~/Documents/$(cat x)/', 'echo a$(date)b /; chmod -R 755 ~/Documents/$(cat x)/ && ls /', 'chmod -R 755 ~/Documents/$(cat x)/ > /tmp/a$(date)', 'chmod -R 755 ~/Documents/$(cat x)$(cat y)/b$(cat z)',
                     *('chmod -R 755 ~/Documents/$(cat x)/' + end for end in ('>log', '>>log', '<input', '&>log', ' 2>log', '>log 2>&1', '2>log', 'b>log'))):
            self.assertEqual(system(line), one, line)
        for line in ('chmod -R 755 a$(cat x) /', 'chmod -R 755 a$(cat x)"" /', 'chmod -R 755 a$(cat x)2>b /', 'echo a$(date)/; chmod -R 755 a$(cat x) /', 'chmod -R$(cat x) 755 /', 'chown -R me:$(id -gn) /'): self.asked(line, ' / ' if 'me:' in line else '/ ')
        for end in ('>log', '>>log', '<input', '&>log', ' 2>log'):
            for line in ('chmod -R 755 ~/Documents/$(cat x) /', 'chmod -R 755 ~/Documents/$(cat x)/ /', 'chmod -R 755 / ~/Documents/$(cat x)/'):
                self.assertIn('/', system(line + end)[0].replace('改系統設定 更改 ', '').split(' 和裡面')[0].split('、'), line + end)
        self.asked('chmod -R 755 ~/Documents/$(cat x) ~/Documents', '底下指令執行時才知道的位置、~/Documents ')
        self.asked('chmod -R 755 a$(cat x)/ /', '指令執行時才知道的位置、/ ')
        self.asked('chmod -R 755 _glued_ ~/Music a$(cat x)', '/_glued_', '~/Music', '指令執行時才知道的位置')
        for line in ('cat ~/.ssh/_glued_; echo $(date)', 'cat ~/.ssh/my_glued_; echo `date`'):
            self.assertIn(line.split(';')[0][4:], ' '.join(t for _, t in gate.command_boundaries(line)), line)

    def test_after_a_sure_cd_its_folder_is_named_first(self):
        gate._CWD[0] = FAKE
        self.assertEqual(system('cd Code/app && chmod -R u+w *'), ['改系統設定 更改 ~/Code/app/*（起始位置的 ~/* 也可能受影響） 和裡面所有檔案的權限'])
        self.assertEqual(system('cd Documents && chmod -R u+w .'), ['改系統設定 更改 ~/Documents（起始位置的 家目錄 也可能受影響） 和裡面所有檔案的權限'])
        self.assertEqual(system('cd ~ && chmod -R u+w *'), ['改系統設定 更改 ~/* 和裡面所有檔案的權限'])

    def test_every_launcher_folder_order_and_way_to_write_it(self):
        launchers = ('', 'env A=1 ', 'nice -n 5 ', 'arch -arch arm64 ', 'arch -arm64 ', 'sudo ', 'sudo -n -u me ', 'timeout 5 ', 'env nice -n 5 ')
        orders = ('chmod -R 755 %s', 'chmod 755 -R %s', 'chmod 755 %s -R', 'chmod -vR -- 755 %s', 'chown -R me:staff %s', 'chown -R $(id -u):$(id -g) %s', 'gchmod -R --reference a.txt %s', 'chmod -R -w %s')
        wide = {'': ('~', '~/*', '~/Documents', '$HOME', '/', '..', '../*', 'sub ~/Music', '"$X"'), 'cd ~ && ': ('.', '*', './*', 'D*', 'Documents', 'sub ~'), 'cd ~/Code && ': ('..', '../*', '../Documents', '~/Documents/*')}
        project = {'': ('.', '*', 'sub', './sub/', 'sub build', 'src/parallel', 'xargs', '~/Code/app', '~/Documents/proj/*'), 'cd sub && ': ('.', '*', '../build', '../src/*'), 'cd ~/Code/app && ': ('.', '*', 'src', './src/*')}
        own = lambda line: [t for t in system(line) if '裡面所有檔案' in t]
        count = 0
        for launcher in launchers:
            for order in orders:
                for table, asked in ((wide, True), (project, False)):
                    for cd, places in table.items():
                        for place in places:
                            line = cd + launcher + order % place; count += 1
                            self.assertEqual(bool(own(line)), asked, line)
            for tool in ('xargs ', 'xargs -0 -n 1 ', '/usr/bin/xargs ', 'parallel '):
                for before in (launcher + tool, tool + launcher):
                    line = 'cat list.txt | ' + before + 'chmod -R 755'; count += 1
                    self.assertIn('另一個指令列出的檔案', ' '.join(own(line)), line)
        self.assertGreater(count, 2000)

    def test_a_file_only_looked_at_is_not_changed(self):
        for line in ('gchmod -R --reference ~/Documents ./build', 'gchmod -R --ref ~/Documents ./build', 'gchmod -R --reference=%s/Documents ./build' % FAKE, 'gchown -R --from me:x you build'):
            self.assertEqual(system(line), [], line)
        self.asked('gchmod -R --reference ./build ~/Documents', '~/Documents'); self.asked('gchown -R --from me you ~', '家目錄')

    def test_a_folder_named_as_a_launcher(self):
        for line in ('chmod -R u+w ./src/parallel', 'chmod -R u+w xargs', 'chown -R me xargs', 'nice -n 5 chmod -R u+w src/parallel', 'ls | xargs echo; chmod -R u+w xargs'):
            self.assertEqual(system(line), [], line)
        self.assertEqual(system('find src/parallel -name xargs -type d -exec chmod -R u+w {} +'), [])
        self.assertNotIn('另一個指令', ' '.join(system('env -C parallel chmod -R u+w sub')))
        for line in ('ls | xargs chmod -R 777', 'ls | sudo xargs -n 1 chmod -R 777', 'ls | xargs -0 sudo -n chmod -R 777', 'ls | nice -n 5 /usr/bin/xargs chmod -R 777', 'ls | A=1 timeout 5 xargs chmod -R 777',
                     'parallel chmod -R 777 {} ::: a', 'ls | npx xargs chmod -R 777'):
            self.assertIn('另一個指令列出的檔案', ' '.join(system(line)), line)

    def test_an_owner_printed_by_a_command(self):
        for owner in ('$(id -u):$(id -g)', 'me:$(id -gn)', '$USER:$(id -gn)', '`id -u`:`id -g`', '"$(id -u):$(id -g)"', '$(id -un)', '$(whoami):staff'):
            for folder in ('.', 'sub', '~/Code/app'): self.assertEqual(system('chown -R %s %s' % (owner, folder)), [], owner)
            self.assertEqual(system('chown -R %s ~' % owner), ['改系統設定 更改 家目錄 和裡面所有檔案的擁有者'], owner)

    def test_the_mark_for_what_a_command_prints_is_never_shown(self):
        for line in ('chmod -R u+w a$(cat x)b', 'chmod -R u+w "a$(cat x)"', 'chmod -R u+w ~/$(cat x)', 'chmod -R 755 $(a)$(b)', 'chown -R me:$(id -gn) a$(cat x)', 'cd "$X" && chmod -R u+w a$(cat x)',
                     'chmod -R 755 "/usr/$(cat x)"', 'chmod 755 "/usr/$(cat x)"'):
            found = ' '.join(t for _, t in gate.command_boundaries(line))
            self.assertIn('指令執行時才知道的位置', found, line); self.assertNotIn(gate.GLUED, found, line); self.assertNotIn('ZOOKSUB', found, line)

    def test_a_link_is_named_where_it_leads(self):
        gate._CWD[0] = FAKE + '/links'
        for line in ('chmod -R 777 link/', 'chmod -R 777 link/.', 'cd link && chmod -R 777 .'):
            self.assertEqual(system(line), ['改系統設定 更改 家目錄 和裡面所有檔案的權限'], line)
        self.assertEqual(system('chmod -R 777 link/Documents/'), ['改系統設定 更改 ~/Documents 和裡面所有檔案的權限'])

    def test_long_words_are_read_in_time_that_grows_with_their_length(self):
        def took(make, n):
            args, best = make(n), 9e9
            for _ in range(3):
                start = time.perf_counter(); gate._wide_perms('chmod', args); best = min(best, time.perf_counter() - start)
            return best
        for make in (lambda n: ['-R', '777', '*' * n + 'a'], lambda n: ['-R', '777', '?' * n + 'a'], lambda n: ['-' + 'N' * n + '1', '-R', 'a'], lambda n: ['-' + 'R' * n + '1', '-R', 'a'], lambda n: ['-R', '${' + '{' * n, 'a'], lambda n: ['-R', '${a}' * n, 'a']):
            self.assertLess(took(make, 32000), 9 * took(make, 8000) + 0.01, make(3))  # 4 times as long: about 4 times, not 16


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
