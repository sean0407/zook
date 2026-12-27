# Taking something from a Mac whose Zook is from before 以這台為準: what that would take the place of here is kept in a 舊版同步前 backup first.
# Used by a round of syncing (sync.py). Loaded by backend/server.py into one shared namespace.
OLDER_BOT = 'zook-replaced'  # only in 舊版同步前 backups: a Bot whose conversations are what an older Zook's files took the place of


def _says(key, value):
    """What an item says, piece by piece: when every piece is in the version that takes its place, nothing is lost."""
    kind = key.split(':')[0]
    if kind == 'chats': return _words(value.get('messages') or [])
    named = dict(knowledge=(('標題', 'title'), ('內容', 'content'), ('標籤', 'tags')), memories=(('記憶', 'content'),), bots=(('名稱', 'name'), ('職稱', 'jobTitle'), ('指示', 'instructions'), ('個性', 'persona'), ('CLI', 'provider'), ('模型', 'model')),
                 settings=(('自訂指示', 'rules'), ('分組', 'sections'), ('備用順序', 'order'))).get(kind, ())
    return [(label, str(x)) for label, k in named for x in (value.get(k) if isinstance(value.get(k), list) else [value.get(k)]) if x]


def _older_talks(store, name):
    """The conversations of OLDER_BOT in one backup, by id; {} when it cannot be put back."""
    try: data = backup_check(backup_read(backup_path(store, name)))
    except Exception: return {}
    return _talks_of(next((b for b in data['bots'] if b['id'] == OLDER_BOT), None))


def _talks_of(bot): return {c['id']: dict(c, messages=chat_messages(bot, c['id'])) for c in list(ensure_chats(bot)) if chat_messages(bot, c['id'])} if bot else {}


def sync_older(store, others, local, skipped):
    """Lock held. A Zook from before 以這台為準 passes on what a Mac put back, but not that it was put back. So whatever such a file is about to take the
    place of here has to be in a 舊版同步前 backup first, told by what it says. Every such backup also carries what the earlier ones kept (OLDER_BOT), so
    trimming them loses none of it. They are read only when something here would be lost. Returns (the Macs to take nothing from this round, why)."""
    stamps, tombs, lost, names = sync_marks(store)['stamps'], sync_marks(store)['tombs'], {}, {}
    for device, items, _ in others:
        for key, entry in items.items() if isinstance(device, dict) and 'bases' not in device else ():
            mine = stamps.get(key)
            if not mine or key not in local or key in skipped or not _stamp_ok(entry) or (entry['t'], str(entry.get('h'))) <= max((mine[1], mine[0]), (tombs.get(key, -1), 'g')): continue
            value = sync_clean(key, entry.get('v'))
            if value is None or (key == 'settings:fallbacks' and not value['order'] and not _history(entry.get('p'))): continue
            says = _says(key, local[key])
            if set(says) - set(_says(key, value)): lost[_digest([key, says])[:16]] = key, says; names[device['id']] = device['name']
    if not lost: return (), ''
    known, kept, live = store.__dict__.get('_older_kept') or {}, {}, store.find('bots', OLDER_BOT)
    for name in [x['name'] for x in backup_list(store) if x['kind'] == 'older']:  # newest first
        try: at = backup_path(store, name).stat(); at = (at.st_size, at.st_mtime_ns)
        except (OSError, AttributeError): continue
        kept[name] = known[name] if name in known and known[name][0] == at else (at, set(_older_talks(store, name)))
    store.__dict__['_older_kept'] = kept
    if all(any(x in ids for _, ids in kept.values()) for x in lost): return (), ''
    talks = _talks_of(live)
    for name, (_, ids) in kept.items():
        if ids - set(talks): talks = dict(_older_talks(store, name), **talks)
    for x, (key, says) in lost.items():
        messages = copy.deepcopy(local[key]['messages']) if key.startswith('chats:') else [dict(id=x, role='user', content='\n'.join('%s：%s' % y for y in says), createdAt=NOW())]
        talks[x] = dict(id=x, title=(sync_name(key, local[key])[:180] + '（被取代的版本）'), createdAt=NOW(), updatedAt=NOW(), messages=messages)
    bot = dict(live) if live else dict(id=OLDER_BOT, provider='', model='', enabledSkills=[], enabledMcp=[], allowCommands=True, webSearch=False, isAdmin=False, instructions='', persona='')
    if not live: hold_in(bot)
    chats = sorted(talks.values(), key=lambda c: str(c.get('createdAt'))); last = dict(chats[-1]); said = last.pop('messages')
    bot.update(name=bot.get('name') or '被舊版同步取代的內容', chats=chats[:-1] + [last], chatId=last['id'], messages=said)
    data = dict(store.data, bots=[b for b in store.data['bots'] if b['id'] != OLDER_BOT] + [bot], deletedBots=[b for b in store.data.get('deletedBots') or [] if b.get('id') != OLDER_BOT])
    name, failed = sync_backup(store, 'older', data, '%s用的是舊版 Zook，套用它的內容之前，這台 Mac 的「舊版同步前」備份' % sync_names(list(names.values())))
    if failed: return set(names), failed.replace('先不同步', '先不套用那台的內容')
    at = backup_path(store, name).stat(); kept[name] = (at.st_size, at.st_mtime_ns), set(talks)
    return (), ''
