# Bot schedules on several Macs (#414, 2026-12-10: 改手動接手). With 多台 Mac 同步 on, each Bot schedule at a time travels like a Bot
# does, but it runs only on the Mac responsible for it (the one that made it, or the one chosen in its form or on the phone). When that
# Mac has not been heard from for 15 minutes, the schedule page and the phone say so, and the user picks another Mac. Nothing is ever
# taken over by itself: a Mac that cannot be heard from may still be running, and only the user knows. Loaded after sync.py.
#
# Which Mac is responsible, and 啟用, never depend on a clock:
# - owner travels with a number that grows by one with each choice; the higher number wins, and the same number goes to the smaller id.
# - 啟用 is 「暫停優先」: every Mac counts its own pauses; turning on (only in a Mac's window, handler.py) notes the pauses it has seen.
#   It is on everywhere only while no pause is newer than the last turning on, so a pause made at the same time as a turning on wins.
#   A pause from anywhere (the phone, a Bot, a window, a one-time schedule that is done) is counted. A Bot's tool or a script turning a
#   schedule on, or a restored backup turning it off, changes only this Mac.
# Besides its big file, each Mac writes a small one every round, zook-alive-<id>.json: that it is here, and which schedules it has on.
# Only Bot schedules at a time; folder and mail triggers and group schedules stay on their own Mac. The Mac that runs one uses its own
# Bot settings, access, connectors and CLI sign-in: none of those are in the files.
HANDOVER_GAP = 120     # a Mac whose last sync round is older than this has been away (asleep, closed): it looks at the folder before running
HANDOVER_SILENT = 900  # 15 minutes without a new small file: shown as 離線
ALIVE_FILE = re.compile(r'zook-alive-([0-9a-f]{16})\.json')
DEVICE_ID = re.compile(r'[0-9a-f]{16}')
_alive = {}


def handover_clock(): return time.time()


def handover_synced(item):
    return bool(item.get('botId')) and not item.get('groupId') and (item.get('trigger') or 'time') == 'time'


def handover_memory(store, reset=False):
    if reset: _alive.pop(str(store.dir), None)
    return _alive.setdefault(str(store.dir), dict(others={}, last=0, tried=0))


def handover_on(switch):
    """Whether a schedule is on everywhere: turned on, and no pause it has not seen."""
    on = switch.get('on')
    return bool(on) and all(n <= on['seen'].get(dev, 0) for dev, n in switch['paused'].items())


def handover_merge(mine, theirs):
    later = lambda on: (sum(on['seen'].values()), on['n'], on['by']) if on else (-1, -1, '')
    paused = dict(mine['paused'])
    for dev, n in theirs['paused'].items(): paused[dev] = max(paused.get(dev, 0), n)
    return dict(paused=paused, on=copy.deepcopy(max(mine.get('on'), theirs.get('on'), key=later)))


def handover_items(store):
    """Lock held. This Mac's Bot schedules as sync items. A pause made here, however it was made, is counted here."""
    own, items, marked = sync_state(store)['deviceId'], {}, False
    for item in store.data['schedules']:
        if not handover_synced(item): continue
        on = item.get('on', True) is not False
        if not item.get('owner'): item.update(owner=own, ownerRev=0); marked = True  # made here
        if not isinstance(item.get('switch'), dict):  # first shared: on everywhere only if made on in a window (a Bot's has createdBy)
            item.update(switch=dict(paused={}, on=dict(by=own, n=1, seen={}) if on and not item.get('createdBy') else None), lastOn=on); marked = True
        if item.get('lastOn') and not on:
            item['switch']['paused'][own] = item['switch']['paused'].get(own, 0) + 1; marked = True
        if item.get('lastOn') != on: item['lastOn'] = on; marked = True
        items['schedules:' + item['id']] = dict({k: item.get(k) for k in ('botId', 'name', 'content', 'time', 'repeat', 'date', 'day', 'owner', 'createdAt')},
                                                ownerRev=item.get('ownerRev') or 0, catchUp=item.get('catchUp', True) is not False, quiet=item.get('quiet') is True,
                                                switch=copy.deepcopy(item['switch']))
    if marked: store.save()
    return items


def handover_clean(value):
    """A schedule from another Mac's file, reduced to what a schedule form could have saved, or None."""
    try: return _handover_clean(value)
    except (TypeError, ValueError, AttributeError, KeyError): return None  # a broken item is skipped, never the whole round


def _handover_counts(value):
    if not isinstance(value, dict) or len(value) > 50 or any(not DEVICE_ID.fullmatch(k) or type(n) is not int or not 0 < n < 10 ** 9 for k, n in value.items()): raise ValueError()
    return dict(value)


