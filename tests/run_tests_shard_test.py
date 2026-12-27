# -*- coding: utf-8 -*-
"""The unit tests split over several machines on GitHub: every file runs on exactly one of them, and `test` passes only when all did."""
import importlib.util, json, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/run_tests.py'
WORKFLOW = ROOT / '.github/workflows/test.yml'
spec = importlib.util.spec_from_file_location('zook_run_tests', str(SCRIPT))
runner = importlib.util.module_from_spec(spec); spec.loader.exec_module(runner)
PASSES = 'import unittest\nclass T(unittest.TestCase):\n    def test_it(self): pass\n'


def job(name):
    """One job of the workflow, as text, without comments."""
    text = re.sub(r'(^|\s)#.*$', '', WORKFLOW.read_text(encoding='utf-8'), flags=re.M)
    found = re.search(r'^  %s:\s*\n((?:    .*\n|\s*\n)*)' % name, text.partition('\njobs:')[2], re.M)
    return found.group(1) if found else ''


def shards():
    return [int(x) for x in re.search(r'shard: \[([^\]]*)\]', job('unit')).group(1).split(',')]


class Split(unittest.TestCase):
    def setUp(self):
        self.every = sorted(p.stem for p in (ROOT / 'tests').glob('*_test.py')); self.weights = runner.load_weights()

    def test_every_file_is_in_exactly_one_part(self):
        for count in (1, 2, 4, 7):
            parts = runner.split(self.every, count, self.weights)
            self.assertEqual(len(parts), count)
            self.assertEqual(sorted(n for p in parts for n in p), self.every)

    def test_same_split_every_time(self):
        self.assertEqual(runner.split(self.every, 4, self.weights), runner.split(self.every[::-1], 4, dict(reversed(list(self.weights.items())))))

    def test_parts_take_about_as_long(self):
        loads = [sum(self.weights.get(n, runner.DEFAULT_WEIGHT) for n in p) for p in runner.split(self.every, len(shards()), self.weights)]
        self.assertLess(max(loads) - min(loads), 0.05 * sum(loads) / len(loads), loads)

    def test_longest_goes_to_the_lightest(self):
        self.assertEqual(runner.split(['a', 'b', 'c', 'd'], 2, {'a': 100, 'b': 60, 'c': 50, 'd': 20}), [['a', 'd'], ['b', 'c']])

    def test_weights_file_is_sound(self):
        kept = json.loads(runner.WEIGHTS.read_text(encoding='utf-8'))
        self.assertTrue(kept); self.assertEqual(kept, self.weights)  # nothing in it had to be ignored


