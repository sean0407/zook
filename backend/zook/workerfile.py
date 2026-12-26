# How a reply's tool token reaches its CLI: in a file only this user can read. The CLI's environment holds just where the file is
# (ZOOK_WORKER_FILE), so the token is not handed on to every program the CLI starts, nor shown with the process. tool_server.py and
# zook_gate.py read it. Inside Zook the environment still carries ZOOK_WORKER_TOKEN up to here, where every CLI is started
# (bg_popen). Loaded by backend/server.py into one shared namespace.
WORKER_KEY = re.compile(r'[0-9a-f]{32}\.key')


def worker_handed(store, env, args, cwd, kind, folder=None):
    """(the CLI's environment, the file made for it or None). folder: the reply's run folder, which goes with the reply. The names
    end in .key, so the safety check asks before a command reads one. Grok in its strict sandbox reads only its own folder: there
    the file is in the .grok Zook made, next to its copy of tool_server.py."""
    env = dict(env); token = env.pop('ZOOK_WORKER_TOKEN', None)
    if not token: return env, None
    if kind == 'grok' and 'strict' in args: path = pathlib.Path(cwd) / '.grok' / ('.zook-worker-%s.txt' % secrets.token_hex(16))
    elif folder: path = pathlib.Path(folder) / 'worker.key'
    else:
        base = store.dir / 'runs'; base.mkdir(mode=0o700, exist_ok=True)
        path = base / (secrets.token_hex(16) + '.key')
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as f: f.write(token)
    env['ZOOK_WORKER_FILE'] = str(path)
    return env, path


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
    """Store lock held. The file is taken away once this CLI has ended (worker_sweep)."""
    if path: app.__dict__.setdefault('worker_files', {})[path] = proc


def worker_sweep(app):
    """The files of CLIs that have ended, and any left in runs/ by a Zook that is gone (its CLIs cannot reach this one)."""
    with app.store.lock:
        kept = app.__dict__.setdefault('worker_files', {})
        over = [path for path, proc in kept.items() if proc.poll() is not None]
        for path in over: del kept[path]
        try: over += [p for p in (app.store.dir / 'runs').iterdir() if WORKER_KEY.fullmatch(p.name) and p not in kept]
        except OSError: pass
        for path in over:
            try: path.unlink()
            except OSError: pass
