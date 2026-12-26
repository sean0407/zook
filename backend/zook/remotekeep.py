# Keeps the program that talks to the relay running while 遠端連線 is on. Loaded by backend/server.py into one shared namespace.
REMOTE_WAIT, REMOTE_WAIT_MAX = 15, 600  # seconds before it is started again: doubled each time it ends soon after a start


def remote_keep(app, now=None):
    """Looked at every schedule tick: a zook-remote that ended (a crash, or it could not reach Zook for a while) is started again.
    One that is still there when the wait is over worked, so the next one starts from the short wait."""
    now = time.monotonic() if now is None else now
    tried = app.__dict__.setdefault('remote_try', {})
    with app.store.lock:
        remote = app.store.data['settings'].get('remote') or {}
        want = remote.get('enabled') and remote.get('relayUrl') and not app.__dict__.get('closing')
        running = app.remote_proc is not None and app.remote_proc.poll() is None
    if not want: tried.clear(); return
    if now < tried.get('next', now): return
    if running: tried.clear(); return
    tried['times'] = tried.get('times', 0) + 1
    tried['next'] = now + min(REMOTE_WAIT_MAX, REMOTE_WAIT * 2 ** min(tried['times'], 10))
    app.sync_remote()
