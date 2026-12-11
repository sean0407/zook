# 排程主機 (#414b): with 多台 Mac 同步, the user picks one Mac in 設定 to run the Bots' timed schedules. The list travels to every Mac,
# where it can be seen, paused and changed (newer wins, as for anything synced); only the host runs it. What a run leaves (since, the
# runs, 錯過) stays on the host. A host that is not heard from is shown 離線, and nothing else takes over: the user picks another one in
# a Mac's window, and that one starts from then, making up nothing. With no host picked, schedules stay on the Mac that made them.
# Loaded after sync.py.
HOST_SILENT = 900  # 離線 after 15 minutes without a new file
HOST_BEAT = 300    # the host writes its file at least this often, changed or not
host_now = datetime.datetime.now  # tests set the clock here
HOST_FIELDS = ('botId', 'name', 'content', 'time', 'repeat', 'date', 'day', 'on', 'catchUp', 'quiet', 'done', 'createdAt', 'madeOn', 'editedAt')


def host_of(store): return (store.data.get('sync') or {}).get('host') or ''


def host_shared(item): return bool(item.get('botId')) and not item.get('groupId') and (item.get('trigger') or 'time') == 'time'


def host_set(store, host):
    """Lock held. The host picked in a window, or by a newer choice from another Mac. The one that becomes it starts from now."""
    state = sync_state(store)
    if host == state['deviceId'] and state.get('host') != host: state['hostFrom'] = host_now().isoformat()
    state['host'] = host


def host_items(store):
    """Lock held. The choice, once made anywhere; with a host, the Bots' timed schedules as the form leaves them."""
    state = sync_state(store); items = {'settings:host': dict(host=state['host'])} if 'host' in state else {}
    if not state.get('host'): return items
    for x in store.data['schedules']:
        if not host_shared(x): continue
        x.setdefault('madeOn', state['deviceId'])
        items['schedules:' + x['id']] = dict({k: x.get(k) for k in HOST_FIELDS}, on=x.get('on', True) is not False, catchUp=x.get('catchUp', True) is not False,
                                             quiet=x.get('quiet') is True, done=x.get('done') is True, name=x.get('name') or '')
    return items


