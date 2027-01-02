#!/usr/bin/env python3
"""Run every test file at the same time, a few at once, instead of one after another.

    /usr/bin/python3 scripts/run_tests.py            # all of tests/*_test.py
    /usr/bin/python3 scripts/run_tests.py -j 4       # at most 4 files at once
    /usr/bin/python3 scripts/run_tests.py intro_test gate_test
    /usr/bin/python3 scripts/run_tests.py --strict           # a file that only passes when run again fails the run
    /usr/bin/python3 scripts/run_tests.py --shard 1/4         # the first of 4 parts, as on GitHub: every machine splits the same way
    /usr/bin/python3 scripts/run_tests.py --weights-from *.log  # update tests/shard_weights.json from the logs of those parts

Each test file runs in a process of its own (its own temporary folders and its own Zook servers on free ports), so files do
not share anything, and is loaded exactly as `unittest discover -s tests` always loaded it. The longest files start first.
A file passes only when unittest really ran tests in it and said OK; no tests, no summary, a crash or a timeout is a failure.
A file that fails is run once more on its own: if it passes then, it is listed as 不穩定 with the first failure printed, so a
busy machine does not fail the run but the flaky test is still seen (--strict fails it). Exit code 0 when every file passed, 1 otherwise.
The same command runs on GitHub (.github/workflows/test.yml).
"""
import argparse, concurrent.futures, json, os, pathlib, re, signal, subprocess, sys, tempfile, time

ROOT = pathlib.Path(__file__).resolve().parents[1]
TIMES = ROOT / 'tests' / '.times.json'  # how long each file took last time, so the longest start first (not committed)
WEIGHTS = ROOT / 'tests' / 'shard_weights.json'  # seconds per file on GitHub (committed), so --shard splits the same everywhere
DEFAULT_WEIGHT = 13.0  # seconds for a file not in it yet: about the average
FILE_TIMEOUT = 900  # seconds one test file may take
# Switches a caller may have in its own environment that would change what a test checks; each test sets what it needs.
CLEAR_ENV = ('ZOOK_NO_INTRO',)
# The caller's AI provider keys stay out too: a test must never be able to reach a real account. Fake ones are set by each test.
API_KEY_ENV = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN', 'CLAUDE_CODE_OAUTH_TOKEN', 'OPENAI_API_KEY', 'CODEX_API_KEY',
               'XAI_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'CURSOR_API_KEY')
# This Mac's own setup stays out of the tests, as on GitHub: no CLIs found in its install folders (a test lists its own),
# and no login shell read for its variables. Each test can still set them itself.
TEST_ENV = {'ZOOK_CLI_DIRS': '', 'ZOOK_SHELL_ENV': '0'}


RUN_MARK = 'zt%d-%s' % (os.getpid(), os.urandom(4).hex())  # in the environment of everything a test file starts


def program(words):
    """The program and its script only: never its arguments (a test may pass a password) or environment."""
    name = os.path.basename(words[0]) if words else ''
    script = words[1] if len(words) > 1 and 'python' in name.lower() and words[1].endswith('.py') else ''  # a Python script's own name
    return (name + ' ' + os.path.basename(script)).strip()


def proc_marked(mark, root='/proc'):
    """[(pid, program)] on Linux, from each process's own environment file (readable for this user's processes only)."""
    want, found = ('ZOOK_TEST_RUN=' + mark).encode(), []
    try: entries = os.listdir(root)
    except OSError: return []
    for pid in entries:
        if not pid.isdigit() or int(pid) == os.getpid(): continue
        try:
            with open(os.path.join(root, pid, 'environ'), 'rb') as f: environ = f.read()
            if want not in environ.split(b'\0'): continue
            with open(os.path.join(root, pid, 'cmdline'), 'rb') as f: command = f.read()
        except OSError: continue  # ended meanwhile, or another user's
        found.append((int(pid), program(command.decode('utf-8', 'replace').rstrip('\0').split('\0'))))
    return sorted(found)


def ps_marked(mark):
    """[(pid, program)] on macOS, where only ps -E shows another process's environment."""
    try: lines = subprocess.run(['/bin/ps', '-E', '-axww', '-o', 'pid=,command='], capture_output=True, text=True, timeout=20).stdout.splitlines()
    except (OSError, subprocess.SubprocessError): return []
    pids = []
    for line in lines:
        pid, _, rest = line.strip().partition(' ')
        if 'ZOOK_TEST_RUN=' + mark + ' ' in rest + ' ' and pid.isdigit() and int(pid) != os.getpid(): pids.append(pid)
    if not pids: return []
    try: named = subprocess.run(['/bin/ps', '-ww', '-o', 'pid=,command=', '-p', ','.join(pids)], capture_output=True, text=True, timeout=20).stdout.splitlines()
    except (OSError, subprocess.SubprocessError): named = []
    out = {int(l.split()[0]): program(l.strip().partition(' ')[2].split()) for l in named if l.strip()}
    return [(int(p), out.get(int(p), '')) for p in pids]


