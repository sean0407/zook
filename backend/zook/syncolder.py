# Taking something from a Mac whose Zook is from before 以這台為準: what that would take the place of here is kept in a 舊版同步前 backup first.
# Used by a round of syncing (sync.py). Loaded by backend/server.py into one shared namespace.
OLDER_BOT = 'zook-replaced'  # only in 舊版同步前 backups: a Bot whose conversations are what an older Zook's files took the place of
OLDER_UNREAD = 5  # this many of them that cannot be read, and no more are made: nothing is taken from an older Zook until the user has looked


def _says(key, value):
    """What an item says, piece by piece: when every piece is in the version that takes its place, nothing is lost. Every field of sync_clean the user can
    set is here; one that is empty says nothing. Each is written as JSON, so lists are told apart by
    their items and order, whatever is in them (_older_shown is for reading only). Of a conversation each message is a piece, so one that was
    only gone on with loses nothing."""
    kind = key.split(':')[0]
    named = dict(chats=(('標題', 'title'),), knowledge=(('標題', 'title'), ('內容', 'content'), ('標籤', 'tags'), ('屬於哪個 Bot', 'botId'), ('來源檔', 'source')), memories=(('記憶', 'content'), ('屬於哪個 Bot', 'botId')),
                 bots=(('名稱', 'name'), ('職稱', 'jobTitle'), ('指示', 'instructions'), ('個性', 'persona'), ('CLI', 'provider'), ('模型', 'model'), ('分組', 'section'), ('釘選', 'pinned'), ('顏色', 'color'), ('造型', 'shape')),
                 settings=(('自訂指示', 'rules'), ('分組', 'sections'), ('備用順序', 'order'), ('備用模型', 'models'))).get(kind, ())
    return (_words(value.get('messages') or []) if kind == 'chats' else []) + [(label, json.dumps(value.get(k), ensure_ascii=False, sort_keys=True)) for label, k in named if value.get(k)]


def _older_shown(says):
    """The same for the user to read: a heading for each field, and quotes round each item of a list."""
    quoted = lambda x: json.dumps(x, ensure_ascii=False)
    plain = lambda x: '、'.join(map(quoted, x)) if isinstance(x, list) else '、'.join('%s＝%s' % (quoted(k), quoted(v)) for k, v in sorted(x.items())) if isinstance(x, dict) else '是' if x is True else str(x)
    return '\n\n'.join('【%s】\n%s' % (label, plain(json.loads(value))) for label, value in says)


def _older_talks(store, name):
    """The conversations of OLDER_BOT in one backup, by id; None when it cannot be read or put back (now: a disk can be away), which is not the same as holding none."""
    try: data = backup_check(backup_read(backup_path(store, name)))
    except Exception: return None
    return _talks_of(next((b for b in data['bots'] if b['id'] == OLDER_BOT), None))


def _talks_of(bot): return {c['id']: dict(c, messages=chat_messages(bot, c['id'])) for c in list(ensure_chats(bot)) if chat_messages(bot, c['id'])} if bot else {}


