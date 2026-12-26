# How a reply's tool token reaches its CLI: in a file only this user can read. The CLI's environment holds just where the file is
# (ZOOK_WORKER_FILE), so the token is not handed on to every program the CLI starts, nor shown with the process. tool_server.py and
# zook_gate.py read it. Inside Zook the environment still carries ZOOK_WORKER_TOKEN up to here, where every CLI is started
# (bg_popen). Loaded by backend/server.py into one shared namespace.
WORKER_KEY = re.compile(r'\.zook-worker-[0-9a-f]{32}\.key')


def worker_handed(store, env, args, cwd, kind, folder=None):
    """(the CLI's environment, the file made for it or None). folder: the reply's run folder, which goes with the reply. The names
    end in .key, so the safety check and Zook's own file tools ask before one is read. Grok in its strict sandbox reads only its
    own folder: there the file is in the .grok Zook made, next to its copy of tool_server.py."""
    env = dict(env); token = env.pop('ZOOK_WORKER_TOKEN', None)
    if not token: return env, None
    name = '.zook-worker-%s.key' % secrets.token_hex(16)
    if kind == 'grok' and 'strict' in args: base = pathlib.Path(cwd) / '.grok'
    elif folder: base, name = pathlib.Path(folder), 'worker.key'
    else: base = store.dir / 'runs'
    try:
        base.mkdir(mode=0o700, exist_ok=True)
        at = os.open(str(base), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)  # a real folder, not a link to one
        try:
            os.fchmod(at, 0o700)  # and this user's own
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=at)
        finally: os.close(at)
    except OSError: raise RuntimeError('Zook 放工具權杖的資料夾（%s）不能用，或被換成了連結，為了安全，這次不執行。' % base)
    with os.fdopen(fd, 'w') as f: f.write(token)
    env['ZOOK_WORKER_FILE'] = str(base / name)
    return env, base / name


def worker_popen(app, args, cwd, env, use_stdin, kind):
    """Store lock held. A CLI started by Zook itself, not under a runner."""
    env, path = worker_handed(app.store, env, args, cwd, kind)
    try: proc = subprocess.Popen(args, stdin=subprocess.PIPE if use_stdin else subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, cwd=str(cwd), env=dict(env, PWD=str(cwd)))
    except BaseException:
        if path: path.unlink()
        raise
    worker_keep(app, path, proc)
    return proc


def worker_keep(app, path, proc):
    """Store lock held. The file is taken away once this CLI has ended (worker_sweep). One in a run's own folder needs no list: its
    runner takes it away (runner.py), or it goes with the folder (bg_sweep)."""
    if path and WORKER_KEY.fullmatch(path.name): app.__dict__.setdefault('worker_files', {})[path] = proc


def worker_sweep(app):
    """The files of CLIs that have ended."""
    with app.store.lock:
        kept = app.__dict__.setdefault('worker_files', {})
        for path in [p for p, proc in kept.items() if proc.poll() is not None]:
            del kept[path]
            try: path.unlink()
            except OSError: pass


def worker_left(app, base_fd, name):
    """Store lock held, inside the checked runs folder (_bg_sweep_in): a file left by a Zook that is gone (its CLIs cannot reach
    this one) is removed. Only a real file of this user, never one of a CLI that still runs."""
    if name in {p.name for p in app.__dict__.get('worker_files', {})}: return
    try:
        st = os.stat(name, dir_fd=base_fd, follow_symlinks=False)
        if stat.S_ISREG(st.st_mode) and st.st_uid == os.getuid(): os.unlink(name, dir_fd=base_fd)
    except OSError: pass
