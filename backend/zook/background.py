# 背景執行 (#35): a reply's CLI runs under backend/runner.py, a small program of its own, so closing Zook or installing an update
# does not stop it. Loaded by backend/server.py into one shared namespace.
#
# - Zook starts the runner and reads the CLI's output from the files the runner writes (HostedProc looks like the process Zook
#   used to start itself, so the code that waits for a reply, kept CLIs included, is unchanged).
# - Closing Zook with 「結束時繼續在背景跑」 on: a one-to-one reply under a runner is left running and stays 進行中 in the saved
#   data. An action waiting for approval is let go unanswered (the runner asks again later); nothing is approved on the way out.
# - Opening Zook again: such a reply is taken up where it is. Its CLI's output so far is read, then followed as it grows; tool
#   calls reach the new Zook through the runner; a reply that ended meanwhile is simply finished. A reply whose runner is gone
#   (the Mac restarted, it was ended by force) is left to 接著做 (resume.py).
# - Zook's own key lives in the macOS Keychain (one per Mac, made the first time) and never leaves Zook. Each run gets two secrets
#   made from it and a random salt kept with the reply: the CLI's tool token and the run's control key. So a later Zook can make
#   them again, and one run's secrets are no use for another. No secret is sent over a connection: requests are signed with
#   them (nonce and time), answers carry a proof over that nonce (runner.py). Group and task replies, and Zook's own internal
#   ones, still stop when Zook closes.
import hmac
import http.client
import urllib.parse
import select
import socket
import stat

RUNNER_SCRIPT = pathlib.Path(__file__).with_name('runner.py')  # __file__ is backend/server.py in this namespace
RUNNER_KEY_SERVICE = 'Zook runner key'  # its own Keychain service: never mistaken for an account's API key
RUNNER_VERSION = 2
BG_KEY_LOCK = threading.Lock()
BG_BEGAN = time.time()  # when this Zook started: a call signed before then was meant for an earlier one


def bg_sign(key, *parts):
    return hmac.new(key.encode(), b'\n'.join(p if isinstance(p, bytes) else str(p).encode() for p in parts), 'sha256').hexdigest()


