# -*- coding: utf-8 -*-
"""#416: a line that keeps its own work folder in a variable (D="/work"; cd "$D" && python3 b.py) is read as if the folder were written
in the cd: no 「動到金鑰」 for it. Only when the variable surely holds that one path there; in every other way of writing it, what was asked
is still asked. Nothing here is run: the lines are only read."""
import os, sys, time, unittest, unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import zook_gate as g  # noqa: E402

DATA = '/Users/someone/Library/Application Support/swarmr'
WORK = DATA + '/workspaces/b1'


def kinds(line): return [k for k, _ in g.command_boundaries(line)]


class LineFolder(unittest.TestCase):
    def setUp(self):
        cwd = g._CWD[0]; self.addCleanup(lambda: g._CWD.__setitem__(0, cwd)); g._CWD[0] = WORK
        env = unittest.mock.patch.dict(os.environ, {'ZOOK_DATA_DIR': DATA}); env.start(); self.addCleanup(env.stop)
        for k in ('CDPATH', 'ZOOK_GATE_ROOTS', 'ZOOK_SCRATCH'): os.environ.pop(k, None)

    def test_its_own_work_folder_is_no_key(self):
        for line in ('D="%s"; cd "$D" && python3 b.py' % WORK, 'D="%s"; cd "$D" && cat b.txt' % WORK, "D='%s'\ncd \"$D\"\ncat b.txt" % WORK, 'D=/tmp/w; cd $D; cat b.txt', 'D=/tmp/w; cd "${D}" && cat b.txt',
                     'D=/tmp/w; cd "$D/sub"; cat b.txt', 'D="${HOME}/my work"; cd "$D" && cat b.txt', 'D=~/work; cd $D/sub && cat b.txt', 'D="$HOME/work"; cd "$D" && cat b.txt',
                     'set -euo pipefail; D=/tmp/w; mkdir -p "$D"; cd "$D"; cat b.txt', 'cd /tmp && ls; D=/tmp/w; cd "$D" && cat b.txt',
                     'D=/tmp/w; cd "$D" && ls -la *.py && cp a.txt b.txt', 'D=/tmp/w; cd "$D" && grep -rn word src', 'D=/tmp/w; cd "$D" || exit 1; cat b.txt', 'D=/tmp/w; cd "$D" && echo "$(date)"; cat b.txt',
                     'D=out; cd "$D" && cat b.txt', "D=/tmp/w; cd \"$D\" && python3 - <<'PY'\nprint(1)\nPY", 'D="/tmp/w"; E="/tmp/v"; cd "$D"; cat a; cd "$E"; cat b.txt'):
            self.assertEqual(kinds(line), [], line)

    def test_a_folder_of_keys_is_still_asked(self):
        for line in ('D=~/.ssh; cd $D && cat config', 'D="$HOME/.ssh"; cd "$D" && cat config', 'D=$HOME; cd $D/.ssh; cat config', 'D=~; cd "$D" && cat .ssh/config', 'A=~; D="$A/.aws"; cd "$D"; cat config',
                     'D=/tmp/w; cd "$D" && cat ~/.ssh/config', 'D=/tmp/w; cd "$D"; cd ~/.ssh; cat config', 'D=/tmp/w; cd ~; cd "$D"; cat .ssh/config', 'D=/tmp/w; cd "$D" && cat .env',
                     'D=%s/.ssh/../.ssh; cd "$D"; cat config' % g.HOME, 'D=~/.config; cd "$D" && cat gh/hosts.yml', 'D=~/work; cd "$D/../.ssh"; cat config', 'D=/System/Volumes/Data%s/.ssh; cd "$D"; cat config' % g.HOME,
                     'D=.ssh; cd; cd "$D"; cat config', 'D=~; cd "$D" && grep -r word .'):
            self.assertIn('secret', kinds(line), line)

    def test_a_link_to_a_folder_of_keys_is_still_asked(self):
        import shutil, tempfile
        base = os.path.realpath(tempfile.mkdtemp(prefix='zk416-')); self.addCleanup(shutil.rmtree, base, True)
        os.mkdir(base + '/keys'); os.symlink(base + '/keys', base + '/work')
        with unittest.mock.patch.object(g, 'SECRET_DIRS', g.SECRET_DIRS + [base + '/keys']):
            self.assertIn('secret', kinds('D=%s/work; cd "$D" && cat config' % base))

    NOT_SURE = [
        # quotes put together: "$D"h is not $Dh
        'D=~/.ss; Dh=/tmp/w; cd "$D"h && cat config', 'D=~/.ss; Dh=/tmp/w; cd "$D"\'h\' && cat config', 'D=~/.ss; Dh=/tmp/w; cd $D"h" && cat config', "D=~/.ss; Dh=/tmp/w; cd $D'h' && cat config", 'D=~/.ss; Dh=/tmp/w; cd "${D}"h && cat config', 'D=~/.ss; Dh=/tmp/w; cd ${D}h && cat config',
        'D=~/.ss; Dh=/tmp/w; cd "$D""h" && cat config', 'D=~/.ss; Dh=/tmp/w; cd ""$D""h && cat config', "D=/tmp/w; cd '$'D; cat config", 'D=/tmp/w; cd "$"D; cat config', 'D=/tmp/w; cd $"D"; cat config', "Dh=/tmp/w; cd '$D'h; cat config", 'Dh=/tmp/w; cd "$D"h; echo "; cd $Dh ;"; cat config',
        'D=~/.ss; Dh=/tmp/w; cd "$D"h; cd "$Dh"; cat config', 'D=~/.; D/ssh=x; cd "$D"/ssh"" ; cat config', 'D=~/.ss; cd $D$(echo h) && cat config', 'D=~/.ss; cd "$D$(echo h)" && cat config', 'D=~/.ss; cd "$D"$(echo h) && cat config', 'ZOOKSUB=/tmp/w; cd "$(echo ~/.ssh)"; cat config', 'ZOOKSUB=/tmp/w; cd $(echo ~/.ssh); cat config',
        'D=/tmp/w; cd "$D"/sub; cat b.txt', 'D=/tmp/w; cd $D(:h); cat config', 'D=/tmp/w; cd "$D"(:h); cat config', "D=/tmp/'w'; cd \"$D\"; cat config", 'D="/tmp"/w; cd "$D"; cat config', 'D=~"/w"; cd "$D"; cat config', 'A=/tmp/w; D="$A/sub"; cd "$D" && cat b.txt', 'D="$TMPDIR/a"; cd "$D"; cat config', 'D="$HOME"x; cd "$D"; cat config', 'D=$HOMEx; cd "$D"; cat config', "D='$HOME/w'; cd \"$D\"; cat config",
        # not a plain D=… of its own
        'export D=/tmp/w; cd "${D}" && cat b.txt', 'readonly D=/tmp/w; cd "$D"/sub; cat b.txt', 'declare D=/tmp/w; cd "$D"; cat b.txt', 'typeset D=/tmp/w; cd "$D"; cat b.txt', 'local D=/tmp/w; cd "$D"; cat b.txt', 'declare -x D=/tmp/w; cd "$D"; cat b.txt',
        'D=/tmp/w; export D; cd "$D"; cat b.txt', 'D=/tmp/w; readonly D; cd "$D"; cat b.txt', 'D=/tmp/w && cd "$D" && cat b.txt', 'builtin export D=/tmp/w; cd "$D"; cat b.txt', 'integer D=1; cd "$D"; cat b.txt',
        # what _expand would change: an @ before it, a space at its end
        'D=@w; cd "$D" && cat b.txt', 'D="@/tmp/w"; cd "$D" && cat b.txt', 'D=/tmp/w; cd "@$D" && cat b.txt', 'A=@; D="$A/tmp/w"; cd "$D"; cat b.txt', 'D="/tmp/w "; cd "$D"; cat b.txt', 'D=" /tmp/w"; cd "$D"; cat b.txt',
        # the value is not on the line, or not one plain path
        'cd "$D"; cat config', 'cd $D && cat config', 'cd "$1"; cat config', 'D=$1; cd "$D"; cat config', 'D=$X; cd "$D"; cat config', 'D="$X/a"; cd "$D"; cat config', 'D=; cd $D; cat .ssh/config',
        'D=$(cat f); cd "$D"; cat config', 'D=`cat f`; cd "$D"; cat config', 'D="$(pwd)"; cd "$D"; cat config', 'D=$PWD; cd ~/.ssh; cd "$D"; cat config', 'D="$OLDPWD"; cd "$D"; cat config', 'D=/tmp/w*; cd $D; cat config',
        'D=/Users/*/.s?h; cd $D; cat config', 'D={/tmp,~/.ssh}; cd $D; cat config', 'D="~/work"; cd "$D"; cat config', "D='~/.ssh'; cd $D; cat config", 'D=~root/x; cd "$D"; cat config', 'D=/tmp/a:~/.ssh; cd "$D"; cat config',
        "D='$HOME/.ssh'; cd $D; cat config", 'D=(/tmp/w ~/.ssh); cd ${D[1]}; cat config', 'D="/tmp/w /x"; cd $D; cat config', "D=$'/tmp/w'; cd \"$D\"; cat config", 'D=/tmp/w\\ x; cd "$D"; cat config', 'D=-; cd $D; cat config',
        # used another way
        "D=/tmp/w; cd '$D'; cat config", 'D=~/.ssh/a; cd $D:h; cat config', 'D=/tmp/w; cd "${D%/*}"; cat config', 'D=/tmp/w; cd "${D:-/tmp}"; cat config', 'D=/tmp/w; cd ${#D}; cat config', 'D=/tmp/w; cd "$D$E"; cat config', 'D=/tmp/w; cd ${!D}; cat config',
        'D=/tmp/w; cd "$D" ~/.ssh; cat config', 'D=/tmp/w; cd -; cat config', 'D=/tmp/w; cd "$D"; cd -; cat config', 'D=/tmp/w; pushd "$D"; popd; popd; cat config', 'D=/tmp/w; cd "$D"; cd "$E"; cat config', 'D=/tmp/w; cd $D/*; cat config',
        # set again, however it is written
        'D=/tmp/w; D=~/.ssh; cd "$D"; cat config', 'D=/tmp/w; cd "$D"; D=~/.ssh; cd "$D"; cat config', 'D=/tmp/w; export D=~/.ssh; cd "$D"; cat config', 'D=/tmp/w; D+=/x; cd "$D"; cat config', 'D=/tmp/w; read D < f; cd "$D"; cat config',
        'D=/tmp/w; read -r A D <<< "a b"; cd "$D"; cat config', 'D=/tmp/w; printf -v D %s ~/.ssh; cd "$D"; cat config', 'D=/tmp/w; print -v D ~/.ssh; cd "$D"; cat config', 'D=/tmp/w; unset D; cd "$D"; cat config', 'D=/tmp/w; unset -m "*"; cd $D; cat .ssh/config',
        'D=/tmp/w; : ${D::=$HOME/.ssh}; cd "$D"; cat config', 'D=/tmp/w; for D in ~/.ssh; do cd "$D"; cat config; done', 'D=/tmp/w; select D in ~/.ssh; do cd "$D"; cat config; done', 'D=/tmp/w; typeset -n R=D; R=~/.ssh; cd "$D"; cat config',
        'D=/tmp/w; mapfile -t D < f; cd "$D"; cat config', 'D=/tmp/w; getopts a D; cd "$D"; cat config', 'D=/tmp/w; let D=1; cd "$D"; cat config', 'D=/tmp/w; ((D=1)); cd "$D"; cat config', 'D=/tmp/w; : $((D=1)); cd "$D"; cat config', 'D=/tmp/w; D[0]=~/.ssh; cd "$D"; cat config',
        'D=/tmp/w; export $(cat f); cd "$D"; cat config', 'D=/tmp/w; export "$x"; cd "$D"; cat config', 'D=/tmp/w; declare "$x"; cd "$D"; cat config', 'D=/tmp/w; n=x; read $n < f; cd "$D"; cat config', 'AB=/tmp/w; export A"B"=~/.ssh; cd "$AB"; cat config', 'D=/tmp/w; vared D; cd "$D"; cat config',
        # set by text that is not on the line
        'D=/tmp/w; source f; cd "$D"; cat config', 'D=/tmp/w; . f; cd "$D"; cat config', 'D=/tmp/w; eval "$x"; cd "$D"; cat config', 'D=/tmp/w; builtin eval "$x"; cd "$D"; cat config', 'D=/tmp/w; command . f; cd "$D"; cat config', "D=/tmp/w; trap 'D=~/.ssh' DEBUG; cd \"$D\"; cat config",
        'D=/tmp/w; $X y; cd "$D"; cat config', "D=/tmp/w; alias e=eval\ne 'x'; cd \"$D\"; cat config", 'D=/tmp/w; emulate zsh -c "$x"; cd "$D"; cat config', 'D=/tmp/w; ev""al "$x"; cd "$D"; cat config', 'D=/tmp/w; f() { D=~/.ssh; }; f; cd "$D"; cat config', 'source f; D=/tmp/w; cd "$D"; cat config',
        # not set for sure, or in another shell
        'if true; then D=/tmp/w; fi; cd $D; cat .ssh/config', 'false && D=/tmp/w; cd $D; cat .ssh/config', 'true || D=/tmp/w; cd $D; cat .ssh/config', 'D=/tmp/w & cd $D; cat .ssh/config', 'D=/tmp/w && true & cd $D; cat .ssh/config', 'D=/tmp/w && { a; b; } & cd $D; cat .ssh/config', 'D=/tmp/w &&\ntrue &\ncd $D; cat .ssh/config', 'D=/tmp/w | cat; cd $D; cat .ssh/config', '(D=/tmp/w); cd $D; cat .ssh/config',
        'f() { D=/tmp/w; }; cd $D; cat .ssh/config', 'function f { D=/tmp/w; }; cd $D; cat .ssh/config', 'while false; do D=/tmp/w; done; cd $D; cat .ssh/config', 'case x in y) D=/tmp/w;; esac; cd $D; cat .ssh/config', 'D=/tmp/w true; cd $D; cat .ssh/config', '(true; D=/tmp/w; true); cd $D; cat .ssh/config',
        'cd $D; cat .ssh/config; D=/tmp/w', '# D=/tmp/w\ncd $D; cat .ssh/config', 'true #; D=/tmp/w\ncd $D; cat .ssh/config', 'echo "a\nD=/tmp/w\nb"; cd $D; cat .ssh/config', "echo 'x; D=/tmp/w; y'; cd $D; cat .ssh/config", 'false &&\nD=/tmp/w; cd $D; cat .ssh/config', "cat <<'E'\nD=/tmp/w\nE\ncd $D; cat .ssh/config",
        'false && { D=/tmp/w; }; cd $D; cat .ssh/config', 'local D=/tmp/w; cd $D; cat .ssh/config', 'env D=/tmp/w true; cd $D; cat .ssh/config', '! D=/tmp/w x; cd $D; cat .ssh/config', 'D=/tmp/w x; cd $D; cat .ssh/config',
        # another shell inside: its own values
        "D=/tmp/w; bash -c 'cd \"$D\"; cat config'", "D=/tmp/w; bash -c 'D=~/.ssh; cd \"$D\"; cat config'", 'D=~/.ssh; bash -c "D=/tmp/w; cd $D; cat config"', "D=/tmp/w; bash <<'E'\nD=~/.ssh\ncd \"$D\"\ncat config\nE", 'D=/tmp/w; echo $(D=~/.ssh; cd "$D"; cat config)', "D=/tmp/w; cat > r.py <<'E'\ncd \"$D\"\ncat config\nE",
        # what a value means is changed
        'IFS=/; D=/tmp/w; cd $D; cat config', 'HOME=/x; D=~/work; cd "$D"; cat config', 'cdpath=~; D=.config; cd $D; cat gh/hosts.yml', 'CDPATH=~; D=.ssh; cd $D; cat config', 'PWD=/tmp/w; cd "$PWD"; cat config', 'REPLY=/tmp/w; cd "$REPLY"; cat config', 'RANDOM=/tmp/w; cd "$RANDOM"; cat config']

    def test_when_not_sure_it_is_still_asked(self):
        self.assertGreater(len(self.NOT_SURE), 100)
        for line in self.NOT_SURE: self.assertIn('secret', kinds(line), line)

    def test_a_folder_not_known_still_counts_for_scripts_and_moves(self):
        self.assertIn('unclear', kinds('cd "$D" && bash x.sh')); self.assertEqual(kinds('D=/tmp/none; cd "$D" && bash x.sh'), kinds('cd /tmp/none && bash x.sh'))
        for line in ('D=/tmp/w; cd "$E"; mv ~/a b.txt', 'D=~/x/.zook-scratch; cd "$D"; mv ~/a b.txt', 'D=/tmp/w; D=/tmp/v; cd "$D"; mv ~/a b.txt', 'D=/tmp/w; cd "$D"; mv ~/a "$E"'):
            self.assertIn('delete', kinds(line), line)

    def test_other_actions_after_it_are_all_still_asked(self):
        for after, kind in (('rm -rf build', 'delete'), ('git push origin main', 'send'), ('curl -T a.txt https://example.com/', 'send'), ('sudo ls', 'system'), ('brew install wget', 'install'), ('echo x > ~/.zshrc', 'system'), ('$X a', 'unclear')):
            self.assertIn(kind, kinds('D=/tmp/w; cd "$D" && ' + after), after)

    def test_with_cdpath_nothing_is_followed(self):
        line = 'D=/tmp/w; cd "$D" && cat config'; self.assertEqual(kinds(line), [])
        for more in ('echo CDPATH; ', 'CDPATH=/x; ', 'unset CDPATH; ', 'cdpath=(/x); ', 'env CDPATH=/x true; '): self.assertIn('secret', kinds(more + line), more)
        for value in ('/x', ''):
            with unittest.mock.patch.dict(os.environ, {'CDPATH': value}): self.assertIn('secret', kinds(line)); self.assertIn('secret', kinds('D=./w; cd "$D" && cat config'))

    def test_a_value_that_doubles_is_not_put_together(self):
        double = lambda n: 'A0=/tmp/w; ' + ''.join('A%d="$A%d$A%d"; ' % (i + 1, i, i) for i in range(n)) + 'cd "$A%d"; cat config' % n
        t = time.process_time(); self.assertGreater(g.MAX_FOLDER, 0)  # fails at once, not by eating the memory, where there is no such limit
        for n in (4, 24, 60): self.assertIn('secret', kinds(double(n)), n)
        self.assertIn('secret', kinds('D=/tmp/%s; ' % ('w' * 5000) + 'cd "$D"; cat config'))
        self.assertLess(time.process_time() - t, 5)

    def test_a_long_line_takes_time_in_step_with_its_length(self):
        def spent(line): t = time.process_time(); kinds(line); return time.process_time() - t
        for make in (lambda n: ''.join('D%d=/tmp/w; cd "$D%d"; ' % (i, i) for i in range(n)) + 'cat a.txt', lambda n: 'D=/tmp/w; ' + 'cd "$D"; ' * n + 'cat a.txt', lambda n: 'D=/tmp/w; cd "$D"; echo ' + '"$D" ' * n * 4,
                     lambda n: ''.join('A%d=%s; ' % (i + 1, '"$A%d"' % i if i else '/tmp/w') for i in range(n)) + 'cd "$A%d"; cat a.txt' % n, lambda n: 'D=/tmp/w; cd "$D"; echo ' + 'a=' * n * 20):
            one, two = min(spent(make(20)) for _ in range(3)), min(spent(make(40)) for _ in range(3))
            self.assertLess(two, max(5 * one, 0.3), make(2)[:60])


if __name__ == '__main__':
    unittest.main()
