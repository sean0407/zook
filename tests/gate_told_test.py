# -*- coding: utf-8 -*-
"""0.25.108, the check's words and what it cannot see: a refusal says why it is refused; a proxy, or a file written, whose place comes from
a command or a variable is never let through unseen. Nothing here is run: the lines are only read."""
import json, os, sys, unittest, unittest.mock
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


if __name__ == '__main__':
    unittest.main()