class Command(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='zook-shard-'); self.addCleanup(self.tmp.cleanup); self.root = Path(self.tmp.name)
        (self.root / 'scripts').mkdir(); (self.root / 'tests').mkdir(); shutil.copy(str(SCRIPT), str(self.root / 'scripts'))
        for name in ('a_test', 'b_test', 'c_test'): (self.root / 'tests' / (name + '.py')).write_text(PASSES, encoding='utf-8')
        self.weights = self.root / 'tests/shard_weights.json'
        self.weights.write_text(json.dumps({'a_test': 50, 'b_test': 30, 'c_test': 10}), encoding='utf-8')

    def run_it(self, *args):
        done = subprocess.run([sys.executable, str(self.root / 'scripts/run_tests.py'), *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
        return done.returncode, done.stdout.decode('utf-8', 'replace')

    def test_runs_its_part_and_says_so(self):
        (self.root / 'tests/.times.json').write_text(json.dumps({'c_test': 900}), encoding='utf-8')  # this Mac's own times do not count
        code, out = self.run_it('--shard', '2/2')
        self.assertEqual(code, 0, out); self.assertIn('第 2/2 份：2 個檔案，全部共 3 個', out)
        self.assertEqual(re.findall(r'^秒數 (\S+) [\d.]+$', out, re.M), ['b_test', 'c_test'])

    def test_failure_in_a_part_fails_it(self):
        (self.root / 'tests/a_test.py').write_text(PASSES.replace('pass', 'self.fail()'), encoding='utf-8')
        self.assertEqual(self.run_it('--shard', '1/2')[0], 1); self.assertEqual(self.run_it('--shard', '2/2')[0], 0)

    def test_empty_part_fails(self):
        code, out = self.run_it('--shard', '4/4')
        self.assertEqual(code, 1, out); self.assertIn('沒有任何測試檔', out)

    def test_wrong_arguments(self):
        for args in (['0/4'], ['5/4'], ['1/0'], ['1'], ['a/b'], ['-1/4'], ['1/4/2'], [''], ['1/2', 'a_test']):
            code, out = self.run_it('--shard=' + args[0], *args[1:])
            self.assertEqual(code, 2, (args, out)); self.assertNotIn('Ran ', out)

    def test_without_shard_everything_runs(self):
        code, out = self.run_it()
        self.assertEqual(code, 0, out); self.assertIn('Ran 3 tests', out); self.assertNotIn('秒數', out)

    def test_weights_from_github_logs(self):
        one, two = self.root / 'one.log', self.root / 'two.log'
        one.write_text('2026-12-26T23:36:47.9123780Z 秒數 a_test 12.5\n2026-12-26T23:36:47.9123780Z 秒數 gone_test 9.0\n', encoding='utf-8')
        two.write_text('unit (2)\tUnit tests\t2026-12-26T23:36:47.9Z 秒數 b_test 7.0\n', encoding='utf-8')
        code, out = self.run_it('--weights-from', str(one), str(two))
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(self.weights.read_text(encoding='utf-8')), {'a_test': 12.5, 'b_test': 7.0, 'c_test': 10})
        one.write_text('nothing here\n', encoding='utf-8'); before = self.weights.read_bytes()
        self.assertEqual(self.run_it('--weights-from', str(one))[0], 2)
        self.assertEqual(self.run_it('--weights-from', str(two), '--shard', '1/2')[0], 2)
        self.assertEqual(self.weights.read_bytes(), before)


class Workflow(unittest.TestCase):
    def test_parts_match_the_matrix(self):
        self.assertIn('run_tests.py --shard ${{ matrix.shard }}/${{ strategy.job-total }}\n', job('unit'))  # the number of parts follows the matrix
        self.assertEqual(shards(), list(range(1, len(shards()) + 1)))
        self.assertIn('fail-fast: false', job('unit')); self.assertNotIn('continue-on-error', job('unit'))

    def test_required_check_needs_every_part(self):
        gate = job('test')
        self.assertRegex(gate, r'(?m)^    needs: unit$'); self.assertRegex(gate, r'(?m)^    if: always\(\)$')
        self.assertIn('RESULT: ${{ needs.unit.result }}', gate); self.assertNotIn('continue-on-error', gate)
        command = re.search(r'^\s*run: (.*)$', gate, re.M).group(1).strip()
        for result, code in (('success', 0), ('failure', 1), ('cancelled', 1), ('skipped', 1), ('', 1)):
            done = subprocess.run(['/bin/bash', '-e', '-c', command], env={'RESULT': result, 'PATH': '/usr/bin:/bin'}, stdout=subprocess.DEVNULL)
            self.assertEqual(done.returncode, code, result)

    def test_required_names_and_the_app_check(self):
        for name in ('test', 'e2e'): self.assertTrue(job(name)); self.assertNotRegex(job(name), r'(?m)^    name:')
        for step in ('npx playwright test', 'scripts/build.sh', 'scripts/check_app.py build/Zook.app'): self.assertIn(step, job('e2e'))

    def test_only_an_older_run_of_the_same_pull_request_is_cancelled(self):
        text = WORKFLOW.read_text(encoding='utf-8')
        self.assertIn('group: test-${{ github.event.pull_request.number || github.run_id }}', text)
        self.assertIn("cancel-in-progress: ${{ github.event_name == 'pull_request' }}", text)
        self.assertRegex(text, r'(?m)^permissions:\n  contents: read\n\n')


if __name__ == '__main__': unittest.main()
