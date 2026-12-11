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
# - 啟用 shows the same on every Mac. A schedule from another Mac runs here only once the user has turned it on or saved it in this Mac's
#   window ('armed', never synced): a file alone never starts anything here, and only such a Mac can be given it.
# - How far it got travels too: 'timed' (new times saved, or turned on, in a window) with the schedule, and 'ran' (the last time run)
#   in the small file, so a run never looks like a newer change. A Mac given a schedule goes on from there, making up or marking 錯過
#   as one Mac would.
# Stopping 多台 Mac 同步 hands nothing over: that Mac goes on with the schedules it is responsible for, and the others see it 離線. Its
# window can take one of the others' schedules (由哪台 Mac 執行).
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
    for dev, n in theirs['paused'].items():
        if dev in paused or len(paused) < 50: paused[dev] = max(paused.get(dev, 0), n)  # with this Mac's own, never more than a file may carry
    return dict(paused=paused, on=copy.deepcopy(max(mine.get('on'), theirs.get('on'), key=later)))


def handover_items(store):
    """Lock held. This Mac's Bot schedules as sync items. A pause made here, however it was made, is counted here."""
    own, items, marked = sync_state(store)['deviceId'], {}, False
    for item in store.data['schedules']:
        if not handover_synced(item):  # a group or trigger schedule now: if it is a Bot's at a time again, it starts over as made here
            if 'owner' in item: [item.pop(k, None) for k in ('owner', 'ownerRev', 'switch', 'lastOn')]; marked = True
            continue
        on = item.get('on', True) is not False
        if not item.get('owner') or not isinstance(item['owner'], str) or not DEVICE_ID.fullmatch(item['owner']):  # made here, or here before syncing
            item.update(owner=own, ownerRev=int(on), armed=on, ran=item.get('ran') or item.get('since') or ''); marked = True  # one that is on here wins over the same one off elsewhere
        try: item['switch'] = _handover_switch(item['switch'])  # a backup's copy is checked as a file is
        except (TypeError, ValueError, AttributeError, KeyError):  # first shared: as it is here
            item.update(switch=dict(paused={}, on=dict(by=own, n=1, seen={}) if on else None), lastOn=on); marked = True
        if on and not item.get('lastOn'):  # turned on, but not in this window (a Bot's tool, a script): only a window turns it on
            item['on'] = on = False; marked = True
        if item.get('lastOn') and not on:
            item['switch']['paused'][own] = item['switch']['paused'].get(own, 0) + 1; marked = True
        if item.get('lastOn') != on: item['lastOn'] = on; marked = True
        items['schedules:' + item['id']] = dict({k: item.get(k) for k in ('botId', 'name', 'content', 'time', 'repeat', 'date', 'day', 'owner', 'createdAt', 'timed')},
                                                ownerRev=item.get('ownerRev') or 0, catchUp=item.get('catchUp', True) is not False, quiet=item.get('quiet') is True,
                                                switch=copy.deepcopy(item['switch']))
    if marked: store.save()
    return items


def handover_clean(value):
    """A schedule from another Mac's file, reduced to what a schedule form could have saved, or None."""
    try: return _handover_clean(value)
    except (TypeError, ValueError, AttributeError, KeyError): return None  # a broken item is skipped, never the whole round


def _handover_counts(value):
    if not isinstance(value, dict) or len(value) > 64 or any(not DEVICE_ID.fullmatch(k) or type(n) is not int or not 0 < n < 10 ** 9 for k, n in value.items()): raise ValueError()
    return dict(value)


def _handover_switch(switch):
    on = switch.get('on')
    if set(switch) != {'paused', 'on'} or (on is not None and (set(on) != {'by', 'n', 'seen'} or not DEVICE_ID.fullmatch(on['by']) or type(on['n']) is not int or not 0 < on['n'] < 10 ** 9)): raise ValueError()
    paused, seen = _handover_counts(switch['paused']), _handover_counts(on['seen']) if on else {}
    if any(n > paused.get(dev, 0) for dev, n in seen.items()): raise ValueError()  # a turning on saw only pauses there were
    return dict(paused=paused, on=dict(by=on['by'], n=on['n'], seen=seen) if on else None)