def _bg_key_read():
    """('ok', key), ('missing', '') or ('error', ''): a Keychain that cannot be read right now is never taken for an empty one."""
    folder = os.environ.get('ZOOK_SECRETS_DIR')
    if folder:
        try: return 'ok', (pathlib.Path(folder) / 'runner-key').read_text().strip()
        except FileNotFoundError: return 'missing', ''
        except OSError: return 'error', ''
    try: p = subprocess.run(['/usr/bin/security', 'find-generic-password', '-s', RUNNER_KEY_SERVICE, '-a', 'runner', '-w'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=20)
    except (OSError, subprocess.TimeoutExpired): return 'error', ''
    value = p.stdout.decode('utf-8', 'replace').strip()
    return ('ok', value) if p.returncode == 0 and value else ('missing', '') if p.returncode == 44 else ('error', '')


def _bg_key_make(value):
    """A new key, on stdin only (security -i); never replaces one that is there."""
    folder = os.environ.get('ZOOK_SECRETS_DIR')
    if folder:
        fd = os.open(str(pathlib.Path(folder) / 'runner-key'), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as f: f.write(value)
        return
    subprocess.run(['/usr/bin/security', '-i'], input=('add-generic-password -s "%s" -a runner -w %s\n' % (RUNNER_KEY_SERVICE, value)).encode(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)


def bg_on(store): return store.data['settings'].get('backgroundRuns') is not False


def bg_fits(job):
    """Only a reply in a one-to-one conversation is left running: a group's and a task's flow live in Zook itself."""
    return bool(job.get('chatId')) and not job.get('groupId') and not job.get('internal')


def bg_key(store):
    """The key Zook uses to reach a runner, also after a restart. Zook's own data folder keeps it in the Keychain; a test's folder
    keeps it in memory, or in its own secrets folder (ZOOK_SECRETS_DIR)."""
    if store.__dict__.get('_bg_key'): return store.__dict__['_bg_key']
    with BG_KEY_LOCK: return store.__dict__.get('_bg_key') or _bg_key_find(store)  # read once, also when two replies start together


def _bg_key_find(store):
    real = str(store.dir).startswith(str(pathlib.Path.home() / 'Library' / 'Application Support') + os.sep)
    key = ''
    if real or os.environ.get('ZOOK_SECRETS_DIR'):
        state, key = _bg_key_read()
        if state == 'missing':
            try: _bg_key_make(secrets.token_urlsafe(32))
            except (OSError, subprocess.TimeoutExpired): pass
            state, key = _bg_key_read()
        if state != 'ok': key = ''
    key = key or secrets.token_urlsafe(32)  # no Keychain: replies still run apart, they just cannot be taken up after a restart
    store.__dict__['_bg_key'] = key
    return key


def bg_secret(store, kind, name, salt):
    """One run's secret (kind 'worker' or 'control'), made again the same from Zook's key, the run's folder name and salt."""
    return bg_sign(bg_key(store), 'run', kind, name, salt)


def bg_token(app, job, name=None):
    """Lock held, before the CLI's tool token is made. The token for a reply that runs (or ran) under a runner, or None: taken up
    after a restart, the one its CLI already has; a new run, a fresh salt kept with the reply."""
    store = app.store; known = job.get('runner') or {}
    if job.get('reattach') and known.get('dir'): return bg_secret(store, 'worker', known['dir'], str(known.get('salt') or ''))
    if not bg_on(store) or not bg_fits(job): return None
    if name: return bg_secret(store, 'worker', name, '')  # a kept CLI: its name is new and random already
    job['runnerSalt'] = secrets.token_hex(8)
    return bg_secret(store, 'worker', job['id'], job['runnerSalt'])


def bg_signed(app, headers, token, raw, path):
    """Whether a tool call is signed with this token for this very address (Zook's port and the path), once and recently."""
    nonce, when = headers.get('X-Zook-Nonce') or '', headers.get('X-Zook-Time') or ''
    target = '%d%s' % (app.server_address[1], path)
    if not token or not hmac.compare_digest(headers.get('X-Zook-Sig') or '', bg_sign(token, 'call', nonce, when, target, raw)): return False
    try: when = int(when)
    except ValueError: return False
    now = time.time(); seen = app.__dict__.setdefault('bg_nonces', {}); began = BG_BEGAN
    # Signed before this Zook started: it was for an earlier one (the runner signs a held call again when it sends it).
    if not re.fullmatch(r'[0-9a-f]{32}', nonce) or abs(now - when / 1000) > 300 or when / 1000 < began or nonce in seen: return False  # milliseconds
    for old in [n for n, t in seen.items() if now - t > 900]: del seen[old]
    seen[nonce] = now; return True


def bg_worker(handler, ident):
    """(worker, job, body) for a tool call that proves it holds the reply's token (signed, or the token itself as before), else
    None. Read before the store lock is taken, so the time the call may wait is counted from when it came."""
    app = handler.server; bg_left(handler)
    try: size = int(handler.headers.get('Content-Length') or 0)
    except ValueError: size = 0
    raw = handler.rfile.read(size) if 0 < size <= MAX_BODY else b''
    auth = handler.headers.get('Authorization', '')
    path = urllib.parse.urlsplit(handler.path).path
    check = lambda token: bool(token) and (bg_signed(app, handler.headers, token, raw, path) or hmac.compare_digest(auth, 'Bearer ' + token))
    with app.store.lock:
        if ident.startswith('live-'):  # a CLI kept open between messages: the reply it is answering right now
            worker, job = live_worker(app, ident, check); token = getattr(app.__dict__.get('live_ids', {}).get(ident), 'token', None)
        else:
            worker = app.workers.get(ident); job = app.store.find('jobs', ident); token = (worker or {}).get('token')
            worker = worker if worker and check(token) else None
        if not (worker and job and job['status'] == 'running'): return None
    me = threading.current_thread()
    if (me.zook_deadline and time.monotonic() >= me.zook_deadline) or client_gone(handler.connection): raise ValueError('呼叫的 CLI 已不再等待。')  # nothing is done for it
    me.zook_token = token  # its answer is proved with it (bg_answer)
    try: body = whole_text(json.loads(raw))
    except ValueError: raise ValueError('無效或過大的 JSON。')
    if not isinstance(body, dict): raise ValueError('無效或過大的 JSON。')
    handler.last_body = body
    return worker, job, body


class _NoInput:
    def write(self, data): return len(data)
    def flush(self): pass
    def close(self): pass


class TailFile:
    """The CLI's output as the runner writes it, read like the pipe it used to be: a read waits for more until the run has ended."""
    def __init__(self, path, owner, offset=0):
        self.path, self.owner, self.pos, self.f, self.closed, self.buf = path, owner, offset, None, False, b''

    def read1(self, n=65536):
        while not self.closed:
            ended = self.owner.poll() is not None
            if self.f is None:
                try: self.f = open(str(self.path), 'rb'); self.f.seek(self.pos)
                except OSError: self.f = None
            data = self.f.read(n) if self.f else b''
            if data or ended: return data
            time.sleep(0.05)
        return b''

    def readline(self, limit=-1):
        while True:
            at = self.buf.find(b'\n')
            if at >= 0 or 0 < limit <= len(self.buf):
                cut = at + 1 if at >= 0 else limit
                if limit > 0: cut = min(cut, limit)
                line, self.buf = self.buf[:cut], self.buf[cut:]; return line
            chunk = self.read1()
            if not chunk: line, self.buf = self.buf, b''; return line
            self.buf += chunk

    def close(self):
        self.closed = True
        try:
            if self.f: self.f.close()
        except OSError: pass


class _AfterStart:
    """A runner's input. Its first line is its settings (sent off to the side, bg_popen), so what Zook writes for the CLI waits
    until the runner has reported its CLI (or failed to). fed: every message queued for it is written through (or never will be),
    for bg_starting. A kept CLI's message, or one added during its reply, is counted when it is queued (expect) and when flushed."""
    def __init__(self, pipe, settled, fed): self.pipe, self.settled, self.fed, self.waiting, self.lock = pipe, settled, fed, 0, threading.Lock()
    def expect(self):
        with self.lock: self.waiting += 1; self.fed.clear()
    def write(self, data):
        self.settled.wait(30)
        try: return self.pipe.write(data)
        except BaseException:
            with self.lock: self.waiting = 0; self.fed.set()  # its writer stops: what is queued will never get there
            raise
    def flush(self):
        try: self.pipe.flush()
        finally:
            with self.lock:
                self.waiting = max(0, self.waiting - 1)
                if not self.waiting: self.fed.set()  # written through to the runner, not only buffered here
    def close(self):
        try: self.pipe.close()
        finally: self.fed.set()


class HostedProc:
    """A CLI under a runner, with the parts of a subprocess.Popen that Zook uses. pid is the CLI's own (its process group).
    Made without info, it is still starting (#290): pid and port are known once its runner reports them (load, bg_ready)."""
    def __init__(self, folder, info, key, runner=None, offset=0, salt='', started='', runner_pid=0):
        self.folder, self.key, self.runner, self.salt, self.started = pathlib.Path(folder), key, runner, salt, started  # key: this run's control key
        self.pid = self.port = None; self.runner_pid = int(runner_pid or 0)
        self.ready, self.settled, self.fed, self.start_by, self.job_id, self.adopting = threading.Event(), threading.Event(), threading.Event(), 0.0, '', False
        if not runner: self.fed.set()  # taken up after a restart: nothing more is written to it
        if info: self.take(info)
        self.returncode, self.stopped, self.checked = None, '', 0.0
        self.stdin = _AfterStart(runner.stdin, self.settled, self.fed) if runner else _NoInput()
        self.stdout, self.stderr = TailFile(self.folder / 'out', self, offset), TailFile(self.folder / 'err', self)

    def take(self, info):
        self.pid, self.runner_pid, self.port = int(info['cli']), int(info['runner']), int(info['port']); self.ready.set(); self.settled.set()

    def load(self):
        """Whether its runner has reported its CLI: read once it is there, only from this very runner."""
        if self.ready.is_set(): return True
        info = bg_info(self.folder)
        if info and (not self.runner_pid or info['runner'] == self.runner_pid): self.take(info)
        return self.ready.is_set()

    def poll(self):
        if self.returncode is not None: return self.returncode
        if self.runner: self.runner.poll()  # collected, so it does not stay behind as a zombie
        try: ended = json.loads((self.folder / 'exit').read_text())
        except (OSError, ValueError): ended = None
        if isinstance(ended, dict):
            self.returncode, self.stopped = int(ended.get('code') if isinstance(ended.get('code'), int) else 1), str(ended.get('stopped') or '')
        elif time.monotonic() - self.checked > 1:
            self.checked = time.monotonic()
            gone = self.runner.poll() is not None if self.runner else not runner_alive(self.folder, self.runner_pid, self.started)
            if gone and not (self.folder / 'exit').exists() and not (self.load() and pid_alive(self.pid)): self.returncode = -9  # ended by force, with its CLI
        return self.returncode

    def wait(self, timeout=None):
        end = None if timeout is None else time.monotonic() + timeout
        while self.poll() is None:
            if end is not None and time.monotonic() >= end: raise subprocess.TimeoutExpired('zook-runner', timeout)
            time.sleep(0.05)
        return self.returncode

    def control(self, value):
        """Signed with the runner key (the key itself is never sent); the answer must prove it came from the runner."""
        if not self.load(): raise OSError('the runner is still starting')
        body, nonce, when = json.dumps(value).encode(), secrets.token_hex(16), str(int(time.time() * 1000))
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)
        try:
            conn.request('POST', '/control', body, {'Content-Type': 'application/json', 'X-Zook-Nonce': nonce, 'X-Zook-Time': when, 'X-Zook-Sig': bg_sign(self.key, 'control', nonce, when, self.folder.name, body)})
            response = conn.getresponse(); data = response.read(65536)
            if response.status != 200 or not hmac.compare_digest(response.getheader('X-Zook-Proof') or '', bg_sign(self.key, 'runner', nonce, response.status, data)): raise OSError('not the runner')
            return json.loads(data or b'{}')
        finally: conn.close()

    def signal(self, sig, strays=True):
        """Through the runner, which ends the CLI's whole group while the CLI is not collected yet (so its number is still its own).
        A runner that cannot be reached is asked to end it with SIGTERM, when it is still that runner (pid and start time). The
        CLI's own number is never signalled from here. Nothing once it ended."""
        if self.poll() is not None: return False
        if not self.load() and self.runner is not None:  # still starting, under this Zook: ended (its CLI never starts, or goes with it)
            try: self.runner.send_signal(signal.SIGKILL if sig == signal.SIGKILL else signal.SIGTERM); return True
            except OSError: return False
        try: return bool(self.control({'action': 'signal', 'sig': int(sig), 'strays': strays}).get('sent'))
        except (OSError, ValueError, http.client.HTTPException): return bg_kill_runner(self.folder, self.runner_pid, self.started, signal.SIGKILL if sig == signal.SIGKILL else signal.SIGTERM)

    def size(self):
        try: return (self.folder / 'out').stat().st_size
        except OSError: return 0


def pid_alive(pid):
    try: os.kill(pid, 0); return True
    except ProcessLookupError: return False
    except OSError: return True


def runner_alive(folder, pid, started=''):
    """The runner of this folder is still running: that pid, started when it was (a recycled pid has another start time), for
    this folder."""
    return runner_state(folder, pid, started) == 'yes'


def runner_state(folder, pid, started):
    """'yes' (that runner), 'no' (gone, or the number is someone else's now) or 'unsure' (alive, but ps could not say who)."""
    if not pid_alive(pid): return 'no'
    when, command = process_started(pid)
    if not when: return 'unsure'
    return 'yes' if started and when == started and str(folder) in (command or '') else 'no'


def bg_kill_runner(folder, pid, started, sig=signal.SIGTERM):
    """Ask a runner that cannot be reached to stop: its SIGTERM ends its CLI's whole group (runner.py); a forced stop (SIGKILL)
    ends it at once and its placeholder ends the group. Only that very runner."""
    if not runner_alive(folder, pid, started): return False
    try: os.kill(int(pid), sig); return True
    except OSError: return False


def bg_info(folder):
    try: info = json.loads((pathlib.Path(folder) / 'info').read_text())
    except (OSError, ValueError): return None
    ok = isinstance(info, dict) and info.get('v') == RUNNER_VERSION and all(isinstance(info.get(k), int) and not isinstance(info.get(k), bool) for k in ('cli', 'runner', 'port'))
    return info if ok else None


def bg_popen(app, job, args, cwd, env, use_stdin, kind, live=False, name=None):
    """Lock held. The CLI for this reply: under a runner when it may go on while Zook is closed, otherwise started as before.
    A reply being taken up after a restart gets its running CLI back instead. A runner's report of its CLI is waited for after the
    lock is let go (bg_ready): only what must be on disk before the runner gets its settings is done here."""
    store = app.store
    if job.get('reattach') and job.get('runner'): return bg_adopt(app, job)
    base = store.dir / 'runs'
    if not bg_on(store) or not bg_fits(job) or not RUNNER_SCRIPT.is_file() or base.is_symlink() or not base.is_dir():
        return worker_popen(app, args, cwd, env, use_stdin or live, kind)
    os.chmod(str(base), 0o700)
    folder = base / (name or job['id'])
    if os.path.lexists(str(folder)): bg_remove(folder)
    folder.mkdir(mode=0o700); (folder / '.zook-run').write_text('')  # Zook's own: the only kind of folder bg_sweep removes
    given, handed = worker_handed(store, env, args, cwd, kind, folder)  # the token in a file, not in the CLI's environment (workerfile.py)
    url = env.get('ZOOK_WORKER_URL') or ''; long = bool(job.get('long')); salt = '' if live else (job.pop('runnerSalt', '') or secrets.token_hex(8))
    cfg = dict(dir=str(folder), args=[str(a) for a in args], cwd=str(cwd), env=dict(given, PWD=str(cwd)), stdin=bool(use_stdin or live), live=live,
               key=bg_secret(store, 'control', folder.name, salt), token=env.get('ZOOK_WORKER_TOKEN') or '', ident=url.rsplit('/', 1)[-1] if url else '', url=url,
               quiet=runner_quiet(kind, job), quiet_why=quiet_reason(kind, runner_quiet(kind, job)), limit=LONG_JOB_TIMEOUT if long else max(JOB_HARD_TIMEOUT, JOB_TIMEOUT),
               wait=int(env.get('ZOOK_TOOL_WAIT') or tool_wait(False)), hold=int(env.get('ZOOK_TOOL_WAIT') or tool_wait(False)) + 60, zook_pid=os.getpid(),
               max_out=MAX_CLI_OUTPUT * (16 if live else 1) + 65536)  # a kept CLI's file holds every reply it gave
    log = os.open(str(folder / 'log'), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    try: runner = subprocess.Popen([sys.executable, '-I', str(RUNNER_SCRIPT), str(folder)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log, start_new_session=True, cwd=str(folder))
    finally: os.close(log)
    # On disk before the runner gets its settings, so before the CLI can do anything: a crash from here on finds the run again.
    started = process_started(runner.pid)[0]
    if not started:  # it could not be told apart from another process later: this reply runs the usual way instead
        runner.kill(); runner.wait(); bg_remove(folder); worker_keep(app, handed, runner)
        return worker_popen(app, args, cwd, env, use_stdin or live, kind)
    job['runner'] = dict(dir=folder.name, salt=salt, live=bool(live), offset=0, cost=0.0, pid=runner.pid, started=started, gate=bg_gate(store, job, env, folder.name, [env.get('ZOOK_GATE_MARK'), '', 0]), added=len(job.get('addedText') or [])); store.save()
    def send():
        try: runner.stdin.write(json.dumps(cfg, ensure_ascii=False).encode('utf-8') + b'\n'); runner.stdin.flush()
        except (OSError, ValueError): pass
    threading.Thread(target=send, daemon=True).start()  # a runner that does not read never holds Zook here
    # Its report is waited for after the lock is let go (bg_ready, #290): a slow start never holds up the rest of Zook.
    proc = HostedProc(folder, None, cfg['key'], runner, 0, salt, started, runner.pid)
    proc.start_by, proc.job_id = time.monotonic() + 15, job['id']; worker_keep(app, handed, proc)
    if not (use_stdin or live): proc.fed.set()  # its prompt is in its arguments: nothing is written to it
    return proc


def bg_ready(app, proc):
    """Outside the store lock (#290): wait until the runner of a CLI just started (or taken up) reports it. Until then the run is
    on disk already (job.runner) and in app.processes, so a stop finds it: its runner is ended (HostedProc.signal) and never starts
    the CLI, or ends it. Zook closing waits for it (bg_starting). Raises when it does not get there, and nothing of it is left running."""
    turn = proc if isinstance(proc, LiveTurn) else None
    inner = getattr(getattr(proc, 'cli', None), 'proc', None) or proc
    if not isinstance(inner, HostedProc) or inner.load(): return
    folder = inner.folder
    while not inner.load():
        if inner.poll() is not None or time.monotonic() > inner.start_by: break
        time.sleep(0.01)
    if inner.load(): return
    # The CLI may have started: the runner ends it (SIGTERM), or its placeholder does once the runner is gone.
    if inner.runner is not None:
        try: inner.runner.send_signal(signal.SIGTERM); inner.runner.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            try: inner.runner.kill(); inner.runner.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired): pass
    else: bg_kill_runner(folder, inner.runner_pid, inner.started)
    acted = True if inner.adopting else not (folder / 'exit').exists() or bool(bg_info(folder))
    with app.store.lock:
        job = app.store.find('jobs', inner.job_id)
        if job is not None: job['mayHaveActed'] = acted  # not tried on another model unless it never started
        if not inner.adopting:
            if job is not None and (job.get('runner') or {}).get('dir') == folder.name: job.pop('runner', None)
            bg_remove(folder)
        app.store.save()
    inner.settled.set(); inner.fed.set()
    if turn is not None:  # a kept CLI that never came up is not used again
        turn.cli.end(turn)
        with app.__dict__.get('live_lock') or threading.Lock():
            if app.__dict__.get('lives', {}).get(turn.cli.key) is turn.cli: live_close(app, turn.cli)
    raise FileNotFoundError('無法接回背景中的回覆。' if inner.adopting else '無法啟動 CLI。')


def bg_starting(app, seconds=20):
    """Zook is closing, before bg_closing and outside the lock: a CLI whose runner has not reported it yet, or whose message is
    not written yet, is waited for, as the lock once made Zook wait, so its message has reached it before what goes on in the
    background is decided. From the snapshot on no CLI is started (no_starts, _run_attempt): bg_closing decides about the rest."""
    with app.store.lock: procs = list(app.processes.values()); app.no_starts = True  # every CLI started so far is listed (same lock)
    end = time.monotonic() + seconds; waited = False
    for proc in procs:
        inner = getattr(getattr(proc, 'cli', None), 'proc', None) or proc
        if not isinstance(inner, HostedProc): continue
        for event in (inner.settled, inner.fed):  # its runner has its settings and has reported, then its message is through
            if not event.is_set(): waited = True; event.wait(max(0, end - time.monotonic()))
    return waited


def bg_gate_sign(store, job, env, run, known):
    """Ties bg_gate's record to this very reply, its run and its Claude setup: one that names another reply's file does not fit."""
    return bg_secret(store, 'gate-record', json.dumps([job['id'], run, claude_gate_key(env)] + known), '')


def bg_gate(store, job, env, run, gate):
    """What is kept of a reply's mark (gate.py claude_gate_env, live.py live_gate) to find it again after a restart: its file's name, where
    this reply's lines start (None: not known) and whether no earlier reply of its CLI used a tool, signed (bg_gate_sign). Never the word itself."""
    if not gate or not gate[0]: return None
    known = [os.path.basename(gate[0]), gate[2], bool(gate[3].get('first', True)) if len(gate) > 3 else True]
    return known + [bg_gate_sign(store, job, env, run, known)]


def bg_gate_known(store, job, env):
    """bg_gate's record of a reply that is being taken up after a restart, or None. Not under the lock: Zook's key may have to be read first."""
    run = (job or {}).get('runner') or {}; known = run.get('gate') if (job or {}).get('reattach') else None
    ok = isinstance(known, list) and len(known) == 4 and re.fullmatch(r'[0-9a-f]{24}', str(known[0])) and (known[1] is None or type(known[1]) is int and known[1] >= 0)
    return known if ok and hmac.compare_digest(str(known[3]).encode(), bg_gate_sign(store, job, env, run.get('dir'), known[:3]).encode()) else None


def bg_note(store, job, proc, live, cost=0.0, gate=None, env=None):
    """Lock held. What a later Zook needs to take this reply up again. A kept CLI's output starts where this reply's does, and
    what it reports it has cost so far is counted for the replies before. added: messages added during earlier tries, which it was told at once."""
    if not isinstance(proc, HostedProc): job.pop('runner', None); job.pop('runnerSalt', None); return
    job['runner'] = dict(dir=proc.folder.name, salt=proc.salt, live=bool(live), offset=proc.size() if live else 0, cost=float(cost or 0), pid=proc.runner_pid, started=proc.started, gate=bg_gate(store, job, env, proc.folder.name, gate), added=len(job.get('addedText') or []))


def bg_remove(folder):
    """Only a run folder Zook made (its mark inside), never through a link."""
    folder = pathlib.Path(folder)
    if folder.is_symlink(): folder.unlink(); return
    if bg_ours(folder): shutil.rmtree(str(folder), ignore_errors=True)


def bg_ours(folder):
    """A real folder (not a link) of this user, with Zook's mark in it as a real file (not a link to one)."""
    try: here, mark = os.lstat(str(folder)), os.lstat(str(pathlib.Path(folder) / '.zook-run'))
    except OSError: return False
    return stat.S_ISDIR(here.st_mode) and stat.S_ISREG(mark.st_mode) and here.st_uid == mark.st_uid == os.getuid()


def bg_folder(store, job):
    name = str((job.get('runner') or {}).get('dir') or '')
    return store.dir / 'runs' / name if re.fullmatch(r'[A-Za-z0-9_-]{1,80}', name) else None


def bg_alive(store, job):
    """At start: whether this reply's runner is still there (or ended with its output kept), so the reply can be taken up."""
    folder = bg_folder(store, job); info = bg_info(folder) if folder else None; known = job.get('runner') or {}
    if not folder or not known.get('pid'): return False
    if info and info['runner'] != known['pid']: return False
    if info and (folder / 'exit').exists(): return True
    # Running, or still starting its CLI (no info yet). Unsure (ps could not say) counts too: taking it up proves who it is
    # (only that run's runner can answer its signed control requests), while starting it again could run the work twice.
    if runner_state(folder, known['pid'], known.get('started') or '') != 'no': return True
    return bool(bg_info(folder)) and (folder / 'exit').exists()  # it wrote how it ended and left just now


def bg_adopt(app, job):
    """Lock held. The CLI of a reply that is being taken up. One that ended meanwhile is only read. A running one is told where
    Zook is now, once it has proved it is that reply's runner (off to the side: the lock is held here). One whose runner is still
    starting its CLI is waited for after the lock is let go (bg_ready)."""
    store = app.store; folder = bg_folder(store, job); info = bg_info(folder) if folder else None; known = job['runner']
    job.pop('reattach', None)
    if not bg_alive(store, job): job['mayHaveActed'] = True; raise FileNotFoundError('無法接回背景中的回覆。')
    salt = str(known.get('salt') or '')
    proc = HostedProc(folder, info, bg_secret(store, 'control', folder.name, salt), None, int(known.get('offset') or 0), salt, known.get('started') or '', known['pid']); proc.live = bool(known.get('live'))
    proc.start_by, proc.job_id, proc.adopting = time.monotonic() + 10, job['id'], True  # one still starting its CLI: waited for in bg_ready
    if proc.poll() is None and app.workers.get(job['id']):
        attach = {'action': 'attach', 'url': 'http://127.0.0.1:%d/api/worker/%s' % (app.server_address[1], job['id']), 'pid': os.getpid()}  # no secret in it
        def tell():
            for _ in range(10):
                if proc.poll() is not None: return
                try: proc.control(attach); return
                except (OSError, ValueError, http.client.HTTPException): time.sleep(1)
            with store.lock: job['attachFailed'] = True  # its output is still read; its tool calls cannot reach this Zook
        threading.Thread(target=tell, daemon=True).start()
    job['adopted'] = True
    return proc


class AdoptedCli(LiveCli):
    """A kept CLI that was answering when Zook closed. It finishes this one reply and is not used again."""
    def __init__(self, proc, kind):
        self.key = self.mark = self.ident = self.token = None; self.kind = kind; self.home = ''
        self.session, self.job_id, self.turn, self.used, self.turns, self.spoiled = '', None, None, time.monotonic(), 0, '已接回'
        self.lock = threading.Lock(); self.err = bytearray(); self.cost = 0.0; self.reading = True
        self.writes = queue.Queue(); self.proc = proc

    def end(self, turn):
        super().end(turn); threading.Thread(target=self.close, daemon=True).start()


def bg_turn(proc, kind, feed, job, gate=None):
    """For a kept CLI that was taken up: its reply, read from where it started, ends with its answer (as a kept CLI's would).
    A message the user added during it is waited for as before Zook closed: its answer, and the tools used for it, are part of this reply.
    gate: this reply's mark (gate.py claude_gate_env); the calls to match with it are read again from the output."""
    if not isinstance(proc, HostedProc) or not proc.__dict__.get('live'): return None
    cli = AdoptedCli(proc, kind); cli.cost = float((job.get('runner') or {}).get('cost') or 0)
    known = job.get('runner') or {}
    if gate: gate = gate[:3] + ([dict(gate[3], calls={}, tools={}, first=gate[3].get('first') is True)] if kind == 'claude' else [])
    turn = LiveTurn(cli, MAX_CLI_OUTPUT, feed, gate=gate); turn.echoed = True  # its message was read before Zook closed
    if isinstance(known.get('added'), int): turn.pending = [INTERJECT_NOTE + text for text in (job.get('addedText') or [])[known['added']:]]
    else: turn.unsure = bool(job.get('added'))  # begun by an earlier version
    with cli.lock: cli.turn, cli.job_id = turn, 'adopted'
    cli.readers = [threading.Thread(target=target, daemon=True) for target in (cli._read_err, cli._read)]
    for thread in cli.readers + [threading.Thread(target=cli._write, daemon=True)]: thread.start()
    return turn


def bg_closing(app):
    """Lock held, Zook is closing. The replies that go on under their runner (their ids). An approval or a question waiting for
    one of them is let go unanswered: the runner asks again once Zook is back (bg_answer), so nothing is decided on the way out."""
    store = app.store
    if not bg_on(store):  # switched off: a reply not taken up yet is still taken up next time (its answer may be done), never started again
        pending = {j['id'] for j in store.data['jobs'] if j['status'] == 'running' and j.get('reattach') and j.get('runner')}
        app.detaching = pending; return pending
    spare = {j['id'] for j in store.data['jobs'] if j['status'] == 'running' and j.get('reattach') and j.get('runner') and bg_fits(j)}  # not taken up yet: still for next time
    for job_id, proc in list(app.processes.items()):
        job = store.find('jobs', job_id)
        hosted = getattr(getattr(proc, 'cli', None), 'proc', None) or proc
        if job and job['status'] == 'running' and job.get('runner') and isinstance(hosted, HostedProc) and bg_fits(job): spare.add(job_id)
    app.detaching = spare  # a card asked for from now on is let go at once (bg_hold)
    released = 0
    for job_id in spare:
        job = store.find('jobs', job_id); job['detachedAt'] = NOW()
        for item, events in [(a, app.approval_events) for a in job.get('approvals') or []] + [(q, app.__dict__.get('question_events', {})) for q in job.get('questions') or []]:
            if item.get('status') != 'pending' or item.get('kept'): continue
            item.update(status='expired', withdrawn=True, detached=True); event = events.get(item['id'])
            if event: event.set(); released += 1
    app.bg_released = released
    return spare


def bg_settle(app, spare):
    """Outside the lock: give the calls let go above a moment to tell their runner to ask again."""
    end = time.monotonic() + 3
    while app.__dict__.get('bg_answered', 0) < app.__dict__.get('bg_released', 0) and time.monotonic() < end: time.sleep(0.05)
    return spare


def bg_mark(item):
    """An approval or a question let go because Zook is closing: the tool call that waited for it is to be asked again."""
    if item.get('detached'): threading.current_thread().zook_retry = True


def bg_hold(app, job_id, item):
    """Lock held, as a card is put up. True when Zook is already closing for this reply: the card is let go at once."""
    if job_id not in app.__dict__.get('detaching', ()): return False
    item.update(status='expired', withdrawn=True, detached=True); bg_mark(item)
    app.bg_released = app.__dict__.get('bg_released', 0) + 1
    return True


def bg_await(event, seconds):
    """Wait for a card's answer: no longer than the CLI still waits for this call (its runner said how long, counted from when
    the call came), and not once the CLI has stopped waiting (its connection closed): the card then expires."""
    me = threading.current_thread().__dict__; end = time.monotonic() + seconds
    if me.get('zook_deadline'): end = min(end, me['zook_deadline'])
    conn = me.get('zook_conn')
    while True:
        left = end - time.monotonic()
        if left <= 0 or event.wait(min(1, left)): break
        if conn is not None and client_gone(conn): return True  # the CLI gave up: the card is withdrawn
    # Answered or out of time: the answer counts only while the CLI still waits for it.
    return bool(me.get('zook_deadline') and time.monotonic() >= me['zook_deadline']) or (conn is not None and client_gone(conn))


def client_gone(sock):
    try:
        readable = select.select([sock], [], [], 0)[0]
        return bool(readable) and not sock.recv(1, socket.MSG_PEEK)
    except (OSError, ValueError): return True


def bg_left(handler):
    """Read as each tool call comes: how long its CLI still waits for it (from its runner), and its connection."""
    try: left = int(handler.headers.get('X-Zook-Left') or 0)
    except ValueError: left = 0
    me = threading.current_thread(); me.zook_deadline = time.monotonic() + max(1, left) if left > 0 else None; me.zook_conn = handler.connection


def bg_answer(handler, result):
    """A tool call's answer to the CLI, or (let go while closing) 503 retry, which tells its runner to ask the next Zook. A runner
    is shown that the answer is this Zook's (X-Zook-Proof): another program on an old address cannot answer in its place."""
    status = 200
    if threading.current_thread().__dict__.pop('zook_retry', False):
        app = handler.server; app.bg_answered = app.__dict__.get('bg_answered', 0) + 1; status, result = 503, {'retry': True}
    raw = utf8(json.dumps(result, ensure_ascii=False)); nonce = handler.headers.get('X-Zook-Nonce') or ''
    token = threading.current_thread().__dict__.pop('zook_token', None)
    note_request(handler, status, result)
    handler.send_response(status); handler.send_header('Content-Type', 'application/json; charset=utf-8'); handler.send_header('Content-Length', str(len(raw))); handler.send_header('Cache-Control', 'no-store')
    if token and re.fullmatch(r'[0-9a-f]{32}', nonce): handler.send_header('X-Zook-Proof', bg_sign(token, 'answer', nonce, status, raw))
    handler.end_headers(); handler.wfile.write(raw)


def bg_reattach(app):
    """At start: take up each reply that went on while Zook was closed (Store marked them, bg_alive)."""
    store = app.store
    with store.lock:
        jobs = [j for j in store.data['jobs'] if j.get('reattach') and j['status'] == 'running']
        for job in [j for j in jobs if not (j.get('ran') or [''])[0]]:  # cannot tell which CLI: as if it had been cut off
            job.pop('reattach', None); jobs.remove(job)
            job.update(status='failed', error='服務重新啟動，工作已中斷。'); interrupted_at(job, store.stopped_at); store.finish_message(job, '', 'failed')
        if jobs: store.save()
    for job in jobs: app.start_job(job, '', job['ran'][0], job['ran'][1])
    return len(jobs)


def bg_sweep(app):
    """The folders of runs that are over and no longer needed (a kept CLI's while it is open, a running reply's, stay). Decided
    and removed under the store lock, which a new run's folder is made and recorded under."""
    store = app.store; base = store.dir / 'runs'; worker_sweep(app)
    try: here = os.lstat(str(base))
    except OSError: return 0
    if not stat.S_ISDIR(here.st_mode) or here.st_uid != os.getuid() or stat.S_IMODE(here.st_mode) != 0o700: return 0  # only Zook's own private folder
    guard = app.__dict__.get('live_lock') or threading.Lock(); gone = 0
    try: base_fd = os.open(str(base), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)  # this very folder, even if the name is replaced
    except OSError: return 0
    try:
        held = os.fstat(base_fd)
        if (held.st_dev, held.st_ino) != (here.st_dev, here.st_ino): return 0
        return _bg_sweep_in(app, store, base, base_fd, guard)
    finally: os.close(base_fd)


def _remove_at(dir_fd, name):
    """Remove name inside an open folder, never following a link."""
    st = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
    if not stat.S_ISDIR(st.st_mode): os.unlink(name, dir_fd=dir_fd); return
    fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
    try:
        for inner in os.listdir(fd): _remove_at(fd, inner)
    finally: os.close(fd)
    os.rmdir(name, dir_fd=dir_fd)


def _ours_at(dir_fd, name):
    """bg_ours, inside an open folder: a real folder of this user with Zook's mark as a real file, no link followed."""
    try:
        here = os.stat(name, dir_fd=dir_fd, follow_symlinks=False)
        if not stat.S_ISDIR(here.st_mode) or here.st_uid != os.getuid(): return False
        fd = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dir_fd)
        try: mark = os.stat('.zook-run', dir_fd=fd, follow_symlinks=False)
        finally: os.close(fd)
    except OSError: return False
    return stat.S_ISREG(mark.st_mode) and mark.st_uid == os.getuid()


def _bg_sweep_in(app, store, base, base_fd, guard):
    gone = 0
    with store.lock, guard:
        used = {(j.get('runner') or {}).get('dir') for j in store.data['jobs'] if j['status'] == 'running'} | {c.ident for c in (app.__dict__.get('lives') or {}).values()}
        for name in os.listdir(base_fd):
            if WORKER_KEY.fullmatch(name): worker_left(app, base_fd, name); continue  # workerfile.py
            if name in used or not re.fullmatch(r'(live-)?[0-9a-f]{24,32}', name) or not _ours_at(base_fd, name): continue
            folder = base / name; info = bg_info(folder)
            if info and not (folder / 'exit').exists() and (pid_alive(info['runner']) and str(folder) in (process_started(info['runner'])[1] or '')): continue  # still running
            if not info and time.time() - os.stat(name, dir_fd=base_fd, follow_symlinks=False).st_mtime < 60: continue  # still starting
            try: _remove_at(base_fd, name); gone += 1
            except OSError: pass
    return gone


def bg_busy(app):
    """Whether an update has to wait: a reply is running that would stop with Zook."""
    return any(j.get('status') == 'running' and not (bg_on(app.store) and j.get('runner') and bg_fits(j)) for j in app.store.data['jobs'])


def bg_stop(app, job):
    """A reply that was to be taken up but will not be (stopped, or it failed before its CLI was reached): its CLI is ended.
    False when it could not be told whether that worked (the runner may still be there)."""
    if not job.get('reattach'): return True
    store = app.store
    with store.lock:
        job.pop('reattach', None); folder = bg_folder(store, job); info = bg_info(folder) if folder else None; known = job.get('runner') or {}
    if folder and info and (folder / 'exit').exists(): return False  # it finished: its answer is on disk, to be read next time
    if not folder or not known.get('pid'): return True
    state = runner_state(folder, known['pid'], known.get('started') or '')
    if state != 'yes': return state == 'no' and not (bg_info(folder) and (folder / 'exit').exists())  # unsure: kept for next time
    if not info or info['runner'] != known['pid']: return bg_kill_runner(folder, known['pid'], known.get('started') or '')  # still starting: it never starts its CLI
    salt = str(known.get('salt') or '')
    return HostedProc(folder, info, bg_secret(store, 'control', folder.name, salt), None, 0, salt, known.get('started') or '').signal(signal.SIGTERM)


def bg_end(processes):
    """Zook is closing and these replies stop with it. A CLI under a runner is ended through its runner (never by its number);
    one Zook started itself, by its process group."""
    hosted = lambda p: isinstance(getattr(getattr(p, 'cli', None), 'proc', None) or p, HostedProc)
    for proc in processes:
        if hosted(proc): signal_group(proc, signal.SIGTERM); continue
        try: os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError: pass
    for proc in processes:
        try: proc.wait(timeout=2)
        except subprocess.TimeoutExpired: pass
        if hosted(proc): continue  # its runner ends what is left of the group
        try: os.killpg(proc.pid, signal.SIGKILL)  # the leader may exit before its descendants
        except ProcessLookupError: pass
