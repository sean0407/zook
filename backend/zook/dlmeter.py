# How far an install or update has come: what its programs have received so far and how long it has run. The CLIs print nothing while
# they download, so a slow line looks like a hang. Only counted, never touched. Loaded by backend/server.py into one shared namespace.
DL_EVERY = 1  # seconds between two looks


def dl_tree(listing, known):
    """The pids in `known` that still run, and everything they started (ps -axo pid=,ppid=). A program whose starter ended is kept once it was seen."""
    rows = [tuple(map(int, line.split())) for line in listing.splitlines() if re.fullmatch(r'\s*\d+\s+\d+\s*', line)]
    found = {pid for pid, _ in rows} & set(known)
    while True:
        more = {pid for pid, parent in rows if parent in found} - found
        if not more: return found
        found |= more


def dl_received(listing):
    """{connection: bytes received} from nettop's `tcp4 here<->there,bytes,` lines. The line of the program itself is only the sum of what is open now."""
    return {m.group(1): int(m.group(2)) for m in re.finditer(r'^(\S+ \S+<->\S+?),(\d+),?[ \t]*$', listing, re.M)}


class DownloadMeter:
    def __init__(self, pid):
        self.known, self.most, self.shown, self.started = {pid}, {}, dict(received=0, elapsed=0), time.time()

    def look(self):
        def out(*args): return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout.decode('utf-8', 'replace')
        try:
            self.known = dl_tree(out('/bin/ps', '-axo', 'pid=,ppid='), self.known)
            if self.known:
                got = dl_received(out('/usr/bin/nettop', '-x', '-n', '-L', '1', '-J', 'bytes_in', *[x for pid in sorted(self.known) for x in ('-p', str(pid))]))
                for link, size in got.items(): self.most[link] = max(self.most.get(link, 0), size)  # a closed connection is no longer listed: keep what it had
        except (OSError, ValueError, subprocess.SubprocessError): pass  # the time is still right
        self.shown = dict(received=sum(self.most.values()), elapsed=int(time.time() - self.started))


def dl_watch(flow):
    """Follow an install until it ends; its view then says `progress`."""
    flow.meter = meter = DownloadMeter(flow.proc.pid)
    def follow():
        while flow.state == 'running': meter.look(); time.sleep(DL_EVERY)
    threading.Thread(target=follow, daemon=True).start()


def dl_wait(flow, quiet):
    """Wait for an install to end and give its exit code. TimeoutExpired once nothing was received or printed for `quiet` seconds, however long it has run."""
    seen, since = None, time.monotonic()
    while True:
        try: return flow.proc.wait(timeout=min(DL_EVERY, quiet))
        except subprocess.TimeoutExpired:
            meter = getattr(flow, 'meter', None); now = (meter.shown['received'] if meter else 0, tuple(flow.lines))
            if now != seen: seen, since = now, time.monotonic()
            elif time.monotonic() - since >= quiet: raise
