# Bot schedules on several Macs (#414). With 多台 Mac 同步 on, each Bot schedule at a time travels like a Bot does, and one Mac is
# responsible for it (the one that made it, or the one chosen in its form). When that Mac has been silent too long, the next Mac that
# is here runs it, and the first Mac, once back, never runs that same time again. Loaded by backend/server.py after sync.py.
#
# Besides its big file, each Mac writes a small one every round, zook-alive-<id>.json: when it wrote it (by its own clock), the
# latest such time it has read from each other Mac, the time of each schedule it has taken (written before it runs it), and the
# schedules it could run. What one file says arrives all at once, so a Mac that has seen another Mac back has also shown every time it took.
#
# Safety:
# - A schedule that comes from another Mac starts 關閉 here, as an imported one does (gate.py): only the user in this Mac's window turns
#   it on. A pause travels to every Mac; turning on never travels. Whether anything runs is never decided by a file.
# - Only a Bot's schedules at a time. Folder and mail triggers and group schedules stay on their own Mac.
# - The Mac that runs it uses its own Bot settings, access, connectors and CLI sign-in: none of those are in the files.
HANDOVER_AFTER = 600  # 20 rounds of 30 s: iCloud Drive usually brings a file within a minute but can lag a few; a run handed over is late by about this much
HANDOVER_GAP = 120    # a Mac that has not read and written the folder for this long has been away (asleep, closed, folder missing)
ALIVE_FILE = re.compile(r'zook-alive-([0-9a-f]{16})\.json')
DEVICE_ID = re.compile(r'[0-9a-f]{16}')
DUE_TEXT = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d')
_alive = {}


def handover_clock(): return time.time()


def handover_synced(item):
    return bool(item.get('botId')) and not item.get('groupId') and (item.get('trigger') or 'time') == 'time'


def handover_known(state):
    """The other Macs whose own sync file was in the folder on the last round."""
    return {o.get('id') for o in state.get('others') or [] if isinstance(o, dict)}


def handover_memory(store, reset=False):
    if reset: _alive.pop(str(store.dir), None)
    return _alive.setdefault(str(store.dir), dict(others={}, last=0, streak=0, sent=0))


def handover_items(store):
    """Lock held. This Mac's Bot schedules as sync items. A schedule turned off here is marked, so that every Mac turns it off."""
    own, items, marked = sync_state(store)['deviceId'], {}, False
    for item in store.data['schedules']:
        if not handover_synced(item): continue
        if not item.get('owner'): item['owner'] = own; marked = True  # made here
        if item.get('on', True): item.pop('pauseSeen', None)
        elif not item.get('pauseSeen'): item.update(pausedAt=NOW(), pauseSeen=True); marked = True
        items['schedules:' + item['id']] = dict({k: item.get(k) for k in ('botId', 'name', 'content', 'time', 'repeat', 'date', 'day', 'owner', 'pausedAt', 'createdAt')},
                                                catchUp=item.get('catchUp', True) is not False, quiet=item.get('quiet') is True)
    if marked: store.save()
    return items


def handover_clean(value):
    """A schedule from another Mac's file, reduced to what a schedule form could have saved, or None. Never its 啟用."""
    try: return _handover_clean(value)
    except (TypeError, ValueError, AttributeError, KeyError): return None  # a broken item is skipped, never the whole round


