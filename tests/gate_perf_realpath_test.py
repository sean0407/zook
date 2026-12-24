# -*- coding: utf-8 -*-
"""0.25.104 (#239) read one long path with os.path.realpath ten times (twice as slow as 0.25.103: CI's 2-second test failed). Each
path is now made real once a reading. Measured against one realpath of the same path, so a slower machine does not hide it: 0.25.103
took about 6.5 times that, 0.25.104 about 11.7, now about 4. Read with a made-up HOME, never run."""
import collections, os, sys, tempfile, time, unittest
from pathlib import Path

os.environ['HOME'] = tempfile.mkdtemp(prefix='zook-perf-home-')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import zook_gate as gate  # noqa: E402

WORD = 'a/' * 25000
LINE = "python3 - <<'PY'\nx = '" + WORD + "\nPY"


class LongPathRealpath(unittest.TestCase):
    def test_each_long_path_is_made_real_once(self):
        real, seen = os.path.realpath, collections.Counter()
        def counted(p, *a, **k):
            if len(str(p)) > 10000: seen[str(p)] += 1
            return real(p, *a, **k)
        os.path.realpath = counted
        try: gate.command_boundaries(LINE)
        finally: os.path.realpath = real
        self.assertTrue(seen)
        self.assertEqual(set(seen.values()), {1}, seen.values())  # 0.25.104: 8 and 2

    def test_lstat_calls(self):  # the main bar: counted, not timed. 0.25.103 100,608, 0.25.104 250,642, now about 50,600
        stat, seen = os.lstat, [0]
        def counted(*a, **k):
            seen[0] += 1
            return stat(*a, **k)
        os.lstat = counted
        try: gate.command_boundaries(LINE)
        finally: os.lstat = stat
        self.assertLess(seen[0], 60000, seen[0])

    def test_times_one_realpath(self):  # a help beside the count
        best = []
        for _ in range(3):
            t = time.process_time(); os.path.realpath(os.path.join(gate._CWD[0], WORD)); one = time.process_time() - t
            t = time.process_time(); gate.command_boundaries(LINE); whole = time.process_time() - t
            best.append(whole / max(one, 1e-4))
        self.assertLess(min(best), 8, best)  # 0.25.103 about 6.5, 0.25.104 about 11.7


if __name__ == '__main__':
    unittest.main()