def leftovers(mark):
    """Processes a test file started that are still running (servers, runners, stand-in CLIs): found by the mark in their
    environment."""
    return proc_marked(mark) if sys.platform.startswith('linux') else ps_marked(mark)


def sweep(mark):
    """End what a test file left running (a moment first: a runner may still be finishing), and say what it was."""
    end = time.monotonic() + 10
    while leftovers(mark) and time.monotonic() < end: time.sleep(0.5)
    left = leftovers(mark)
    if not left: return []  # nothing to end: no waiting
    for sig in (signal.SIGTERM, signal.SIGKILL):
        for pid, _ in leftovers(mark):
            try: os.kill(pid, sig)
            except OSError: pass
        if sig == signal.SIGTERM: time.sleep(2)
    return left


def run_one(name):
    started = time.monotonic()
    env = {k: v for k, v in os.environ.items() if k not in CLEAR_ENV + API_KEY_ENV}; env['PYTHONDONTWRITEBYTECODE'] = '1'
    env.update(TEST_ENV)
    mark = '%s-%s' % (RUN_MARK, name); env['ZOOK_TEST_RUN'] = mark
    proc = subprocess.Popen([sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', name + '.py'], cwd=str(ROOT),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, start_new_session=True)
    try: out, _ = proc.communicate(timeout=FILE_TIMEOUT); why = ''
    except subprocess.TimeoutExpired:
        try: os.killpg(proc.pid, signal.SIGKILL)  # the file and every server it started
        except OSError: pass
        out, _ = proc.communicate(); why = '超過 %d 秒，已停止' % FILE_TIMEOUT
    text = out.decode('utf-8', 'replace')
    left = sweep(mark)
    if left:  # a test that leaves processes behind fails: they pile up and end in crash reports later
        text += '\n\n留下沒關掉的程序（已結束它們）：\n' + '\n'.join('  %d %s' % x for x in left) + '\n'; why = why or '留下沒關掉的程序'
    # unittest's own summary is the last 「Ran N tests」 line followed by OK or FAILED; anything a test printed earlier does not count.
    summary = list(re.finditer(r'^Ran (\d+) tests? in [\d.]+s\s*\n\s*\n(OK|FAILED)(?: \(([^)]*)\))?\s*$', text, re.M))
    last = summary[-1] if summary else None
    ran = int(last.group(1)) if last else 0
    found = re.search(r'skipped=(\d+)', last.group(3) or '') if last else None
    skipped = int(found.group(1)) if found else 0
    if not why:
        why = ('程序異常結束（%s）' % proc.returncode) if proc.returncode < 0 else '沒有 unittest 的結果' if not last else '沒有載入任何測試' if ran == 0 else ''
    ok = not why and proc.returncode == 0 and last.group(2) == 'OK'
    return dict(name=name, ok=ok, ran=ran, skipped=skipped, seconds=time.monotonic() - started, output=text + ('\n（%s）' % why if why else ''))


def load_times(path=None):
    try: past = json.loads((path or TIMES).read_text(encoding='utf-8'))
    except (OSError, ValueError): return {}
    if not isinstance(past, dict): return {}
    return {k: float(v) for k, v in past.items() if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool)}


def load_weights():
    return {k: v for k, v in load_times(WEIGHTS).items() if 0 < v < float('inf')}


def split(names, count, weights):
    """The files in `count` parts that take about as long: the longest first, each to the part with the least so far."""
    parts, loads = [[] for _ in range(count)], [0.0] * count
    for name in sorted(names, key=lambda n: (-weights.get(n, DEFAULT_WEIGHT), n)):
        i = min(range(count), key=lambda k: (loads[k], k))
        parts[i].append(name); loads[i] += weights.get(name, DEFAULT_WEIGHT)
    return parts


def weights_from(logs, every):
    """Take the 「秒數」 lines of --shard runs into the weights file; a file in none of the logs keeps the weight it had."""
    found = {}
    for log in logs:
        try: text = pathlib.Path(log).read_text(encoding='utf-8', errors='replace')
        except OSError as e: print('讀不到 %s：%s' % (log, e.strerror), file=sys.stderr); return 2
        found.update((n, float(s)) for n, s in re.findall(r'(?:^|\s)秒數 (\w+) (\d+\.\d+)\s*$', text, re.M))
    found = {n: max(s, 0.1) for n, s in found.items() if n in every}
    if not found: print('這些記錄裡沒有每檔秒數。', file=sys.stderr); return 2
    kept = {n: s for n, s in load_weights().items() if n in every}
    WEIGHTS.write_text(json.dumps(dict(kept, **found), indent=0, sort_keys=True) + '\n', encoding='utf-8')
    print('已更新 %d 個檔案的秒數（全部 %d 個）。' % (len(found), len(every))); return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('names', nargs='*', help='test files to run (without .py); all of them when left out')
    ap.add_argument('-j', type=int, default=0, help='files at once (default: the number of processors, at most 8)')
    ap.add_argument('--shard', metavar='I/N', help='run only part I of N')
    ap.add_argument('--weights-from', nargs='+', metavar='LOG', help='update the seconds per file from these logs, and run nothing')
    ap.add_argument('--strict', action='store_true', help='a file that only passes on its second run counts as failed')
    args = ap.parse_args()
    shard = re.fullmatch(r'([0-9]{1,4})/([0-9]{1,4})', args.shard or '')
    if args.shard is not None and not (shard and 1 <= int(shard.group(1)) <= int(shard.group(2))): ap.error('--shard 要寫成 1/4 這樣')
    if bool(args.names) + (args.shard is not None) + bool(args.weights_from) > 1: ap.error('測試檔名、--shard、--weights-from 只能用一種')
    every = sorted(p.stem for p in (ROOT / 'tests').glob('*_test.py'))
    if args.weights_from: return weights_from(args.weights_from, every)
    unknown = [n for n in args.names if n not in every]
    if unknown: print('找不到這些測試檔：' + ', '.join(unknown), file=sys.stderr); return 2
    names = list(args.names or every)
    if not names: print('沒有任何測試檔。', file=sys.stderr); return 2
    past = load_times()
    if shard:
        names = split(every, int(shard.group(2)), load_weights())[int(shard.group(1)) - 1]  # already the longest first
        print('第 %s 份：%d 個檔案，全部共 %d 個' % (args.shard, len(names), len(every)), flush=True)
        if not names: print('這一份沒有任何測試檔。', file=sys.stderr); return 1
    else: names.sort(key=lambda n: -past.get(n, 30.0))  # the longest first, so one slow file does not finish last on its own
    workers = args.j or max(2, min(8, os.cpu_count() or 2))
    started = time.monotonic(); results, flaky = [], []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        first = list(pool.map(run_one, names))
    for result in first:
        if not result['ok']:
            again = run_one(result['name'])  # alone, on a quieter machine
            if again['ok']:
                flaky.append((result['name'], re.findall(r'^(?:FAIL|ERROR): (\S+)', result['output'], re.M), result['output']))
                print('\n==== %s 第一次失敗，單獨重跑通過：不穩定（%.0f 秒）====\n%s' % (result['name'], result['seconds'], result['output'].rstrip()), flush=True)
            else:
                print('\n==== %s 失敗（兩次都失敗）====\n---- 第一次 ----\n%s\n---- 單獨重跑 ----\n%s' % (result['name'], result['output'].rstrip(), again['output'].rstrip()), flush=True)
            result = again
        results.append(result)
    try:
        fd, temp = tempfile.mkstemp(dir=str(TIMES.parent), prefix='.times-')
        with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(dict(past, **{r['name']: round(r['seconds'], 1) for r in results}), f, indent=0)
        os.replace(temp, str(TIMES))  # whole, so two runs at once never leave half a file
    except OSError: pass
    if shard:
        for r in results: print('秒數 %s %.1f' % (r['name'], r['seconds']))  # for --weights-from
    failed = [r['name'] for r in results if not r['ok']]
    if args.strict: failed += [n for n, _, _ in flaky]
    total, skipped = sum(r['ran'] for r in results), sum(r['skipped'] for r in results)
    slowest = sorted(results, key=lambda r: -r['seconds'])[:5]
    print('\nRan %d tests in %.0fs（%d 個檔案、同時 %d 個；最久：%s）' % (total, time.monotonic() - started, len(results), workers, '、'.join('%s %.0fs' % (r['name'], r['seconds']) for r in slowest)))
    if flaky:
        print('不穩定（重跑才通過）：' + ', '.join('%s（%s）' % (n, '、'.join(t) or '沒有測試名稱') for n, t, _ in flaky))
        try:  # kept whole on disk, so whoever saw only the last lines can still attach the first failure
            fd, log = tempfile.mkstemp(prefix='zook-flaky-', suffix='.log')
            with os.fdopen(fd, 'w', encoding='utf-8') as f: f.write('\n\n'.join('==== %s ====\n%s' % (n, out) for n, _, out in flaky))
            print('第一次失敗的完整輸出：' + log)
        except OSError: pass
    print('FAILED: ' + ', '.join(failed) if failed else 'OK' + (' (skipped=%d)' % skipped if skipped else ''))
    return 1 if failed else 0


if __name__ == '__main__': sys.exit(main())
