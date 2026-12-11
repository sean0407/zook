# 排程跨 Mac (#414b): with 多台 Mac 同步, each Mac's file also carries a list of its own schedules, only for the other Macs to show
# (「由〇〇執行」, or 〇〇離線). A schedule runs only on the Mac that made it: what comes from another Mac's file is kept in memory, never
# among this Mac's schedules, so it is never run, changed or deleted here, and a restore, 停止同步 or joining again touches only this
# Mac's own. A file from anywhere can change only what is shown. Loaded after sync.py.
SEEN_SILENT = 900  # 離線 after 15 minutes without a new file
SEEN_BEAT = 300    # a Mac with schedules writes its file at least this often, so the others can tell it is there
SEEN_MAX = 200    # from one Mac
SEEN_MACS = 10    # Macs shown
seen_now = time.time  # tests set the clock here
SEEN_TEXT = dict(id=40, name=80, content=300, when=120, target=80)


def seen_mine(store):
    """Lock held. This Mac's schedules, as the text the others show."""
    return [dict(id=x['id'], name=schedule_title(x)[:80], content=(x.get('content') or '')[:300], when=schedule_when(x)[:120],
                 target=schedule_target_name(store, x)[:80], on=x.get('on', True) is not False) for x in store.data['schedules']][:SEEN_MAX]


def seen_clean(value):
    """The list in another Mac's file, checked field by field; what does not fit is left out."""
    return [dict({k: x[k] for k in SEEN_TEXT}, on=x['on']) for x in (value if isinstance(value, list) else [])[:SEEN_MAX]
            if isinstance(x, dict) and isinstance(x.get('on'), bool) and all(isinstance(x.get(k), str) and len(x[k]) <= n and _sync_encodes(x[k]) for k, n in SEEN_TEXT.items())]


def seen_take(store, others):
    """After a round read the folder: the other Macs' lists, kept in memory only."""
    store._seen = {d.get('id'): d.pop('schedules', []) for d, _, _ in others if isinstance(d, dict)}


def seen_beat(store, target, mine):
    """Whether this Mac should write its file now: its list changed, or it has schedules and has not written for a while."""
    if _digest(mine) != store.__dict__.get('_seen_wrote'): return True
    try: return bool(mine) and seen_now() - os.path.getmtime(target) > SEEN_BEAT
    except OSError: return True


def seen_view(store):
    """Lock held. The other Macs' schedules, read only, each Mac with whether it is 離線."""
    out, now = [], seen_now()
    for o in (sync_state(store).get('others') or []) if sync_state(store).get('folder') else []:
        items = store.__dict__.get('_seen', {}).get(o.get('id')) if isinstance(o, dict) else None
        if not items: continue
        try: away = not -300 <= now - datetime.datetime.fromisoformat(o.get('at')).timestamp() <= SEEN_SILENT  # far ahead says nothing
        except (TypeError, ValueError): away = True
        out.append(dict(mac=o.get('name') or 'Mac', away=away, items=items))
    return out[:SEEN_MACS]
