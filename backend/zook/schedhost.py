# 排程主機 (#414b): with 多台 Mac 同步, one Mac is made the host in its own window (設定). Its file says so; no file can make
# another Mac the host, and the newest Mac to say it is the host is the one. The host's list of the Bots' timed schedules is the list:
# every other Mac shows it, and can pause, change, add or delete (newer wins, as for anything synced); only the host runs it. What a
# run leaves (since, the runs, 錯過) stays on the host. A host that is not heard from is shown 離線, and nothing takes over. Each time a
# Mac becomes the host starts a new round (epoch): what was shared in an earlier one never comes back from another Mac's old copy.
# Leaving (the host switched off, or a Mac stops syncing): the shared schedules stay with the host, which goes on running them with
# what it ran; the other Macs drop their copies. With no host, schedules stay on the Mac that made them. Loaded after sync.py.
HOST_SILENT = 900  # 離線 after 15 minutes without a new file
HOST_BEAT = 300    # the host writes its file at least this often, changed or not
HOST_SETTLE = 120  # just back (asleep, closed): the host reads the folder this long before running, while iCloud brings the new files
host_now = datetime.datetime.now  # tests set the clock here
HOST_FIELDS = ('botId', 'name', 'content', 'time', 'repeat', 'date', 'day', 'on', 'catchUp', 'quiet', 'done', 'createdAt', 'madeOn', 'editedAt')
HOST_STAMP = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{6})?\+00:00')


def host_of(store):
    state = store.data.get('sync') or {}
    return (state.get('host') or '') if state.get('folder') else ''


def host_shared(item): return bool(item.get('botId')) and not item.get('groupId') and (item.get('trigger') or 'time') == 'time'


def host_claim(value):
    """A time from a Mac's file (when it became the host, or the newest such time it knows of), always in one form, or ''."""
    if not isinstance(value, str) or not HOST_STAMP.fullmatch(value): return ''
    try: return datetime.datetime.fromisoformat(value).isoformat(timespec='microseconds')
    except ValueError: return ''


def host_switch(store, on):
    """Lock held. 這台當排程主機, switched in this Mac's window only. On: this Mac's list is the list, from now; nothing is made up."""
    state = sync_state(store)
    if on:
        if not state.get('folder'): raise ValueError('請先設定同步資料夾。')
        since, seen = host_claim(NOW()), state.get('hostSeen') or ''
        if since <= seen: since = (datetime.datetime.fromisoformat(seen) + datetime.timedelta(microseconds=1)).isoformat(timespec='microseconds')  # a clock behind
        state.update(hostSince=since, hostFrom=host_now().isoformat(), hostKept=[]); store._host_woke = host_now().timestamp()  # times from now; run once the old host heard
        for x in store.data['schedules']:
            if host_shared(x): x.setdefault('madeOn', state['deviceId']); x.pop('hosted', None)
    else: state.pop('hostSince', None)
    host_follow(store, state.get('others') or [])


def host_follow(store, devices):
    """Lock held. Who the host is, from what each Mac's own file says about that Mac (host) and the newest such time each one knows of
    (end). The newest wins, and only while nothing newer is known: an older host stops, and a host switched off is gone everywhere.
    A host whose file is missing just now (iCloud) stays the host, 離線, for a day. A time more than a day ahead is not taken."""
    state = sync_state(store); own, ahead = state['deviceId'], host_now().timestamp() + 86400
    fine = lambda t: bool(t) and datetime.datetime.fromisoformat(t).timestamp() < ahead
    devices = [d for d in devices if isinstance(d, dict) and d.get('id') != own]
    claims = [(host_claim(d.get('host')), d['id']) for d in devices if fine(host_claim(d.get('host')))]
    last, there = state.get('host') or '', {d['id'] for d in devices}
    if last and last != own and last not in there and state.get('hostEpoch') and host_fresh(state.get('hostAt'), 86400): claims.append((state['hostEpoch'], last))
    if state.get('hostSince'): claims.append((state['hostSince'], own))
    top = max([c for c, _ in claims] + [e for e in [host_claim(d.get('end')) for d in devices] + [state.get('hostSeen') or ''] if fine(e)] + [''])
    host = max((h for c, h in claims if c == top), default='') if top else ''
    if last == own and host != own:
        if host: backup_write(store, 'safety', store.data); host_mark(store)  # another Mac's list takes the place of this one: a copy first
        elif top == state.get('hostEpoch'): host_keep_all(store)  # switched off here: they stay here
        else: host_mark(store); host_drop(store)  # replaced while away, and that one has left too: they stay with it
    elif last and last != own and not host:  # the host is gone: its schedules stay with it, with what it kept or deleted
        was = next((d for d in devices if d['id'] == last), {}); host_drop(store, set(was.get('kept') or ()))
    if host != own: state.pop('hostSince', None)
    elif host_waiting(dict(state, others=devices)): state['hostFrom'] = max(state.get('hostFrom') or '', host_now().isoformat())  # it runs until it hears
    state.update(host=host, hostEpoch=top if host else '', hostSeen=top, hostAt=next((d.get('at') for d in devices if d['id'] == host), state.get('hostAt') if host == last else ''))