def _handover_clean(value):
    if not isinstance(value.get('botId'), str) or not SYNC_ID.fullmatch(value['botId']) or not isinstance(value.get('owner'), str) or not DEVICE_ID.fullmatch(value['owner']): return None
    if any(not isinstance(value.get(k), bool) for k in ('catchUp', 'quiet')) or type(value.get('ownerRev')) is not int or not 0 <= value['ownerRev'] < 10 ** 9: return None
    if any(isinstance(v, str) and not _sync_encodes(v) for v in value.values()): return None  # text that cannot be written back out
    switch = _handover_switch(value['switch'])
    content, at = value.get('content'), value.get('time')
    if not isinstance(content, str) or not content.strip() or len(content) > 30000 or not _text(value.get('name') or '', SCHEDULE_NAME_MAX): return None
    if not isinstance(at, str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', at) or not isinstance(value.get('repeat'), str) or value['repeat'] not in SCHEDULE_REPEATS: return None
    out = dict(botId=value['botId'], name=value.get('name') or '', content=content, time=at, repeat=value['repeat'], catchUp=value['catchUp'], quiet=value['quiet'],
               owner=value['owner'], ownerRev=value['ownerRev'], switch=switch, createdAt=value['createdAt'] if _text(value.get('createdAt'), 40) else '',
               timed=_handover_since(value.get('timed')))
    if out['repeat'] == 'once':
        out['date'] = datetime.datetime.strptime(value['date'], '%Y-%m-%d').strftime('%Y-%m-%d')  # a date that does not exist raises: None
    if out['repeat'] == 'monthly':
        if type(value.get('day')) is not int or not 1 <= value['day'] <= 31: return None
        out['day'] = value['day']
    return out


def _handover_since(value):
    """Where another Mac's runs got to: a local time as that Mac wrote it, or '' when it does not read as one. Used only up to this
    Mac's now: that Mac's clock may be ahead, or in another time zone."""
    try: when = datetime.datetime.fromisoformat(value)
    except (TypeError, ValueError): return ''
    return '' if when.tzinfo else when.isoformat()


def handover_old(at):
    """Whether another Mac's big file was written more than a day ago (its own clock): a Mac gone, not waited for."""
    try: return datetime.datetime.fromisoformat(at).timestamp() < handover_clock() - 86400
    except (TypeError, ValueError, OverflowError, OSError): return False


def handover_put(store, sid, value, gone):
    """Lock held. Take a schedule from another Mac: its words and times, and whichever 負責 and 啟用 are later by their own rules."""
    if not store.find('bots', value['botId']): return 'bots:' + value['botId'] in gone  # its Bot was deleted: nothing to add
    item = store.find('schedules', sid)
    if item and not handover_synced(item): return True  # a trigger or group schedule here: this Mac's own
    now = datetime.datetime.fromtimestamp(handover_clock()).isoformat()
    if not item:
        if len(store.data['schedules']) >= MAX_SCHEDULES: return False
        item = dict(id=sid, on=False, lastOn=False, switch=dict(paused={}, on=None), owner=value['owner'], ownerRev=-1, since=now)
        store.data['schedules'].append(item)
    item.update({k: v for k, v in value.items() if k not in ('switch', 'owner', 'ownerRev', 'timed')}, timed=max(item.get('timed') or '', value['timed']))
    item['since'] = max(item.get('since') or '', min(item['timed'], now))  # new times or turned on, on another Mac: only times from then on
    handover_owner(store, item, value['owner'], value['ownerRev'])
    merged = handover_merge(item['switch'], value['switch'])
    if merged != item['switch']:  # turned on in a window or paused, on another Mac: here too
        item['switch'] = merged; on = handover_on(merged)
        item.update(on=on, lastOn=on)
        if not on: item.pop('held', None)
    return True


def handover_owner(store, item, owner, rev):
    """Lock held. The later choice of 負責的 Mac wins: the higher number, and with the same number the smaller id."""
    if (rev, -int(owner, 16)) <= (item.get('ownerRev') or 0, -int(item.get('owner') or 'f' * 16, 16)) or rev > max(item.get('ownerRev') or 0, 0) + 1000: return  # a file never uses up the numbers
    own, was = sync_state(store)['deviceId'], item.get('owner')
    item.update(owner=owner, ownerRev=rev); item.pop('held', None)
    if owner == own != was and (item.get('ran') or item.get('timed')):  # given to this Mac: from the last run on, not from when it heard
        item['since'] = min(max(item.get('ran') or '', item.get('timed') or ''), datetime.datetime.fromtimestamp(handover_clock()).isoformat())


def handover_remove(store, sid):
    store.data['schedules'][:] = [x for x in store.data['schedules'] if not (x.get('id') == sid and handover_synced(x))]


def handover_window_switch(store, item, was=None):
    """Lock held. Only the Mac's own window calls this (handler.py), when it saves a schedule. Saved on here, it may run here; turned on
    here, it is on on every Mac, after every pause this Mac has seen. A pause is counted by handover_items, as any other."""
    if item.get('on', True) is False or not handover_synced(item): return
    item['armed'] = True
    if was is True or not (store.data.get('sync') or {}).get('folder'): return
    own = sync_state(store)['deviceId']; switch = item.get('switch') if isinstance(item.get('switch'), dict) else dict(paused={}, on=None)
    if item.get('lastOn') and was is False: switch['paused'][own] = switch['paused'].get(own, 0) + 1  # paused since the last round: counted first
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
        if not isinstance(data, dict) or data.get('format') != 1 or not isinstance(data.get('at'), (int, float)) or isinstance(data['at'], bool) or not abs(data['at']) < 1e12 or not isinstance(data.get('ready'), list): continue
        owners, ran = data.get('owners'), data.get('ran')
        if not isinstance(owners, dict) or not isinstance(ran, dict): continue  # a file without whose each schedule is says nothing new
        owners = {k: v for k, v in owners.items() if SYNC_ID.fullmatch(k) and isinstance(v, list) and len(v) == 2 and isinstance(v[0], str) and DEVICE_ID.fullmatch(v[0]) and type(v[1]) is int and 0 <= v[1] < 10 ** 9}
        out[match.group(1)] = dict(at=data['at'], ready={x for x in data['ready'] if isinstance(x, str) and SYNC_ID.fullmatch(x)}, owners=owners,
                                   ran={k: _handover_since(v) for k, v in ran.items() if k in owners})
    return out


def handover_seen(store, others):
    """Lock held, in a round that read the folder. Note when each other Mac's small file last changed (by this Mac's clock), and take
    the 負責的 Mac each one knows: the small files come quickly, so a Mac just back learns that before it runs anything. Returns the
    Macs seen writing since this Mac was last away."""
    mem, now = handover_memory(store), handover_clock()
    back = now - mem['last'] > HANDOVER_GAP  # away meanwhile: what was seen before then says nothing about now
    for dev, info in (others or {}).items():
        was = mem['others'].get(dev)
        moved = bool(was) and not back and was['at'] != info['at']  # seen writing while this Mac was here: it can be given schedules
        mem['others'][dev] = dict(info, changed=now if back or not was or was['at'] != info['at'] else was['changed'], moved=moved or bool(was and was['moved'] and not back))
        for sid, (owner, rev) in info['owners'].items():
            item = store.find('schedules', sid)
            if not item or not handover_synced(item) or not item.get('owner'): continue
            item['ran'] = max(item.get('ran') or '', info['ran'].get(sid) or '')
            item['since'] = max(item.get('since') or '', min(item['ran'], datetime.datetime.fromtimestamp(handover_clock()).isoformat()))  # run on another Mac: never again here
            handover_owner(store, item, owner, rev)
    if back:
        for info in mem['others'].values(): info.update(changed=max(info['changed'], now), moved=False)
    mem['last'] = now
    return {dev for dev, info in mem['others'].items() if info['moved']}


def handover_publish(store):
    """Lock held, after a round. This Mac's small file: that it is here, the schedules it can run, and whose each one is."""
    state = sync_state(store); folder, own = state.get('folder'), state['deviceId']
    synced = [x for x in store.data['schedules'] if handover_synced(x) and x.get('owner')]
    payload = dict(format=1, at=handover_clock(), ready=[x['id'] for x in synced if handover_ready(x) and store.find('bots', x['botId'])],
                   owners={x['id']: [x['owner'], x.get('ownerRev') or 0] for x in synced}, ran={x['id']: x['ran'] for x in synced if x.get('ran')})
    try:
        fd, temp = tempfile.mkstemp(prefix='.zook-alive-', dir=folder)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(payload, f)
            os.replace(temp, os.path.join(folder, 'zook-alive-%s.json' % own))
        finally:
            if os.path.exists(temp): os.unlink(temp)
    except OSError: pass  # said by the round's own write (sync.py)


def handover_ready(item): return handover_synced(item) and item.get('on', True) is not False and bool(item.get('armed'))


def handover_turn(store, item, late=None):
    """Lock held. Whether this Mac runs this schedule now: 'run' or 'wait'. late: how long ago it was due."""
    state = store.data.get('sync') or {}
    if not handover_synced(item) or not item.get('owner'): return 'run'  # never synced: as always
    if item['owner'] != state.get('deviceId') or not item.get('armed'): return 'wait'  # another Mac's, or not turned on in this window: never here
    if not state.get('folder'): return 'run'  # syncing stopped: this Mac goes on with its own
    # Just back (asleep, closed): look at the folder first, in case the user gave it to another Mac meanwhile. A round that could not
    # read the folder still counts: then this Mac goes on as it would alone.
    if not handover_away(store): return 'run'
    if late is not None and late <= 180: item['held'] = True  # due while it waits: run after, even with 錯過時補跑 off (scheduling.py)
    return 'wait'


def handover_heard(store, missing):
    """Lock held, after a round. Just back, this Mac waits for the Macs still missing, for 15 minutes at most; then its schedules may
    run. Returns those still waited for."""
    mem, now = handover_memory(store), handover_clock()
    missing = {d for d in missing if not (d in mem['others'] and now - mem['others'][d]['at'] > 86400)}  # a Mac silent for a day (its own clock): not waited for
    if not 0 <= now - mem.get('heard', now) <= HANDOVER_GAP: mem['short'] = 0  # asleep while waiting: the 15 minutes start again
    mem['heard'] = now
    mem['short'] = (mem.get('short') or now) if missing else 0
    if missing and now - mem['short'] <= HANDOVER_SILENT: return missing
    mem.update(tried=now, short=0)
    return set()


def handover_away(store):
    """Whether no round has read the folder lately: this Mac was asleep or closed, or has just started."""
    return not 0 <= handover_clock() - handover_memory(store)['tried'] <= max(HANDOVER_GAP, 3 * float(os.environ.get('ZOOK_SYNC_EVERY') or SYNC_EVERY))


def handover_macs(store, sure=True):
    """Lock held. The Macs that have each schedule on and turned on there: {schedule: [Mac ids]}, and which Macs are 離線. sure: only
    Macs seen writing since this Mac was last away, as those it may be given to."""
    state = sync_state(store); own, mem, now = state['deviceId'], handover_memory(store), handover_clock()
    names = {o.get('id'): o.get('name') for o in state.get('others') or [] if isinstance(o, dict)}
    here = {dev: info['ready'] for dev, info in mem['others'].items() if dev in names and now - info['changed'] <= HANDOVER_SILENT}
    able = {x['id']: ([own] if handover_ready(x) else []) + sorted(dev for dev, ready in here.items() if x['id'] in ready and (mem['others'][dev]['moved'] or not sure))
            for x in store.data['schedules'] if handover_synced(x)}
    return able, {dev for dev in names if dev not in here}


def handover_view(store, window=True):
    """Lock held. For the schedule page and the phone: each schedule's Mac, whether it is 離線 or has it off, and who else could take it.
    In this Mac's window, this Mac can always take one that is on: saving it there turns it on here (handover_window_switch)."""
    state = store.data.get('sync') or {}
    if not state.get('folder'):  # stopped syncing: what another Mac is responsible for is never run here, unless this window takes it
        return {x['id']: dict(owner=x['owner'], ownerName='另一台 Mac', problem='這台已停止同步，由另一台 Mac 執行', choices=[dict(id=state.get('deviceId'), name='這台 Mac')] if window else [])
                if x['owner'] != state.get('deviceId') else dict(owner=x['owner'], ownerName='這台 Mac', problem='在這台開啟後才會執行', choices=[])
                for x in store.data['schedules'] if handover_synced(x) and x.get('owner') and (x['owner'] != state.get('deviceId') or not x.get('armed'))}
    able, away = handover_macs(store); ready = handover_macs(store, False)[0]; own = state['deviceId']
    names = dict({o.get('id'): o.get('name') for o in state.get('others') or [] if isinstance(o, dict)}, **{own: state.get('deviceName') or 'Mac'})
    out = {}
    for x in store.data['schedules']:
        if not handover_synced(x): continue
        owner = x.get('owner') or own
        problem = '等同步資料夾更新後執行（最多 15 分鐘）' if owner == own and state.get('waiting') and handover_away(store) else '負責的 Mac 離線' if owner in away or owner not in names else '負責的 Mac 還沒開啟這個排程' if owner not in ready[x['id']] and x.get('on', True) is not False else ''
        out[x['id']] = dict(owner=owner, ownerName=names.get(owner) or '另一台 Mac', here=owner == own, problem=problem,
                            choices=[dict(id=d, name=names[d]) for d in able[x['id']] + ([own] if window and own not in able[x['id']] and x.get('on', True) is not False else [])])
    return out


def handover_set_owner(store, item, owner, window=False):
    """Lock held. The user (in a Mac's window or on the phone) gives a schedule to another Mac: one that has it on, turned on in its own
    window, and was heard from lately. Saved on in this window, it may go to this Mac (handover_window_switch turns it on here)."""
    state = store.data.get('sync') or {}
    if not isinstance(owner, str) or not DEVICE_ID.fullmatch(owner) or not handover_synced(item): raise ValueError('請選擇負責的 Mac。')
    if owner == (item.get('owner') or state.get('deviceId')): return
    here = window and owner == state.get('deviceId') and item.get('on', True) is not False  # as the form saves it now
    if not (here or state.get('folder') and owner in handover_macs(store)[0].get(item['id'], [])): raise ValueError('這台 Mac 離線或沒有啟用這個排程，請選另一台。')
    if (item.get('ownerRev') or 0) + 1 >= 10 ** 9: raise ValueError('這個排程無法再改派。')
    handover_owner(store, item, owner, (item.get('ownerRev') or 0) + 1)


def handover_join(store):
    """Lock held, when syncing starts again. Paused while not syncing: sent as any pause. Turned on in this window meanwhile: on
    everywhere."""
    sync_state(store).update(others=[], waiting=[])  # the Macs of another folder are not waited for
    for x in store.data['schedules']:
        if handover_synced(x) and x.get('owner') and x.get('on', True) is not False and not x.get('lastOn'): handover_window_switch(store, x, False)  # only a window turns one on


def handover_rewind(schedules):
    """Data put back from a backup (or older data). Each schedule shared with other Macs is as the copy has it, not a pause to send;
    and none runs here until turned on here again: who runs it may have changed since the copy was made."""
    for x in schedules:
        if isinstance(x, dict) and x.get('owner'): x.update(lastOn=x.get('on', True) is not False); x.pop('armed', None)