def sync_older(store, others, local, skipped):
    """Lock held. A Zook from before 以這台為準 passes on what a Mac put back, but not that it was put back. So whatever such a file is about to take the
    place of here has to be in a 舊版同步前 backup first, told by what it says. Every such backup also carries what the earlier ones kept (OLDER_BOT), so
    trimming them loses none of it: only those whose own were all carried on are ever trimmed. One that cannot be read is tried again each time, stays, and does not
    count among those kept (BACKUP_KEEP), up to OLDER_UNREAD of them. They are read only when something here would be lost. Returns (the Macs to take nothing from this round, why)."""
    stamps, tombs, lost, names = sync_marks(store)['stamps'], sync_marks(store)['tombs'], {}, {}
    for device, items, _ in others:
        for key, entry in items.items() if isinstance(device, dict) and 'bases' not in device else ():
            mine = stamps.get(key)
            if not mine or key not in local or key in skipped or not _stamp_ok(entry) or (entry['t'], str(entry.get('h'))) <= max((mine[1], mine[0]), (tombs.get(key, -1), 'g')): continue
            value = sync_clean(key, entry.get('v'))
            if value is None or (key == 'settings:fallbacks' and not value['order'] and not _history(entry.get('p'))): continue
            says = _says(key, local[key])
            gone = set(says) - set(_says(key, value))
            if gone and all(len(x) == 2 for x in gone): says = [x for x in says if len(x) == 2]  # of a conversation only its name: not all its words again
            if gone: lost[_digest([key, says])[:16]] = key, says; names[device['id']] = device['name']
    if not lost: return (), ''
    known, kept, unread, live = store.__dict__.get('_older_kept') or {}, {}, [], store.find('bots', OLDER_BOT)
    for name in [x['name'] for x in backup_list(store) if x['kind'] == 'older']:  # newest first
        try: at = backup_path(store, name).stat(); at = (at.st_size, at.st_mtime_ns, at.st_ctime_ns)
        except (OSError, AttributeError): unread.append(name); continue
        held = known[name][1] if name in known and known[name][0] == at else _older_talks(store, name)
        if held is None: unread.append(name)
        else: kept[name] = at, set(held)
    store.__dict__['_older_kept'] = kept
    if all(any(x in ids for _, ids in kept.values()) for x in lost): return (), ''
    talks = _talks_of(live)
    for name, (_, ids) in list(kept.items()):
        if not ids - set(talks): continue
        more = _older_talks(store, name)
        if more is None: unread.append(name); kept.pop(name)
        else: talks = dict(more, **talks)
    if len(unread) >= OLDER_UNREAD:
        return set(names), '%s用的是舊版 Zook，套用它的內容之前要先存備份，但有 %d 份「舊版同步前」備份讀不到，先不套用那台的內容；會再試。請先把每台 Mac 的 Zook 更新到最新版，並確認放備份的磁碟或資料夾可以讀取。確定壞了的，可以到「設定 > 資料控管」刪掉；刪掉後，裡面被取代的內容就找不回來。' % (sync_names(list(names.values())), len(unread))
    for x, (key, says) in lost.items():
        name = (local[key].get('title') if key.startswith('chats:') else '') or sync_name(key, local[key])
        messages = copy.deepcopy(local[key]['messages']) if any(len(y) == 3 for y in says) else [dict(id=x, role='user', content=_older_shown(says), createdAt=NOW())]
        talks[x] = dict(id=x, title=next(t for t in (name + '（被取代的版本）', name) if len(t) <= 200 or t == name), createdAt=NOW(), updatedAt=NOW(), messages=messages)
    bot = dict(live) if live else dict(id=OLDER_BOT, provider='', model='', enabledSkills=[], enabledMcp=[], allowCommands=True, webSearch=False, isAdmin=False, instructions='', persona='')
    if not live: hold_in(bot)
    chats = sorted(talks.values(), key=lambda c: str(c.get('createdAt'))); last = dict(chats[-1]); said = last.pop('messages')
    bot.update(name=bot.get('name') or '被舊版同步取代的內容', chats=chats[:-1] + [last], chatId=last['id'], messages=said)
    data = dict(store.data, bots=[b for b in store.data['bots'] if b['id'] != OLDER_BOT] + [bot], deletedBots=[b for b in store.data.get('deletedBots') or [] if b.get('id') != OLDER_BOT])
    name, failed = sync_backup(store, 'older', data, '%s用的是舊版 Zook，套用它的內容之前，這台 Mac 的「舊版同步前」備份' % sync_names(list(names.values())), only=set(kept))
    if failed: return set(names), failed.replace('先不同步', '先不套用那台的內容')
    at = backup_path(store, name).stat(); kept[name] = (at.st_size, at.st_mtime_ns, at.st_ctime_ns), set(talks)
    return (), ''