def host_fresh(at, within):
    """Whether a time another Mac's file gave is within that many seconds before now."""
    try: return 0 <= host_now().timestamp() - datetime.datetime.fromisoformat(at).timestamp() <= within
    except (TypeError, ValueError): return False


def host_mark(store):
    """Lock held. This Mac stops being the host: its list was the shared one, and is marked so (hosted), as on the others. Once another
    Mac is the host, that one's list is the list; only what is added here later is new to it."""
    state = sync_state(store)
    if state.get('host') == state['deviceId'] and state.get('hostEpoch'):
        for x in store.data['schedules']:
            if host_shared(x): x.setdefault('hosted', state['hostEpoch'])


def host_keep_all(store):
    """Lock held. The host leaves host mode: every shared schedule is its own now, and goes on from what it ran. Its file says which
    (hostKept), so a Mac that made one and had not heard yet that the host has it drops it too."""
    state = sync_state(store); own = state['deviceId']; kept = []
    for x in store.data['schedules']:
        if host_shared(x): x.pop('hosted', None); x['madeOn'] = own; kept.append(x['id'])
    state['hostKept'] = kept[:MAX_SCHEDULES * 4]


def host_drop(store, also=()):
    """Lock held. On a Mac that is not the host, leaving host mode: the copies of what the host runs go (it runs them). Returns how many."""
    own = sync_state(store)['deviceId']; gone = [x for x in store.data['schedules'] if host_shared(x) and (x.get('hosted') or x.get('madeOn', own) != own or x.get('id') in also)]
    store.data['schedules'][:] = [x for x in store.data['schedules'] if x not in gone]
    return len(gone)


def host_leave(store, also=(), marks=False):
    """Lock held. This Mac stops syncing (停止同步, a backup put back, or damaged data replaced by a copy). The host keeps its schedules
    and runs them; any other Mac drops its copies (also: ids the copy has without a mark; marks: what this Mac last synced, for damaged
    data). Returns how many."""
    state = sync_state(store); host = state.get('host') and state['host'] == state['deviceId']
    if marks:  # damaged data put back from a copy: whether this Mac is the host is what its file in the folder says now
        try:
            with open(os.path.join(state.get('folder') or '', 'zook-sync-%s.json' % state['deviceId']), encoding='utf-8') as f: now = json.load(f)
            host = isinstance(now, dict) and bool(host_claim(now.get('host')))
        except (OSError, ValueError, RecursionError, MemoryError): host = False
    if host: host_keep_all(store); count = 0
    else: count = host_drop(store, set(also) | ({k.split(':')[1] for k in sync_marks(store)['stamps'] if k.startswith('schedules:')} if marks else set()))
    for k in ('hostSince', 'host', 'hostEpoch', 'hostAt'): state.pop(k, None)
    return count


def host_bye(store, folder):
    """Lock held. This Mac stops syncing: its file goes. The host's stays, saying only that it has left and what it keeps, so the
    others drop their copies now rather than show it 離線 for a day."""
    state = sync_state(store); path = os.path.join(folder, 'zook-sync-%s.json' % state['deviceId'])
    try:
        if not (state.get('host') and state['host'] == state['deviceId']): os.unlink(path); return
        host_keep_all(store)
        with open(path + '.tmp', 'w', encoding='utf-8') as f: json.dump(dict(format=1, device=dict(id=state['deviceId'], name=state['deviceName']), at=NOW(), items={}, tombs={}, host='', hostEnd=state.get('hostSeen') or '', hostKept=state['hostKept']), f)
        os.replace(path + '.tmp', path)
    except OSError: pass


def host_items(store):
    """Lock held. With a host, the Bots' timed schedules as the form leaves them, marked with the round they belong to."""
    state = sync_state(store); items = {}
    if not host_of(store) or not state.get('hostEpoch'): return items
    for x in store.data['schedules']:
        if not host_shared(x): continue
        x.setdefault('madeOn', state['deviceId'])
        items['schedules:' + x['id']] = dict({k: x.get(k) for k in HOST_FIELDS}, on=x.get('on', True) is not False, catchUp=x.get('catchUp', True) is not False,
                                             quiet=x.get('quiet') is True, done=x.get('done') is True, name=x.get('name') or '', epoch=state['hostEpoch'])
    return items


