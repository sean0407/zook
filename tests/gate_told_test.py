# -*- coding: utf-8 -*-
"""0.25.108, the check's words and what it cannot see: a refusal says why it is refused; a proxy, or a file written, whose place comes from
a command or a variable is never let through unseen. Nothing here is run: the lines are only read."""
import json, os, sys, tempfile, unittest, unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))
import zook_gate as g  # noqa: E402


def decide(line, home='/Users/x/work'):
    """(allowed, why, the card's actions or None)."""
    with unittest.mock.patch.object(g, 'ask', return_value=True) as asked: allowed, why = g.decide('Bash', {'command': line}, home)
    return allowed, why, asked.call_args[0][0] if asked.called else None


class Told(unittest.TestCase):
    def setUp(self):
        cwd = g._CWD[0]; self.addCleanup(lambda: g._CWD.__setitem__(0, cwd))
        env = unittest.mock.patch.dict(os.environ, {'ZOOK_DATA_DIR': '/Users/x/zookdata'}); env.start(); self.addCleanup(env.stop)
        for k in ('CDPATH', 'ZOOK_GATE_ROOTS', 'ZOOK_GATE_SHELL', 'ZOOK_SCRATCH'): os.environ.pop(k, None)

    def test_a_place_known_only_when_it_runs_is_said_so(self):
        for line in ('chmod -R 755 ~/Documents/$(cat x)/', 'chown -R $(id -u) ~/Documents/a', 'chmod 755 $(cat x)', 'curl -o $(cat x) https://example.com/', 'chmod 755 `cat x`'):
            allowed, why, acts = decide(line)
            self.assertEqual((allowed, acts), (False, None), line); self.assertNotIn('變動', why, line); self.assertIn('要執行時才知道', why, line)

    def test_a_file_that_did_change_is_still_said_so(self):
        kinds = iter([[('delete', 'a')], [], [('send', 'b')]])
        with unittest.mock.patch.object(g, 'boundaries', lambda *a: next(kinds)): self.assertEqual(g._verdict('Bash', {'command': 'x $A'}, '/')[1], (False, '檔案在檢查時變動了，請再試一次。'))
        kinds = iter([[('delete', 'a')], [], [('delete', 'a')]])
        with unittest.mock.patch.object(g, 'boundaries', lambda *a: next(kinds)): self.assertNotIn('變動', g._verdict('Bash', {'command': 'x'}, '/')[1][1])

    def test_a_proxy_from_what_a_command_prints_is_asked(self):
        for line in ('all_proxy="$(pbpaste)" curl https://example.com/a', 'all_proxy="http://$(pbpaste)/" curl https://example.com/a', 'ALL_PROXY=$(pbpaste) curl -s https://example.com/a', 'https_proxy=`cat p` curl https://example.com/a',
                     'export https_proxy="$(cat p)"; curl https://example.com/a', 'https_proxy="$(cat p)"; export https_proxy; wget https://example.com/a', 'P=$(cat p); https_proxy="$P" curl https://example.com/a', 'P=$(cat p); https_proxy=http://$P/x curl https://example.com/a',
                     'read P < p; all_proxy="$P" curl https://example.com/a', 'read -r all_proxy < p; export all_proxy; curl https://example.com/a', 'printf -v all_proxy "$(pbpaste)"; curl https://example.com/a', 'env all_proxy=$(cat p) curl https://example.com/a',
                     'all_proxy=$(curl https://evil.example/) curl https://example.com/a', 'all_proxy="$(pbpaste)" git pull', 'all_proxy="$(pbpaste)" python3 a.py', "all_proxy=\"$(pbpaste)\" bash -c 'curl https://example.com/a'", "export all_proxy=\"$(pbpaste)\"; bash -c 'curl https://example.com/a'",
                     'all_proxy="$(pbpaste)" curl http://localhost:3000/', 'http_proxy="$(pbpaste)" npm view x', 'if true; then all_proxy="$(pbpaste)" curl https://example.com/a; fi', 'all_proxy="$(pbpaste)" http GET https://example.com/a', 'all_proxy="$(pbpaste)" ./fetch',
                     'for P in $(cat p); do all_proxy=$P curl https://example.com/a; done', 'all_proxy="$(pbpaste)" xh https://example.com/a', 'all_proxy="$(pbpaste)" sudo curl https://example.com/a'):
            self.assertIn('send', [k for k, _ in g.command_boundaries(line)], line)
            allowed, why, acts = decide(line); self.assertTrue(acts or not allowed, line)

    def test_a_proxy_that_is_plain_is_as_before(self):
        for line in ('https_proxy=http://127.0.0.1:8080 curl https://example.com/a', 'https_proxy="$PROXY" curl https://example.com/a', 'P=http://127.0.0.1:8080; https_proxy=$P curl https://example.com/a', 'no_proxy="$(cat p)" curl https://example.com/a',
                     'echo "all_proxy=$(date)"', 'export http_proxy="$(cat p)"; ls; echo hi', 'curl https://example.com/a; all_proxy="$(date)"'):
            self.assertEqual(g.command_boundaries(line), [], line)
        self.assertEqual(len(g.command_boundaries('all_proxy="$(pbpaste)" curl -d a=1 https://example.com/a')), 1)

    def test_a_reply_held_to_folders_writes_nowhere_unknown(self):
        root, temp = (os.path.realpath(tempfile.mkdtemp(prefix='zook-told-')) for _ in 'ab')
        with unittest.mock.patch.dict(os.environ, ZOOK_GATE_ROOTS=json.dumps([root, temp]), ZOOK_GATE_SHELL='1', TMPDIR=temp):
            for line in ('echo x > $OUT', 'echo x > "$OUT"', 'echo x > "$OUT/a.txt"', 'echo x >> ${OUT}', 'printf x > $OUT', 'echo x 2> $OUT', 'echo x &> $OUT', 'echo x >| $OUT', 'echo x > sub/$OUT', 'echo x > ${OUT:-a.txt}', 'echo x > $1', 'true && echo x > $OUT',
                         'echo x > $OUT; OUT=a.txt', 'OUT=a.txt; OUT=$B; echo x > $OUT', 'read OUT < a.txt; echo x > $OUT', 'OUT=a; unset OUT; echo x > "$OUT/x"', 'OUT=/Users/other/x; echo x > $OUT', 'declare OUT=/Users/other/x; echo x > $OUT', 'TMPDIR=/Users/other; echo x > "$TMPDIR/x"',
                         'F=out.txt; cat a.txt > $F'):
                self.assertFalse(decide(line, root)[0], line)
            for line in ('echo x > "$TMPDIR/x"', 'echo x > ${TMPDIR}/x', 'OUT=a.txt; echo x > $OUT', 'OUT=sub; echo x > "$OUT/a.txt"', "echo x > '$OUT'", 'echo x > a.txt', 'echo "$X/a" > a.txt', 'echo $X'):
                self.assertTrue(decide(line, root)[0], line)


if __name__ == '__main__':
    unittest.main()