def host_clean(key, value):
    """A value from another Mac's file, checked field by field as the form checks it, or None."""
    if key == 'settings:host':
        host = value.get('host')
        return dict(host=host) if host == '' or isinstance(host, str) and re.fullmatch(r'[0-9a-f]{16}', host) else None
    if not SYNC_ID.fullmatch(str(value.get('botId') or '')) or not _text(value.get('content'), 30000) or not value['content'].strip(): return None
    if not isinstance(value.get('time'), str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', value['time']) or not isinstance(value.get('repeat'), str) or value['repeat'] not in SCHEDULE_REPEATS: return None
    if any(not isinstance(value.get(k), bool) for k in ('on', 'catchUp', 'quiet', 'done')) or not _text(value.get('name'), SCHEDULE_NAME_MAX): return None
    if not isinstance(value.get('madeOn'), str) or not re.fullmatch(r'[0-9a-f]{16}', value['madeOn']): return None
    out = {k: value[k] for k in ('botId', 'name', 'content', 'time', 'repeat', 'on', 'catchUp', 'quiet', 'done', 'madeOn')}
    out.update(createdAt=value['createdAt'] if _text(value.get('createdAt'), 40) else '', date=None, day=None, editedAt='')
    try:
        if value.get('editedAt'): out['editedAt'] = datetime.datetime.strptime(value['editedAt'][:19], '%Y-%m-%dT%H:%M:%S').isoformat()
        if out['repeat'] == 'once': out['date'] = datetime.datetime.strptime(value.get('date'), '%Y-%m-%d').strftime('%Y-%m-%d')
    except (TypeError, ValueError): return None
    if out['repeat'] == 'monthly':
        if type(value.get('day')) is not int or not 1 <= value['day'] <= 31: return None
        out['day'] = value['day']
    return out


def host_put(store, key, value, gone):
    """Lock held. A host choice, or a schedule as another Mac saved it. Returns False when it cannot be applied yet."""
    if key == 'settings:host':  # only a Mac that writes to this folder, or none
        state = sync_state(store); host = value['host']
        if host not in ('', state['deviceId']) and not os.path.isfile(os.path.join(state.get('folder') or '', 'zook-sync-%s.json' % host)): return False
        host_set(store, host); return True
    if not host_of(store): return False  # no host now: each Mac keeps its own
    if not store.find('bots', value['botId']): return 'bots:' + value['botId'] in gone  # its Bot is not here yet, or was deleted
    sid = key.split(':')[1]; item = store.find('schedules', sid)
    if item and not host_shared(item): return True  # a group or trigger schedule here with the same id: this Mac's own
    now = host_now().isoformat()
    if not item:
        if sum(map(host_shared, store.data['schedules'])) >= MAX_SCHEDULES: return False
        item = dict(id=sid); store.data['schedules'].append(item)
    item.update(value)
    item['since'] = max(item.get('since') or '', min(value['editedAt'] or now, now))  # as the form leaves it: only times after it was saved
    if not item['on']: item.pop('held', None)
    return True


def host_remove(store, key):
    """Lock held. A schedule deleted on another Mac."""
    if host_of(store): store.data['schedules'][:] = [x for x in store.data['schedules'] if not (x.get('id') == key.split(':')[1] and host_shared(x))]
    return True


def host_runs(store, item, due):
    """Lock held. Whether this Mac runs this schedule at this time."""
    if not host_shared(item): return True  # a group or trigger schedule: always this Mac's own
    state = store.data.get('sync') or {}; own = state.get('deviceId')
    if not state.get('host'): return item.get('madeOn', own) == own
    return state['host'] == own and due.isoformat() > (state.get('hostFrom') or '') and host_heard(store)


def host_heard(store):
    """Whether this Mac read the folder in the last two minutes. Just back (asleep, closed), or the folder gone or not syncing: the host
    runs nothing, as the other Macs see it 離線, in case another Mac was made the host meanwhile."""
    return bool((store.data.get('sync') or {}).get('folder')) and 0 <= host_now().timestamp() - store.__dict__.get('_host_read', -1e18) <= 120


def host_beat(store, target):
    """Whether the host should write its file now even with nothing changed, so the others can tell it is there."""
    try: return host_of(store) == sync_state(store)['deviceId'] and host_now().timestamp() - os.path.getmtime(target) > HOST_BEAT
    except OSError: return True


def host_view(store):
    """Lock held. For 設定, the schedule page and the phone: the host, who could be it, and the line shown under each schedule run elsewhere."""
    state = sync_state(store); own, host = state['deviceId'], state.get('host') or ''
    others = {o['id']: o for o in state.get('others') or [] if isinstance(o, dict) and o.get('id')}
    names = dict({k: o.get('name') or 'Mac' for k, o in others.items()}, **{own: state['deviceName']})
    def fresh(at):
        try: return 0 <= host_now().timestamp() - datetime.datetime.fromisoformat(at).timestamp() <= HOST_SILENT
        except (TypeError, ValueError): return False
    away = bool(host) and host != own and not fresh((others.get(host) or {}).get('at'))
    note = ('' if host_heard(store) else '這台讀不到同步資料夾，排程不會執行') if host == own else '' if not host else '排程主機離線' if away else '由「%s」執行' % names.get(host, '另一台 Mac')
    choices = [dict(id='', name='不指定（各台只跑自己的）')] + [dict(id=k, name=v) for k, v in names.items()] + ([dict(id=host, name='另一台 Mac')] if host and host not in names else [])
    lines = {x['id']: note if host else '在建立它的 Mac 執行；這裡的修改不會同步' for x in store.data['schedules'] if host_shared(x) and (host or x.get('madeOn', own) != own)}
    return dict(host=host, hostAway=away, hostChoices=choices, scheduleLines={k: v for k, v in lines.items() if v})