def _handover_clean(value):
    if not isinstance(value.get('botId'), str) or not SYNC_ID.fullmatch(value['botId']) or not isinstance(value.get('owner'), str) or not DEVICE_ID.fullmatch(value['owner']): return None
    if any(not isinstance(value.get(k), bool) for k in ('catchUp', 'quiet')): return None
    if any(isinstance(v, str) and not _sync_encodes(v) for v in value.values()): return None  # text that cannot be written back out
    paused = value.get('pausedAt') or ''
    if paused and not (_text(paused, 40) and paused.endswith('+00:00') and datetime.datetime.fromisoformat(paused) and paused <= (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=1)).isoformat()): return None  # never far ahead: it would hide later pauses
    content, at = value.get('content'), value.get('time')
    if not isinstance(content, str) or not content.strip() or len(content) > 30000 or not _text(value.get('name') or '', SCHEDULE_NAME_MAX): return None
    if not isinstance(at, str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', at) or not isinstance(value.get('repeat'), str) or value['repeat'] not in SCHEDULE_REPEATS: return None
    out = dict(botId=value['botId'], name=value.get('name') or '', content=content, time=at, repeat=value['repeat'], catchUp=value['catchUp'],
               quiet=value['quiet'], owner=value['owner'], pausedAt=paused,
               createdAt=value['createdAt'] if _text(value.get('createdAt'), 40) else '')
    if out['repeat'] == 'once':
        out['date'] = datetime.datetime.strptime(value['date'], '%Y-%m-%d').strftime('%Y-%m-%d')  # a date that does not exist raises: None
    if out['repeat'] == 'monthly':
        if type(value.get('day')) is not int or not 1 <= value['day'] <= 31: return None
        out['day'] = value['day']
    return out


def handover_put(store, sid, value, gone):
    """Lock held. Apply a schedule from another Mac. False while its Bot has not arrived yet."""
    if not store.find('bots', value['botId']): return 'bots:' + value['botId'] in gone  # its Bot was deleted: nothing to add
    item = store.find('schedules', sid)
    if item and not handover_synced(item): return True  # a trigger or group schedule here: this Mac's own
    if not item:
        if len(store.data['schedules']) >= MAX_SCHEDULES: return False
        item = dict(id=sid, on=False, pauseSeen=True, since=datetime.datetime.now().isoformat())  # off until the user turns it on in this window
        store.data['schedules'].append(item)
    when = lambda x: (x.get('time'), x.get('repeat'), x.get('date') if x.get('repeat') == 'once' else '', x.get('day') if x.get('repeat') == 'monthly' else '')
    moved, paused = when(item) != when(value), value['pausedAt'] > (item.get('pausedAt') or '')
    other = bool(item.get('botId')) and item['botId'] != value['botId']  # another Bot, with what that Bot may do here: on again only from this window
    item.update({k: v for k, v in value.items() if k != 'pausedAt'})
    if other and not paused: item.update(on=False, pauseSeen=True); item.pop('held', None)
    if paused: item.update(on=False, pausedAt=value['pausedAt'], pauseSeen=True); item.pop('held', None)
    if moved: item['since'] = max(item.get('since') or '', datetime.datetime.now().isoformat())  # as the form does: only times from now on
    return True


def handover_remove(store, sid):
    store.data['schedules'][:] = [x for x in store.data['schedules'] if not (x.get('id') == sid and handover_synced(x))]


def handover_read(folder, own):
    """The other Macs' small files, {id: dict(at, seen, ran, ready)}. A file that is too big or malformed is left out."""
    out, number = {}, lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1e11
    soon = datetime.datetime.fromtimestamp(handover_clock() + 86400).isoformat()  # a time taken far ahead (a wrong clock) never makes this Mac skip
    try: names = sorted(os.listdir(folder))
    except OSError: return None
    for name in names:
        match = ALIVE_FILE.fullmatch(name)
        if not match or match.group(1) == own: continue
        path = os.path.join(folder, name)
        try:
            if os.path.islink(path) or os.path.getsize(path) > 1024 * 1024: continue
            with open(path, encoding='utf-8') as f: data = json.load(f)
        except (OSError, ValueError, RecursionError): continue
        if not isinstance(data, dict) or data.get('format') != 1 or not number(data.get('at')): continue
        seen, ran, ready = data.get('seen'), data.get('ran'), data.get('ready')
        if not isinstance(seen, dict) or not isinstance(ran, dict) or not isinstance(ready, list): continue
        out[match.group(1)] = dict(at=data['at'], seen={k: v for k, v in seen.items() if DEVICE_ID.fullmatch(k) and number(v)},
                                   ran={k: v for k, v in ran.items() if SYNC_ID.fullmatch(k) and isinstance(v, str) and DUE_TEXT.fullmatch(v) and _due_ok(v) and v <= soon},
                                   ready={x for x in ready if isinstance(x, str) and SYNC_ID.fullmatch(x)})
    return out


def _due_ok(text):
    try: return bool(datetime.datetime.strptime(text, '%Y-%m-%dT%H:%M:%S'))
    except ValueError: return False


def handover_publish(store, others=None, started=None):
    """Lock held. Note what the other Macs' small files say (after a round that began at started has read them), then write this Mac's.
    False when it cannot."""
    state = sync_state(store); folder, own = state.get('folder'), state['deviceId']
    if not folder: return False
    mem, now = handover_memory(store), handover_clock()
    # From the end of the last round to the start of this one: a long round is not an absence, but a sleep in the middle of one is
    # (the Mac's monotonic clock stops while it sleeps).
    back = (started[0] if started else now) - mem['last'] > HANDOVER_GAP or bool(started and (now - started[0]) - (time.monotonic() - started[1]) > 60)
    if others is not None:
        known = handover_known(state)
        others = {dev: info for dev, info in others.items() if dev in known}  # only Macs whose own sync file is there
        for dev, info in others.items():  # when this Mac last saw each one change, by this Mac's clock: never another Mac's clock
            was = mem['others'].get(dev)
            info['changed'] = now if back or not was or was['at'] != info['at'] else was['changed']  # away meanwhile: what was seen before says nothing
        mem['others'] = others
    mine = [x for x in store.data['schedules'] if handover_synced(x)]
    payload = dict(format=1, at=now, seen={dev: info['at'] for dev, info in mem['others'].items()}, ran={x['id']: x['claimed'] for x in mine if x.get('claimed')},
                   ready=[x['id'] for x in mine if x.get('on', True) and store.find('bots', x['botId'])])
    try:
        fd, temp = tempfile.mkstemp(prefix='.zook-alive-', dir=folder)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(payload, f)
            os.replace(temp, os.path.join(folder, 'zook-alive-%s.json' % own))
        finally:
            if os.path.exists(temp): os.unlink(temp)
    except OSError: return False
    mem['sent'] = now  # the newest time this Mac has written: another file can echo no later one
    if others is not None:
        if back: mem['streak'] = now  # here again from now on
        mem['last'] = now
    return True


def handover_turn(store, item, due):
    """Lock held. Whose this time of a schedule is: 'run' (this Mac's), 'take' (for a Mac that is away), 'wait', or 'skip' (another Mac took it)."""
    state = store.data.get('sync') or {}
    if not state.get('folder') or not handover_synced(item): return 'run'
    mem, now, own, sid, at = handover_memory(store), handover_clock(), state.get('deviceId'), item['id'], due.isoformat()
    if item.get('claimed') == at: return 'run' if (item.get('owner') or own) == own else 'take'  # taken already (then busy): still this Mac's
    if now - mem['last'] > HANDOVER_GAP: return 'run' if state.get('lastError') and not state.get('others') else 'wait'  # look at the folder first; alone with it out of reach, as before
    others = mem['others']
    if any(info['ran'].get(sid, '') >= at for info in others.values()): return 'skip'
    owner = item.get('owner') or own
    quiet = lambda dev: now - (others[dev]['changed'] if dev in others else mem['streak']) > HANDOVER_AFTER
    if owner == own:
        if mem['streak'] <= due.timestamp(): return 'run'  # here when it came due
        # Back after it came due: once every Mac that might have taken it has seen this Mac back (its file then shows what it took), or has gone quiet.
        return 'run' if all(mem['streak'] <= info['seen'].get(own, 0) <= mem['sent'] or quiet(dev) for dev, info in others.items()) else 'wait'
    if owner not in handover_known(state): return 'wait'  # that Mac stopped syncing and runs it by itself
    if not quiet(owner): return 'wait'  # here, even with it off there: its pause may still be on its way
    here = [dev for dev, info in others.items() if dev != owner and not quiet(dev) and sid in info['ready']]
    return 'take' if all(own < dev for dev in here) else 'wait'  # the first of the Macs that are here and have it on


def handover_claim(store, item, due):
    """Lock held. Note that this Mac takes this time, and tell the others before it runs."""
    if not (store.data.get('sync') or {}).get('folder') or not handover_synced(item): return True
    was = item.get('claimed'); item['claimed'] = due.isoformat()
    if handover_publish(store): return True
    item['claimed'] = was; return False  # the others could not be told: not run now