def host_clean(key, value):
    """A schedule from another Mac's file, checked field by field as the form checks it, or None."""
    if not isinstance(value.get('botId'), str) or not SYNC_ID.fullmatch(value['botId']) or not _text(value.get('content'), 30000) or not value['content'].strip(): return None
    if not isinstance(value.get('time'), str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', value['time']) or not isinstance(value.get('repeat'), str) or value['repeat'] not in SCHEDULE_REPEATS: return None
    if any(not isinstance(value.get(k), bool) for k in ('on', 'catchUp', 'quiet', 'done')) or not _text(value.get('name'), SCHEDULE_NAME_MAX): return None
    if not all(_sync_encodes(value[k]) for k in ('name', 'content', 'botId')) or not _text(value.get('createdAt', ''), 40) or not _sync_encodes(value.get('createdAt') or ''): return None
    if not isinstance(value.get('madeOn'), str) or not re.fullmatch(r'[0-9a-f]{16}', value['madeOn']) or not host_claim(value.get('epoch')): return None
    out = {k: value[k] for k in ('botId', 'name', 'content', 'time', 'repeat', 'on', 'catchUp', 'quiet', 'done', 'madeOn', 'epoch')}
    out.update(createdAt=value['createdAt'] if _text(value.get('createdAt'), 40) else '', date=None, day=None, editedAt='')
    try:
        if value.get('editedAt'): out['editedAt'] = datetime.datetime.strptime(value['editedAt'][:19], '%Y-%m-%dT%H:%M:%S').isoformat()
        if out['repeat'] == 'once': out['date'] = datetime.datetime.strptime(value.get('date'), '%Y-%m-%d').strftime('%Y-%m-%d')
    except (TypeError, ValueError): return None
    if out['repeat'] == 'monthly':
        if type(value.get('day')) is not int or not 1 <= value['day'] <= 31: return None
        out['day'] = value['day']
    return out


def host_from(store, device, key):
    """Lock held. Whether a schedule (or its deletion) is taken from this Mac's file: the host takes them from every Mac, the others
    only from the host."""
    if not key.startswith('schedules:'): return True
    host = host_of(store)
    return bool(host) and (host == sync_state(store)['deviceId'] or isinstance(device, dict) and device.get('id') == host)


def host_mirror(store, others, stamps, tombs):
    """Lock held, on a Mac that is not the host, with the host's file read. The host's list is the list: what it no longer has goes, and
    a copy left from an earlier round makes way for the host's (taken in this same round). Only what this Mac added and the host has not
    seen yet stays."""
    state = sync_state(store); host, epoch, own = host_of(store), state.get('hostEpoch'), state['deviceId']
    found = next((items for d, items, _ in others if isinstance(d, dict) and d.get('id') == host), None) if host and host != own else None
    if found is None: return
    theirs = {k for k, e in found.items() if isinstance(k, str) and k.startswith('schedules:') and isinstance(e, dict) and isinstance(e.get('v'), dict) and e['v'].get('epoch') == epoch}
    for x in list(store.data['schedules']):
        if not host_shared(x): continue
        key, mine = 'schedules:' + x['id'], x.get('hosted') == epoch or not x.get('hosted') and x.get('madeOn', own) == own
        if key in theirs and mine: x['hosted'] = epoch
        elif key not in theirs and not x.get('hosted') and x.get('madeOn', own) == own: pass  # added here, not on the host yet
        else: store.data['schedules'].remove(x); stamps.pop(key, None); tombs.pop(key, None)


def host_put(store, key, value, gone):
    """Lock held. A schedule as another Mac saved it, in this round. Returns False when it cannot be applied (yet)."""
    state = sync_state(store)
    if not host_of(store) or value['epoch'] != state.get('hostEpoch'): return False  # no host here, or an old round
    if not store.find('bots', value['botId']): return 'bots:' + value['botId'] in gone  # its Bot is not here yet, or was deleted
    sid = key.split(':')[1]; item = store.find('schedules', sid)
    if item and not host_shared(item): return True  # a group or trigger schedule here with the same id: this Mac's own
    now = host_now().isoformat()
    if not item: item = dict(id=sid); store.data['schedules'].append(item)  # no cap here: what the others show, the host runs
    item.update({k: v for k, v in value.items() if k != 'epoch'})
    item['since'] = max(item.get('since') or '', min(value['editedAt'] or now, now))  # as the form leaves it: only times after it was saved
    item.pop('held', None)  # as a change in the form: a run waiting for a busy Bot is for the old version
    if host_of(store) != state['deviceId']: item['hosted'] = value['epoch']
    return True


def host_remove(store, key):
    """Lock held. A schedule deleted on another Mac."""
    if host_of(store): store.data['schedules'][:] = [x for x in store.data['schedules'] if not (x.get('id') == key.split(':')[1] and host_shared(x))]
    return True


def host_runs(store, item, due):
    """Lock held. Whether this Mac runs this schedule at this time."""
    if not host_shared(item): return True  # a group or trigger schedule: always this Mac's own
    state = store.data.get('sync') or {}; own, host = state.get('deviceId'), host_of(store)
    if not host: return item.get('madeOn', own) == own
    return host == own and due.isoformat() > (state.get('hostFrom') or '') and host_heard(store) == ''


def host_read(store, ok):
    """After a round read the folder (ok) or could not. Back after more than two minutes away, the host waits HOST_SETTLE first."""
    now = host_now().timestamp()
    if ok and not 0 <= now - store.__dict__.get('_host_read', -1e18) <= 120: store._host_woke = now
    store._host_read = now if ok else -1e18


def host_heard(store):
    """'' when the host may run now, else why not: its word that it is the host not yet in its own file, just back (asleep, closed,
    just made the host), or the folder gone or not read. The host then runs nothing, as the other Macs may still see another one."""
    now, state = host_now().timestamp(), store.data.get('sync') or {}
    if not state.get('folder') or not 0 <= now - store.__dict__.get('_host_read', -1e18) <= 120: return '這台讀不到同步資料夾，排程不會執行'
    if (store.__dict__.get('_host_wrote') or ('',))[0] != (state.get('hostSince') or ''): return '還沒寫進同步資料夾，排程先不執行'
    if host_waiting(state): return '等前一台排程主機停下，排程先不執行'
    return '' if now - store.__dict__.get('_host_woke', now) >= HOST_SETTLE else '正在讀取同步資料夾，稍後執行'


def host_waiting(state):
    """Whether another Mac, heard from lately, still says it is the host, not having read yet that this one is: it may still run."""
    return any(isinstance(o, dict) and o.get('host') and (o.get('end') or '') < (state.get('hostSince') or '') and host_fresh(o.get('at'), HOST_SILENT) for o in state.get('others') or [])


def host_written(store, target, payload):
    """After this Mac's file was written: what it says about the host counts once it is read back from the folder."""
    mark = (payload['host'], payload['hostEnd'])
    if mark == store.__dict__.get('_host_wrote'): return
    try:
        with open(target, encoding='utf-8') as f: back = json.load(f)
        ok = not mark[0] or isinstance(back, dict) and back.get('host') == mark[0]
    except (OSError, ValueError, RecursionError, MemoryError): ok = False
    if ok: store._host_wrote = mark


def host_beat(store, target):
    """Whether this Mac should write its file now even with nothing changed: what it says about the host changed, or it is the host and
    the others should hear from it."""
    state = sync_state(store)
    if (state.get('hostSince') or '', state.get('hostSeen') or '') != store.__dict__.get('_host_wrote'): return True
    try: return host_of(store) == state['deviceId'] and host_now().timestamp() - os.path.getmtime(target) > HOST_BEAT
    except OSError: return True


def host_keep(store, before, after):
    """Lock held. A schedule the 排程主機 runs stays a Bot's timed one: made into a group or trigger one here, it would be deleted there."""
    if host_of(store) and host_shared(before) and not host_shared(after): raise ValueError('這個排程由排程主機執行，不能改成群組或其他觸發方式；請另建一個。')


def host_view(store):
    """Lock held. For 設定, the schedule page and the phone: the host, and the line shown under each schedule run elsewhere."""
    state = sync_state(store); own, host = state['deviceId'], host_of(store)
    other = next((o for o in state.get('others') or [] if isinstance(o, dict) and o.get('id') == host), {}) if host != own else {}
    away = bool(host) and host != own and not host_fresh(state.get('hostAt'), HOST_SILENT)
    note = host_heard(store) if host == own else '' if not host else '排程主機離線' if away else '由「%s」執行' % (other.get('name') or 'Mac')
    lines = {x['id']: note if host else '在建立它的 Mac 執行；這裡的修改不會同步' for x in store.data['schedules'] if host_shared(x) and (host or x.get('madeOn', own) != own)}
    return dict(host=host, hostOn=bool(host) and host == own, hostName=other.get('name') or '', hostAway=away, scheduleLines={k: v for k, v in lines.items() if v})