def _handover_clean(value):
    if not isinstance(value.get('botId'), str) or not SYNC_ID.fullmatch(value['botId']) or not isinstance(value.get('owner'), str) or not DEVICE_ID.fullmatch(value['owner']): return None
    if any(not isinstance(value.get(k), bool) for k in ('catchUp', 'quiet')) or type(value.get('ownerRev')) is not int or not 0 <= value['ownerRev'] < 10 ** 9: return None
    if any(isinstance(v, str) and not _sync_encodes(v) for v in value.values()): return None  # text that cannot be written back out
    switch, on = value['switch'], value['switch'].get('on')
    if set(switch) != {'paused', 'on'} or (on is not None and (set(on) != {'by', 'n', 'seen'} or not DEVICE_ID.fullmatch(on['by']) or type(on['n']) is not int or not 0 < on['n'] < 10 ** 9)): return None
    switch = dict(paused=_handover_counts(switch['paused']), on=dict(by=on['by'], n=on['n'], seen=_handover_counts(on['seen'])) if on else None)
    content, at = value.get('content'), value.get('time')
    if not isinstance(content, str) or not content.strip() or len(content) > 30000 or not _text(value.get('name') or '', SCHEDULE_NAME_MAX): return None
    if not isinstance(at, str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', at) or not isinstance(value.get('repeat'), str) or value['repeat'] not in SCHEDULE_REPEATS: return None
    out = dict(botId=value['botId'], name=value.get('name') or '', content=content, time=at, repeat=value['repeat'], catchUp=value['catchUp'], quiet=value['quiet'],
               owner=value['owner'], ownerRev=value['ownerRev'], switch=switch, createdAt=value['createdAt'] if _text(value.get('createdAt'), 40) else '')
    if out['repeat'] == 'once':
        out['date'] = datetime.datetime.strptime(value['date'], '%Y-%m-%d').strftime('%Y-%m-%d')  # a date that does not exist raises: None
    if out['repeat'] == 'monthly':
        if type(value.get('day')) is not int or not 1 <= value['day'] <= 31: return None
        out['day'] = value['day']
    return out


def handover_put(store, sid, value, gone):
    """Lock held. Take a schedule from another Mac: its words and times, and whichever 負責 and 啟用 are later by their own rules."""
    if not store.find('bots', value['botId']): return 'bots:' + value['botId'] in gone  # its Bot was deleted: nothing to add
    item = store.find('schedules', sid)
    if item and not handover_synced(item): return True  # a trigger or group schedule here: this Mac's own
    now = datetime.datetime.fromtimestamp(handover_clock()).isoformat()
    if not item:
        if len(store.data['schedules']) >= MAX_SCHEDULES: return False
        item = dict(id=sid, on=False, lastOn=False, switch=dict(paused={}, on=None), owner=value['owner'], ownerRev=-1, since=now)
        if value['owner'] == sync_state(store)['deviceId']: item['fresh'] = True  # said to be this Mac's: off here until turned on in its window
        store.data['schedules'].append(item)
    when = lambda x: (x.get('time'), x.get('repeat'), x.get('date') if x.get('repeat') == 'once' else '', x.get('day') if x.get('repeat') == 'monthly' else '')
    if when(item) != when(value): item['since'] = max(item.get('since') or '', now)  # as the form does: only times from now on
    item.update({k: v for k, v in value.items() if k not in ('switch', 'owner', 'ownerRev')})
    taken = handover_owner(store, item, value['owner'], value['ownerRev']) is not False
    merged = handover_merge(item['switch'], value['switch'])
    if merged != item['switch']:  # turned on in a window or paused, on another Mac: here too
        item['switch'] = merged; on = handover_on(merged) and not (item.get('fresh') and item['owner'] == sync_state(store)['deviceId'])
        if on and item.get('on') is False: item['since'] = max(item.get('since') or '', now)
        item.update(on=on, lastOn=on)
        if not on: item.pop('held', None)
    return taken  # not taken: asked again next round


def handover_owner(store, item, owner, rev, user=False):
    """Lock held. The later choice of 負責的 Mac wins: the higher number, and with the same number the smaller id. A file never gives
    this Mac a schedule it has off: no Mac offers that (handover_macs), and so a schedule is never started here by a file alone."""
    if (rev, -int(owner, 16)) <= (item.get('ownerRev') or 0, -int(item.get('owner') or 'f' * 16, 16)): return
    own, was = sync_state(store)['deviceId'], item.get('owner')
    if owner == own and was != own and not user and item.get('on', True) is False: return False
    item.update(owner=owner, ownerRev=rev)
    if owner == own and was != own: item['since'] = max(item.get('since') or '', datetime.datetime.fromtimestamp(handover_clock()).isoformat())  # nothing from before is made up


def handover_remove(store, sid):
    store.data['schedules'][:] = [x for x in store.data['schedules'] if not (x.get('id') == sid and handover_synced(x))]


def handover_window_switch(store, item, was=None):
    """Lock held. Only the Mac's own window calls this (handler.py), when it makes a schedule or switches 啟用. Turning on here turns it on
    on every Mac, after every pause this Mac has seen; a pause is counted by handover_items, as any other."""
    if item.get('on', True) is False or was is True or not handover_synced(item) or not (store.data.get('sync') or {}).get('folder'): return
    item.pop('fresh', None)  # turned on by the user here: from now on it is as the others have it
    own = sync_state(store)['deviceId']; switch = item.get('switch') if isinstance(item.get('switch'), dict) else dict(paused={}, on=None)
    item.update(switch=dict(paused=switch['paused'], on=dict(by=own, n=((switch.get('on') or {}).get('n') or 0) + 1, seen=dict(switch['paused']))), lastOn=True)


def handover_read(folder, own):
    """The other Macs' small files, {id: set of schedules on there}. A file that cannot be read now is left out: its Mac stays as last seen."""
    out = {}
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
        if not isinstance(data, dict) or data.get('format') != 1 or not isinstance(data.get('at'), (int, float)) or isinstance(data['at'], bool) or not abs(data['at']) < 1e12 or not isinstance(data.get('ready'), list) or not isinstance(data.get('gave', {}), dict): continue
        gave = {sid: v for sid, v in data.get('gave', {}).items() if SYNC_ID.fullmatch(sid) and isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and DEVICE_ID.fullmatch(v[0]) and type(v[1]) is int and 0 < v[1] < 10 ** 9}
        ids = lambda key: {x for x in data.get(key) or [] if isinstance(x, str) and SYNC_ID.fullmatch(x)} if isinstance(data.get(key, []), list) else set()
        out[match.group(1)] = dict(at=data['at'], ready=ids('ready'), kept=ids('kept'), gave=gave, left=data.get('left') is True)
    return out


def handover_publish(store, others):
    """Lock held, after a round has read the folder and taken the others' changes. Note when each other Mac's small file last changed (by
    this Mac's clock), take the schedules a Mac gave away as it stopped syncing, then write this Mac's small file."""
    state = sync_state(store); folder, own = state.get('folder'), state['deviceId']
    mem, now = handover_memory(store), handover_clock()
    for dev, info in (others or {}).items():
        for sid, (owner, rev) in info['gave'].items():
            item = store.find('schedules', sid)
            if item and handover_synced(item) and item.get('owner') == dev: handover_owner(store, item, owner, rev)  # only what was its own
    back = now - mem['last'] > HANDOVER_GAP  # away meanwhile: what was seen before then says nothing about now
    for dev, info in (others or {}).items():
        was = mem['others'].get(dev)
        mem['others'][dev] = dict(info, changed=now if back or not was or was['at'] != info['at'] else was['changed'])
    if back:
        for info in mem['others'].values(): info['changed'] = max(info['changed'], now)
    ready = [x['id'] for x in store.data['schedules'] if handover_synced(x) and x.get('on', True) is not False and store.find('bots', x['botId'])]
    if handover_write(folder, own, dict(format=1, at=now, ready=ready)): mem['last'] = now


def handover_write(folder, own, payload):
    try:
        fd, temp = tempfile.mkstemp(prefix='.zook-alive-', dir=folder)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(payload, f)
            os.replace(temp, os.path.join(folder, 'zook-alive-%s.json' % own))
        finally:
            if os.path.exists(temp): os.unlink(temp)
        return True
    except OSError: return False


def handover_turn(store, item):
    """Lock held. Whether this Mac runs this schedule now: 'run' or 'wait'."""
    state = store.data.get('sync') or {}
    if not state.get('folder') or not handover_synced(item): return 'run'
    if (item.get('owner') or state.get('deviceId')) != state.get('deviceId'): return 'wait'  # another Mac's: never here
    # Just back (asleep, closed): look at the folder first, in case the user gave it to another Mac meanwhile. A round that could not
    # read the folder still counts: then this Mac goes on as it would alone.
    return 'run' if 0 <= handover_clock() - handover_memory(store)['tried'] <= max(HANDOVER_GAP, 3 * float(os.environ.get('ZOOK_SYNC_EVERY') or SYNC_EVERY)) else 'wait'


def handover_macs(store):
    """Lock held. The Macs that can be responsible for each schedule: {schedule: [Mac ids]}, and which Macs are 離線."""
    state = sync_state(store); own, mem, now = state['deviceId'], handover_memory(store), handover_clock()
    names = {o.get('id'): o.get('name') for o in state.get('others') or [] if isinstance(o, dict)}
    here = {dev: info['ready'] for dev, info in mem['others'].items() if dev in names and now - info['changed'] <= HANDOVER_SILENT}
    able = {x['id']: ([own] if x.get('on', True) is not False else []) + sorted(dev for dev, ready in here.items() if x['id'] in ready)
            for x in store.data['schedules'] if handover_synced(x)}
    return able, {dev for dev in names if dev not in here}


def handover_view(store):
    """Lock held. For the schedule page and the phone: each schedule's Mac, whether it is 離線 or has it off, and who else could take it."""
    state = store.data.get('sync') or {}
    if not state.get('folder'): return {}
    able, away = handover_macs(store); own = state['deviceId']
    others = handover_memory(store)['others']
    names = dict({o.get('id'): o.get('name') for o in state.get('others') or [] if isinstance(o, dict)}, **{own: state.get('deviceName') or 'Mac'})
    out = {}
    for x in store.data['schedules']:
        if not handover_synced(x): continue
        owner = x.get('owner') or own
        if x['id'] in others.get(owner, {}).get('kept', ()):  # it stopped syncing with no other Mac to give this to: it runs it there, alone
            out[x['id']] = dict(owner=owner, ownerName='已停止同步的 Mac', problem='負責的 Mac 已停止同步，只在那台執行', choices=[]); continue
        problem = '負責的 Mac 離線' if owner in away or owner not in names else '負責的 Mac 沒有啟用這個排程' if owner not in able[x['id']] and x.get('on', True) is not False else ''
        out[x['id']] = dict(owner=owner, ownerName=names.get(owner) or '另一台 Mac', problem=problem, choices=[dict(id=d, name=names[d]) for d in able[x['id']]])
    return out


def handover_set_owner(store, item, owner):
    """Lock held. The user (in a Mac's window or on the phone) gives a schedule to another Mac: one that has it on and was heard from lately."""
    state = store.data.get('sync') or {}
    if not isinstance(owner, str) or not DEVICE_ID.fullmatch(owner) or not handover_synced(item): raise ValueError('請選擇負責的 Mac。')
    if owner == (item.get('owner') or state.get('deviceId')): return
    here = owner == state.get('deviceId') and item.get('on', True) is not False  # as the form saves it now
    if not state.get('folder') or not (here or owner in handover_macs(store)[0].get(item['id'], [])): raise ValueError('這台 Mac 離線或沒有啟用這個排程，請選另一台。')
    if item['id'] in handover_memory(store)['others'].get(item.get('owner'), {}).get('kept', ()): raise ValueError('負責的 Mac 已停止同步，排程只在那台執行。')
    handover_owner(store, item, owner, (item.get('ownerRev') or 0) + 1, True)


def handover_leave(store, keep=True):
    """Lock held, before this Mac stops syncing. Each schedule it is responsible for goes to another Mac that has it on, if there is one;
    the schedules of other Macs stop here. What it could not give away, it goes on running by itself. The others learn it from its small
    file, which stays in the folder (its big one is removed)."""
    handover_items(store)  # a pause made since the last round is counted first
    state = sync_state(store); able, own, gave, kept = handover_macs(store)[0], state['deviceId'], {}, []
    for x in store.data['schedules']:
        if not handover_synced(x): continue
        if (x.get('owner') or own) == own:
            others = [d for d in able[x['id']] if d != own]
            if others: x.update(owner=others[0], ownerRev=(x.get('ownerRev') or 0) + 1); gave[x['id']] = [x['owner'], x['ownerRev']]
            elif keep and x.get('on', True) is not False: kept.append(x['id'])
        if (x.get('owner') or own) != own:  # another Mac's: off here, and on joining again it is as the others have it
            x.update(on=False, lastOn=False); x.pop('held', None)
            if keep: x.pop('switch', None)  # not after a restore: what is put back stays off here
    if state.get('folder'): handover_write(state['folder'], own, dict(format=1, at=handover_clock(), ready=[], kept=kept, gave=gave, left=True))


def handover_join(store):
    """Lock held, when syncing starts. Whatever was switched here before (a restored backup turns every schedule off) is not a pause to
    send: it stays on this Mac."""
    handover_memory(store, reset=True)
    for x in store.data['schedules']:
        if handover_synced(x): x['lastOn'] = x.get('on', True) is not False
