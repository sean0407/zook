# Keeping several Macs alike through a folder they all see (for example iCloud Drive).
# Each Mac writes one file of its own there and reads the others'. Newer wins, item by item.
# Synced: Bots (who they are), their conversations, knowledge, memories, the shared rules, the sidebar groups and the backup list in 設定 (#426).
# Never synced: passwords and keys, sign-ins, connectors, permissions and access (主動性, 存取範圍), schedules, group chats, files.
# Each Mac's schedules are only shown on the others, read only (schedview.py).
# Loaded by backend/server.py into one shared namespace.
SYNC_EVERY = 30
SYNC_UNSAVED = '同步設定沒能存檔，已暫停同步；會再試著存。'
SYNC_NOT_KEPT = '這台 Mac 的資料存不進磁碟（可能滿了），先不同步；會再試。'
SYNC_NO_BACKUP = '%s沒有存好：%s。先不同步；會再試。%s'
SYNC_NOT_READ = '同步資料夾裡有其他 Mac 的檔案讀不到（還在下載、損壞或太大）：%s。先不同步；會再試。'
SYNC_NOT_WHOLE = '「%s」的同步資料有不完整的項目：%s。先不同步；會再試。請把兩台 Mac 的 Zook 都更新到最新版；更新後還是這樣，可以停止同步，重新開啟時改選「兩邊合併」。'
SYNC_BROKE = '這次同步沒有完成，資料都還在；會再試。如果一直這樣，請把每台 Mac 的 Zook 都更新到最新版，再重新開啟 Zook。'
SYNC_BUSY = '有 Bot 正在回覆或準備中，等它結束就會開始同步。'
SYNC_TOO_BIG = '這台要同步的資料超過 100 MB，其他 Mac 讀不了，所以沒有送出。請刪掉不用的對話或知識，之後會自動再試。'
SYNC_BASES = 200  # how many times 以這台為準 was chosen are remembered: the newest, the same ones on every Mac
SYNC_ORIGINS = ('schedule', 'trigger', 'bot', 'script')  # where a memory came from when the user did not send that turn
SYNC_STAYS = ('who', 'options', 'missingFiles', 'asked')  # what a message has only on the Mac it was answered on
SYNC_FILE = re.compile(r'zook-sync-([0-9a-f]{16})\.json')
MAX_SYNC_FILE = 100 * 1024 * 1024
SYNC_BOT_TEXT = {'name': 100, 'color': 30, 'shape': 30, 'instructions': 10000, 'persona': 20000, 'provider': 20, 'model': 100, 'section': 100, 'jobTitle': 12}
SYNC_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')
SYNC_PROVIDERS = ('', 'auto', 'codex', 'claude', 'grok', 'antigravity', 'cursor', 'gemini')  # the same on every Mac; custom ones are not
SYNC_MESSAGE_TEXT = {'createdAt': 40, 'status': 20, 'note': 300, 'auto': 100, 'autoWhy': 300, 'effort': 20, 'author': 100}
SYNC_UNSENT = 2  # in a stamp, instead of True: made on this Mac and not in its file in the folder yet. Once it is there: when it was first sent
_sync_unwritten = set()
_sync_lock = threading.Lock()


def sync_state(store):
    state = store.data.setdefault('sync', {})
    if not SYNC_ID.fullmatch(str(state.get('deviceId') or '')) or len(state['deviceId']) != 16: state.update(deviceId=secrets.token_hex(8), home='')
    state.setdefault('deviceName', (socket.gethostname() or 'Mac').split('.')[0][:40])
    if not state.get('home'):  # #421: the folder this device id belongs to (data from before #421: the folder it is in now)
        state['home'] = str(store.dir)
        try: store.save()  # on disk at once: a copy made from now on is told, even before the first round
        except OSError: state['home'] = ''  # #446: a read-only or full disk: still unknown, so paused (sync_moved); tried again next time
    return state


def sync_elsewhere(store, state): return state.get('home') != str(store.dir)  # a copy, or a folder moved or put back somewhere else; unknown (an old backup): not known to be here


def sync_moved(store, state):
    """#421: syncing is on, but this data is not in the folder its device id belongs to. The id may be another Zook's own, so
    nothing is read from or written to the sync folder until the user switches it back on here (as a Mac of its own)."""
    return bool(state.get('folder')) and sync_elsewhere(store, state)


def sync_left_out(data):
    """The data as a backup or an export holds it: where and as which Mac this one syncs stays with this folder (#421), and no key typed into a connector or a custom CLI is in it (connkeys.py)."""
    return settings_shown({k: v for k, v in data.items() if k not in ('sync', 'syncLast')})


# What this Mac remembers about each item is kept beside the data, not in it: it is bookkeeping, and the window never needs it.
_marks = {}


def _marks_ok(marks): return isinstance(marks, dict) and all(isinstance(marks.get(k), dict) for k in ('stamps', 'tombs')) and all(isinstance(v, list) and len(v) == 4 and isinstance(v[3], list) for v in marks['stamps'].values())


def _marks_read(path):
    """What is on disk. 'next' is there only when Zook ended in the middle of a round (sync_keep, sync_resume)."""
    try: marks = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError): marks = None
    if not _marks_ok(marks): return dict(stamps={}, tombs={})
    if not _marks_ok(marks.get('next')): marks.pop('next', None)
    return marks


def sync_marks(store, reset=False):
    path = store.dir / 'sync-marks.json'
    if reset or str(path) not in _marks:
        _marks[str(path)] = dict(stamps={}, tombs={}) if reset else _marks_read(path)
        if reset: sync_marks_save(store)
    return _marks[str(path)]


def sync_marks_save(store, marks=None):
    path = store.dir / 'sync-marks.json'
    fd, temp = tempfile.mkstemp(prefix='.sync-marks-', dir=str(store.dir))
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(marks or _marks[str(path)], f)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp): os.unlink(temp)


def sync_last_keep(store, state):
    """Lock held. Called as syncing stops or this Mac joins again: which versions it had, so that joining the same folder can tell
    what changed here meanwhile. Kept in the data, not beside it, and left out of backups: data put back from a copy has none."""
    stamps = sync_marks(store)['stamps']
    if state.get('folder') and stamps: store.data['syncLast'] = dict(folder=_digest(state['folder']), items={k: _grown(k, v) for k, v in stamps.items()})


def _digest(value): return hashlib.sha256(utf8(json.dumps(value, sort_keys=True, ensure_ascii=False))).hexdigest()[:24]


def _grown(key, old):
    """The versions that one made after `old` grew from. The sections can be the same list again later (deleted, then made once more), so there
    it is also told which one it was: by when it was made."""
    return (old[3] + ([_digest(old[:2])] if key == 'settings:shared' else []) + [old[0]])[-20:]


def _busy_bots(store):
    return {j['botId'] for j in store.data['jobs'] if j['status'] == 'running'}


def sync_items(store, skipped=None, busy=None):
    """Lock held. Everything this Mac shares, as {key: value}. A Bot that is answering right now is left out until it is done.
    skipped is filled with what is here but not shared this time, so it is never taken for deleted: {key: its name when it is over
    a limit, '' when it only waits, None for a conversation with nothing in it}."""
    items, busy, skipped = {}, _busy_bots(store) if busy is None else busy, {} if skipped is None else skipped
    for bot in store.data['bots']:
        if bot['id'] in busy or bot.get('preparing'):  # #374: shared once its model is fixed (prepare.py)
            skipped.update({'bots:' + bot['id']: ''}, **{'chats:%s:%s' % (bot['id'], c['id']): '' for c in bot.get('chats') or []}); continue
        ensure_chats(bot)
        value = {k: bot.get(k) or '' for k in SYNC_BOT_TEXT}
        value.update(pinned=bool(bot.get('pinned')), createdAt=bot.get('createdAt') or '')
        if value['provider'] not in SYNC_PROVIDERS: value.update(provider='', model='')  # a model set up only on this Mac stays here
        elif bot.get('autoAssigned') or bot.get('syncedModel'): value['fixedModel'] = True  # matched by 自動配: never run on API billing, there either
        items['bots:' + bot['id']] = value
        for chat in bot['chats']:
            messages = bot['messages'] if chat['id'] == bot['chatId'] else chat.get('messages') or []
            key = 'chats:%s:%s' % (bot['id'], chat['id'])
            if not messages and chat.get('kind') != 'schedule': skipped[key] = None; continue  # an empty new conversation is not worth sending around
            items[key] = dict(title=chat.get('title') or '', kind=chat.get('kind') or '', createdAt=chat.get('createdAt') or '', updatedAt=chat.get('updatedAt') or '',
                              messages=[m for m in messages if m.get('status') != 'running'])
    for note in store.data['knowledge']:
        if not knowledge_usable(note): skipped['knowledge:' + note['id']] = ''; continue  # a file still being read (or one that failed) goes once its text is there; the file itself stays here
        items['knowledge:' + note['id']] = {k: note.get(k) for k in ('title', 'content', 'botId', 'tags', 'source', 'createdAt', 'updatedAt') if note.get(k) is not None}
    for memory in store.data.get('memories') or []:
        items['memories:' + memory['id']] = {k: memory.get(k) for k in ('content', 'botId', 'createdBy', 'createdAt', 'origin') if memory.get(k) is not None}
    settings = store.data['settings']
    items['settings:shared'] = dict(rules=settings.get('rules') or '', sections=list(settings.get('sections') or []))
    order = [p for p in settings.get('fallbacks') or [] if p in SYNC_PROVIDERS and p not in ('', AUTO)]  # #426: a CLI set up only on this Mac stays here
    models = settings.get('fallbackModels') if isinstance(settings.get('fallbackModels'), dict) else {}
    items['settings:fallbacks'] = dict(order=order, models={p: models[p] for p in order if clean_model(models.get(p))})
    # What is sent is what would be accepted: both sides then agree on every item, byte for byte.
    shared = {key: sync_clean(key, value) for key, value in items.items()}
    skipped.update({key: sync_name(key, items[key]) for key, value in shared.items() if value is None})
    return {key: value for key, value in shared.items() if value is not None}


def sync_name(key, value):
    """What an item is called in a line for the user."""
    kind = key.split(':')[0]
    name = {'settings:shared': '自訂指示與分組', 'settings:fallbacks': '備用模型'}.get(key) or str(value.get('name' if kind == 'bots' else 'title') or '')
    return ' '.join(name.split())[:40] or {'chats': '對話', 'memories': '記憶'}.get(kind, '未命名')


def sync_names(names): return '、'.join('「%s」' % n for n in names[:3]) + (' 等 %d 項' % len(names) if len(names) > 3 else '')


def _text(value, limit): return isinstance(value, str) and len(value) <= limit


def _sync_encodes(value):
    try: value.encode('utf-8'); return True
    except UnicodeEncodeError: return False


def sync_clean(key, value):
    """A value read from another Mac's file, reduced to what Zook accepts, or None. The folder is the user's, but the file is still only data."""
    parts = key.split(':')
    if not isinstance(value, dict) or any(not SYNC_ID.fullmatch(p) for p in parts[1:]): return None
    if parts[0] in ('bots', 'chats') and any(p != p.lower() for p in parts[1:]): return None  # ids name folders, and the Mac's disk ignores case
    if parts[0] == 'bots' and len(parts) == 2:
        if any(not _text(value.get(k, ''), limit) for k, limit in SYNC_BOT_TEXT.items()) or not str(value.get('name') or '').strip(): return None
        out = {k: value.get(k, '') for k in SYNC_BOT_TEXT}
        out.update(pinned=value.get('pinned') is True, createdAt=value.get('createdAt') if _text(value.get('createdAt'), 40) else '')
        if out['provider'] in REMOVED_PROVIDERS: out.update(provider='', model='')  # an older Mac still names it: the same change as here
        elif out['provider'] not in SYNC_PROVIDERS: out.update(provider='', model='')
        if value.get('fixedModel') is True and out['provider'] not in ('', AUTO): out['fixedModel'] = True
        return out
    if parts[0] == 'chats' and len(parts) == 3:
        messages = value.get('messages')
        if not isinstance(messages, list) or len(messages) > 5000 or not _text(value.get('title', ''), 200) or value.get('kind', '') not in ('', 'schedule', 'script'): return None
        kept = []
        for m in messages:
            if not isinstance(m, dict) or not isinstance(m.get('id'), str) or not SYNC_ID.fullmatch(m['id']) or m.get('role') not in ('user', 'assistant') or not _text(m.get('content'), 400000): return None
            if m.get('status') == 'running': continue
            one = dict(id=m['id'], role=m['role'], content=m['content'])
            for k, limit in SYNC_MESSAGE_TEXT.items():
                if k in m and m[k] is not None:
                    if not _text(m[k], limit): return None
                    one[k] = m[k]
            for k in ('plan', 'long', 'compacted'):
                if m.get(k) is True: one[k] = True
            date_check_copy(m, one)  # the reminder under a mismatched date: worked out again here, not copied (datecheck.py)
            if m.get('attachments'):
                files = m['attachments']
                if not isinstance(files, list) or len(files) > 20: return None
                one['attachments'] = []
                for a in files:
                    if not isinstance(a, dict) or not isinstance(a.get('id'), str) or not SYNC_ID.fullmatch(a['id']) or not _text(a.get('name'), 300) or not _text(a.get('kind', ''), 20): return None
                    size = a.get('size')
                    one['attachments'].append(dict(id=a['id'], name=a['name'], kind=a.get('kind', ''), size=size if type(size) is int and 0 <= size < 10 ** 12 else 0))
            kept.append(one)
        return dict(title=value.get('title', ''), kind=value.get('kind', ''), createdAt=str(value.get('createdAt') or '')[:40], updatedAt=str(value.get('updatedAt') or '')[:40], messages=kept)
    if parts[0] == 'knowledge' and len(parts) == 2:
        tags = value.get('tags', [])
        if not _text(value.get('title'), 300) or not _text(value.get('content'), 100000) or not _text(value.get('botId', ''), 100): return None
        if not isinstance(tags, list) or len(tags) > 30 or any(not _text(t, 100) for t in tags) or not _text(value.get('source', ''), 300): return None
        if value.get('source') and (re.search(r'[\x00-\x1f\x7f-\x9f/\\]', value['source']) or not _sync_encodes(value['source'])): return None  # only a plain file name
        out = dict(title=value['title'], content=value['content'], botId=value.get('botId', ''), tags=tags, createdAt=str(value.get('createdAt') or '')[:40], updatedAt=str(value.get('updatedAt') or '')[:40])
        if value.get('source'): out['source'] = value['source']  # only the name of the file it was read from, shown on its card
        return out
    if parts[0] == 'memories' and len(parts) == 2:
        if not _text(value.get('content'), 5000) or not _text(value.get('botId', ''), 100) or not _text(value.get('createdBy', ''), 100): return None
        out = dict(content=value['content'], botId=value.get('botId', ''), createdBy=value.get('createdBy', ''), createdAt=str(value.get('createdAt') or '')[:40])
        if value.get('origin') in SYNC_ORIGINS: out['origin'] = value['origin']
        return out
    if key == 'settings:shared':
        sections = value.get('sections', [])
        if not _text(value.get('rules', ''), 10000) or not isinstance(sections, list) or len(sections) > 200 or any(not _text(s, 100) for s in sections): return None
        return dict(rules=value.get('rules', ''), sections=sections)
    if key == 'settings:fallbacks':
        order, models = value.get('order'), value.get('models', {})
        if not isinstance(order, list) or len(order) > 10 or any(not isinstance(p, str) or p not in SYNC_PROVIDERS or p in ('', AUTO) for p in order) or len(set(order)) < len(order): return None
        if not isinstance(models, dict) or any(k not in order or not clean_model(v) for k, v in models.items()): return None
        return dict(order=order, models=dict(models))
    return None


def sync_drop_bot(store, bot):
    """Lock held. Remove a Bot for a deletion from another Mac or a 取代 join: its group seats go, its knowledge becomes shared.
    This Mac's schedules stay as they are (#414b): only this Mac changes them; one whose Bot is gone is paused here when it is due, with one notice (#440)."""
    for group in store.data['groups']:
        if bot['id'] in group['botIds']:
            was_host = group_host(store, group) == bot['id']
            group['botIds'].remove(bot['id'])
            if was_host: drop_group_host(store, group)
    for note in store.data['knowledge']:
        if note.get('botId') == bot['id']: note['botId'] = ''
    trash_bot(store, bot)  # a deletion that came from another Mac can be undone here too
    store.data['bots'].remove(bot)


def sync_put(store, key, value, gone=(), apart=False, copied=False):
    """Lock held. Write one accepted value into this Mac's data. Returns False when it cannot be applied yet.
    apart: it was made without knowing this Mac's version (joining, or both changed at the same time).
    copied: this Mac's version of the conversation was just kept as a copy of its own."""
    parts = key.split(':'); busy = _busy_bots(store)
    if parts[0] == 'bots':
        bot = store.find('bots', parts[1])
        if bot and bot['id'] in busy: return False
        if not bot:
            bot = dict(id=parts[1], messages=[], chats=[], chatId=None, enabledSkills=[], enabledMcp=[], allowCommands=True, webSearch=False)
            aside = next((b for b in store.data.get('deletedBots') or [] if b.get('id') == parts[1] and not b.get('recovered')), None)
            if aside:  # this Mac's own Bot, set aside here (a 取代 join): what this Mac allowed it comes back with it
                for k in LOCAL_GRANTS:
                    if k in aside: bot[k] = copy.deepcopy(aside[k])
                bot.update(provider=aside.get('provider') or '', model=aside.get('model') or '')  # another CLI from the folder loses the whole Mac below
                if bot.get('isAdmin') and any(b.get('isAdmin') for b in store.data['bots']): bot['isAdmin'] = False
            else: hold_in(bot)  # never set up on this Mac: its workspace and 謹慎 until the user changes it here, never the defaults in 設定
            store.data['bots'].append(bot)
            if store.data.get('deletedBots'): store.data['deletedBots'] = [b for b in store.data['deletedBots'] if b.get('id') != parts[1]]  # back from another Mac: it is no longer a Bot kept aside
        if not value['provider'] and bot.get('provider') and bot['provider'] not in SYNC_PROVIDERS: value = dict(value, provider=bot['provider'], model=bot.get('model') or '')  # this Mac's own model for it stays
        bot.setdefault('isAdmin', False)  # who the 管理員 is, is decided on each Mac, never by a file
        if value.get('provider') == AUTO and bot.get('provider') and bot['provider'] != AUTO: value = {k: v for k, v in value.items() if k not in ('provider', 'model')}  # an older Mac still on 自動選擇: this Mac's fixed model stays (#359)
        if 'provider' in value and value.get('provider') != bot.get('provider') and 'provider' in bot:
            limit_locally(bot, value.get('provider'))  # another Mac's choice never widens what this Mac allows
            for field in AUTO_MARKERS + AUTO_OLD_MARKS: bot.pop(field, None)  # no longer this Mac's own match
        value = {k: v for k, v in value.items() if k != 'gateFull'}
        fixed = value.pop('fixedModel', False) if isinstance(value, dict) else False
        if fixed: bot['syncedModel'] = True  # matched by 自動配 on another Mac: checked for API billing before it runs here
        elif 'provider' in value and value.get('provider') != bot.get('provider'): bot.pop('syncedModel', None)
        bot.update(value)
        if bot.get('provider') == AUTO: auto_fix_old(store, bot)  # new here and still on 自動選擇 there: a fixed model, never a pick
        if bot.get('section') and not bot.get('pinned') and bot['section'] not in store.data['settings'].get('sections', []): store.data['settings'].setdefault('sections', []).append(bot['section'])
        return True
    if parts[0] == 'chats':
        bot = store.find('bots', parts[1])
        if not bot or bot['id'] in busy: return False
        chats = bot.setdefault('chats', [])
        chat = next((c for c in chats if c['id'] == parts[2]), None)
        if not chat:
            chat = dict(id=parts[2], messages=[]); chats.append(chat)
        chat.update(title=value['title'], createdAt=value['createdAt'] or NOW(), updatedAt=value['updatedAt'] or NOW())
        if value['kind']: chat['kind'] = value['kind']
        had = (bot.get('messages') if bot.get('chatId') == chat['id'] else chat.get('messages')) or []; mine = {m.get('id'): m for m in had}
        words = lambda messages: [(m.get('id'), m.get('role'), m.get('content')) for m in messages]
        if words(had) != words(value['messages']): chat.pop('native', None)  # the CLI's own conversation does not have this: the next reply starts from what Zook saved
        for m in value['messages']:
            old = mine.get(m['id']) or {}
            if words([old]) == words([m]): m.update({k: old[k] for k in SYNC_STAYS if k in old})
            if old.get('versions'): m['versions'] = old['versions']
        if not copied: sync_answers_kept(store, bot, had, value['messages'])
        if bot.get('chatId') == chat['id']: bot['messages'] = value['messages']; chat.pop('messages', None)
        else: chat['messages'] = value['messages']
        if not any(c['id'] == bot.get('chatId') for c in chats):  # a Bot that just arrived opens on its newest conversation
            newest = max((c for c in chats if c.get('kind') != 'schedule'), key=lambda c: c.get('updatedAt') or '', default=None)
            if newest: bot['chatId'] = newest['id']; bot['messages'] = newest.pop('messages', None) or []
        return True
    if parts[0] in ('knowledge', 'memories'):
        if value.get('botId') and not store.find('bots', value['botId']):
            if 'bots:' + value['botId'] not in gone: return False  # its Bot has not arrived yet
            if parts[0] == 'knowledge': value = dict(value, botId='')  # as when it is deleted here; a memory stays that Bot's own, never everyone's
        items = store.data.setdefault(parts[0], [])
        found = next((x for x in items if x['id'] == parts[1]), None)
        if found: found.update(value)
        else: items.append(dict(value, id=parts[1]))
        return True
    if key == 'settings:fallbacks':  # #426: this Mac's own CLIs (custom ones) stay in its list, after the shared ones
        settings = store.data['settings']
        own = [p for p in settings.get('fallbacks') or [] if isinstance(p, str) and p not in SYNC_PROVIDERS and P.spec(store.data, p)]
        mine = settings.get('fallbackModels') if isinstance(settings.get('fallbackModels'), dict) else {}
        settings['fallbacks'] = value['order'] + own  # never cut short: a list of 10 there would drop this Mac's own
        models = dict(value['models'], **{p: mine[p] for p in own if clean_model(mine.get(p))})  # both already checked: none is cut off
        if models: settings['fallbackModels'] = models
        else: settings.pop('fallbackModels', None)
        return True
    if key == 'settings:shared':
        settings = store.data['settings']
        settings['rules'] = value['rules']
        used = {b.get('section') for b in store.data['bots'] if not b.get('pinned')}  # a section deleted there goes here too, unless a Bot here is in it; one it never knew of was not deleted
        settings['sections'] = list(dict.fromkeys(value['sections'] + [s for s in settings.get('sections') or [] if apart or s in used]))
        return True
    return False


def sync_answers_kept(store, bot, had, now):
    """Lock held. The last question was answered again on another Mac: what was here for it becomes the earlier versions of the new answer
    (redonote.py), as when it is answered again here with another model. Only on this Mac: versions are never sent."""
    at = next((i for i, (a, b) in enumerate(zip(had, now)) if a.get('id') != b.get('id')), None)
    ids = {m.get('id') for m in now}
    if at is None or any(m.get('id') in ids and not m.get('interjected') for m in had[at:]) or now[at]['role'] != 'user': return  # what was added midway goes with the new answer (carry.py)
    reply = next((m for m in now[at:] if m['role'] == 'assistant'), None)
    if reply is None: return
    redo_versions(store, bot, had[at:], now[at]['content'], reply, '', '')
    reply.pop('who', None)  # which model answered there is not known here


def sync_remove(store, key):
    """Lock held. Apply a deletion made on another Mac. Returns False when it has to wait."""
    parts = key.split(':'); busy = _busy_bots(store)
    if parts[0] == 'bots':
        bot = store.find('bots', parts[1])
        if not bot: return True
        if bot['id'] in busy or any(g['status'] == 'running' and bot['id'] in g['botIds'] for g in store.data['groups']): return False
        sync_drop_bot(store, bot); return True
    if parts[0] == 'chats':
        bot = store.find('bots', parts[1])
        if not bot: return True
        if bot['id'] in busy: return False
        queue_forget_chat(bot, parts[2])
        if bot.get('chatId') == parts[2]: bot['messages'] = []
        bot['chats'] = [c for c in bot.get('chats') or [] if c['id'] != parts[2]]
        if not any(c['id'] == bot.get('chatId') for c in bot['chats']):
            rest = [c for c in bot['chats'] if c.get('kind') != 'schedule']
            if rest: bot['chatId'] = rest[-1]['id']; bot['messages'] = rest[-1].pop('messages', None) or []
            else: bot['messages'] = []; ensure_chats(bot)
        return True
    if parts[0] in ('knowledge', 'memories'):
        store.data[parts[0]] = [x for x in store.data.get(parts[0]) or [] if x['id'] != parts[1]]
        if parts[0] == 'knowledge': knowledge_drop_file(store, parts[1])  # its uploaded file goes too (knowledge.py)
        return True
    return True


def sync_read_others(folder, own, mine=False):
    """Other Macs' files: [(device, items, tombs)]. A file that is too big or broken is skipped, never trusted halfway.
    mine: this Mac's own file instead."""
    out = []
    try: names = sorted(os.listdir(folder))
    except OSError: raise RuntimeError('找不到同步資料夾。')
    for name in names:
        match = SYNC_FILE.fullmatch(name)
        if not match or (match.group(1) == own) != mine: continue
        path = os.path.join(folder, name)
        try:
            if os.path.islink(path) or os.path.getsize(path) > MAX_SYNC_FILE: continue
            with open(path, encoding='utf-8') as f: text = f.read()
            data = json.loads(text)
        except (OSError, ValueError, RecursionError, MemoryError): continue
        if not isinstance(data, dict) or data.get('format') != 1 or not isinstance(data.get('items'), dict) or not isinstance(data.get('tombs', {}), dict): continue
        if _HALF_JSON.search(text): data['items'] = whole_text(data['items'])  # half an emoji from an older Zook would stop every round here
        device = data.get('device') if isinstance(data.get('device'), dict) else {}
        name, at = str(device.get('name') or 'Mac')[:40], str(data.get('at') or '')[:40]
        out.append((dict(id=match.group(1), name=name if _sync_encodes(name) else 'Mac', at=at if _sync_encodes(at) else '', schedules=seen_clean(data.get('schedules'))), data['items'], data.get('tombs') or {}))
        if isinstance(data.get('bases'), list): out[-1][0]['bases'] = sync_bases(data['bases'])  # every time a Mac joined as 以這台為準 (sync_mine); a Zook from before that writes no list at all (sync_older)
    return out


def sync_sent(folder, own):
    """What this Mac last sent, as its own file in the folder has it: (when, {key: (digest, time)}). A file that cannot be read has sent nothing."""
    try: when = os.path.getmtime(os.path.join(folder, 'zook-sync-%s.json' % own))
    except OSError: return 0, {}
    return when, {k: (e.get('h'), e.get('t')) for _, items, _ in sync_read_others(folder, own, True) for k, e in items.items() if isinstance(e, dict)}


def sync_unseen(stamp, when):
    """Whether a deletion made at `when` cannot have known this Mac's version: not sent by then. One made just after the version itself (sync_note)
    is of that very version, seen, however late it was sent."""
    return stamp[2] == SYNC_UNSENT or not isinstance(stamp[2], bool) and stamp[1] + 0.005 < when < stamp[2]


def _stamp_ok(entry): return isinstance(entry, dict) and isinstance(entry.get('t'), (int, float)) and not isinstance(entry.get('t'), bool) and 0 < entry['t'] < time.time() + 86400


def _history(value): return [x for x in value if isinstance(x, str) and re.fullmatch(r'[0-9a-f]{24}', x)][-20:] if isinstance(value, list) else []


def _spare_starter(store, key, value, used):
    """#465: another Mac's untouched starter Bot (管理員, 研究助手, 工程師) is not taken in while this Mac has a Bot of that name.
    Only passed over here: nothing is deleted or marked gone on any Mac, and this Mac's own Bot keeps its id and what it is allowed. At worst both stay."""
    if key.count(':') != 1 or key.split(':')[1] in used or store.find('bots', key.split(':')[1]): return False
    seed = next((b for b in seeds()['bots'] if b['name'] == value['name']), None)  # every field that travels still as it started; a model, name or look changed there is theirs
    if not seed or value['pinned'] or value.get('fixedModel') or any(value[k] != (seed.get(k) or '') for k in SYNC_BOT_TEXT): return False
    return any(b.get('name') == value['name'] for b in store.data['bots'])


def _too_new(entry): return isinstance(entry, dict) and isinstance(entry.get('t'), (int, float)) and not isinstance(entry.get('t'), bool) and entry['t'] >= time.time() + 86400


def _owner(key): return 'bots:' + key.split(':')[1] if key.startswith(('bots:', 'chats:')) else ''  # the Bot an item goes with


def sync_resume(store):
    """Lock held. Zook ended in the middle of a round: what that round did reach the disk with keeps the version and time it had there,
    never taken for a change made here just now. The rest is simply done again. Written down before anything else, so a next round cut short
    as well still knows it. Raises OSError when it cannot be."""
    marks = sync_marks(store); then, stamps, tombs, skipped = marks.get('next'), marks['stamps'], marks['tombs'], {}
    if not then: return
    local = sync_items(store, skipped, ())
    for key, value in local.items():
        if key in then['stamps'] and then['stamps'][key][0] == _digest(value): stamps[key] = then['stamps'][key]; tombs.pop(key, None)
    for key in [k for k in stamps if k in then['tombs'] and k not in then['stamps'] and k not in local and k not in skipped]: stamps.pop(key); tombs[key] = then['tombs'][key]
    sync_marks_save(store, dict(stamps=stamps, tombs=tombs)); marks.pop('next')


def sync_note(store, joining, skipped, now):
    """Lock held. Note what changed on this Mac since the last round, and when. Returns what it shares (sync_items)."""
    marks = sync_marks(store); stamps, tombs = marks['stamps'], marks['tombs']
    local = sync_items(store, skipped); busy = _busy_bots(store)
    waiting = lambda key: key.split(':')[0] in ('bots', 'chats') and key.split(':')[1] in busy
    for key, value in local.items():
        digest, old = _digest(value), stamps.get(key)
        if old and old[0] != digest and 'origin' in value and old[0] == _digest({k: v for k, v in value.items() if k != 'origin'}):
            stamps[key] = [digest, old[1] and old[1] + 0.001, False, _grown(key, old)]; continue  # a memory from before origin was sent: not a change made now, so a deletion elsewhere still wins
        if not old or old[0] != digest:
            # A new item on a Mac just updated (#426) counts as joining: the other Macs' list wins. Never earlier than the version it replaces, even if that one came from a Mac whose clock runs ahead.
            stamps[key] = [digest, 0 if joining or (not old and key == 'settings:fallbacks') else max(now, old[1] + 0.001 if old else 0), False if joining else SYNC_UNSENT, _grown(key, old) if old else []]; tombs.pop(key, None)
    for key in [k for k, name in skipped.items() if name is None]:  # nothing deletes a conversation by emptying it: its file was lost, and another Mac's version may come back
        stamps.pop(key, None); del skipped[key]
    gone = {k for k in stamps if k not in local and k not in skipped and not waiting(k)}
    whole = {}  # a deleted Bot and its conversations carry one and the same time: that tells them from a conversation deleted by itself
    for key in gone:
        if _owner(key) in gone: whole[_owner(key)] = max(whole.get(_owner(key), now), stamps[key][1] + 0.001)
    for key in gone:
        # Anything else is gone only as it was here: what another Mac wrote in it after that, and this Mac had not seen, is newer than the deletion and stays.
        at = stamps.pop(key)[1] + 0.002; tombs[key] = whole.get(_owner(key), at)
    return local


def sync_rejoin(store, folder, local, others, now):
    """Lock held. First round after joining the folder this Mac synced with before: what the others have not changed since stays as it is
    here now. Returns the names of what both changed: there the folder's version is taken, as on any first round."""
    last, stamps, both = store.data.get('syncLast'), sync_marks(store)['stamps'], []
    if not isinstance(last, dict) or last.get('folder') != _digest(folder) or not isinstance(last.get('items'), dict): return both
    for key, value in local.items():
        seen = _history(last['items'].get(key))
        found = max((items[key] for _, items, _ in others if _stamp_ok(items.get(key))), key=lambda e: e['t'], default=None)
        theirs = sync_clean(key, found.get('v')) if seen and found else None
        if theirs is None: continue
        mine, digest = stamps[key][0], _digest(theirs)
        if digest == mine:
            if key.startswith('chats:'): stamps[key][2] = True  # may well have been written here: if another Mac wrote in it meanwhile, this Mac keeps a copy
            continue
        if digest == seen[-1] or (digest in seen and seen[-1] not in _history(found.get('p'))): stamps[key] = [mine, max(now, found['t'] + 0.001), SYNC_UNSENT, seen if mine != seen[-1] else seen[:-1]]
        elif mine != seen[-1] and not key.startswith('chats:'): both.append(sync_name(key, value))  # a conversation keeps a copy of its own
    return both


def sync_unread(folder, own, others):
    """Which other Macs' files are in the folder but were not read: damaged, too big, or not downloaded yet (iCloud leaves .name.icloud)."""
    found = (re.fullmatch(r'\.?(zook-sync-[0-9a-f]{16}\.json)(?:\.icloud)?', name) for name in os.listdir(folder))
    return {SYNC_FILE.fullmatch(m.group(1)).group(1) for m in found if m} - {own} - {d['id'] for d, _, _ in others}


def sync_bases(names):
    """The newest rounds of 以這台為準, by when they were (12 digits) and their own id. Every Mac keeps the same ones, whatever it reads first."""
    most = int((time.time() + 86400) * 1000)
    return sorted({x for x in names if isinstance(x, str) and re.fullmatch(r'[0-9a-f]{28}', x) and int(x[:12], 16) < most})[-SYNC_BASES:]


class _DataCopy:
    """A copy of the data that sync_put can write into."""
    def __init__(self, data): self.data = data
    def find(self, kind, item_id): return next((x for x in self.data.get(kind) or [] if x['id'] == item_id), None)


def _backup_whole(store, name):
    """Whether a backup is still there and can be put back."""
    try: path = backup_path(store, name); return bool(path and not backup_too_big(path) and backup_check(backup_read(path)))
    except Exception: return False  # whatever a damaged file raises


def sync_backup(store, kind, data, what, label=''):
    """Lock held. A backup made before syncing takes the place of something: written, then read back at once as a restore would. Returns (its name, '')
    or ('', what to tell the user: which backup, why, and what to do). One that cannot be put back does not stay, and only one that can lets older ones go."""
    try: name = backup_write(store, kind, data, label, trim=False)
    except BackupTooBig: return '', SYNC_NO_BACKUP % (what, '資料太大，超過一份備份的上限', dict(sync='請刪掉那台和這台不用的對話或知識。', older='請把那台的 Zook 更新到最新版，或到「設定 > 資料控管」刪掉不用的「舊版同步前」備份。').get(kind, '請刪掉這台不用的對話或知識。'))
    except OSError as exc:
        full = exc.errno in (errno.ENOSPC, errno.EDQUOT)
        return '', SYNC_NO_BACKUP % (what, '這台 Mac 的磁碟滿了' if full else '寫不進這台 Mac 的備份資料夾', '請清出一些空間。' if full else '請到「設定 > 資料控管」確認備份位置還在、可以寫入。')
    if _backup_whole(store, name): backup_trim(store, kind, (name,)); return name, ''
    path = backup_path(store, name)
    try:
        if path: path.unlink()
    except OSError: pass
    return '', SYNC_NO_BACKUP % (what, '存好後讀回來檢查，不能用來還原', '請把每台 Mac 的 Zook 都更新到最新版；還是這樣，可以停止同步，重新開啟時改選「兩邊合併」。')


def sync_keep_others(store, state, others, unread):
    """Lock held. Before 以這台為準 takes the place of anything: what each other Mac has in the folder is kept here as a 同步前 backup of its own (this Mac's
    data with that Mac's items over it), so whatever goes wrong later can be put back. All of it, or none counts. Which ones this round made is remembered:
    a round done again makes only those that are missing or that a Mac changed since. Until the round is saved the first and the newest of each Mac stay
    (batch: {Mac: [of which items, newest, first]}), however often it is tried.
    Returns '' or why it could not; then nothing is done."""
    if unread: return SYNC_NOT_READ % '、'.join('zook-sync-%s.json' % x for x in sorted(unread)[:3])
    before = _digest([state.get('batch'), state.get('own')])
    batch = state['batch'] = {k: v if _backup_whole(store, v[1]) else ['', '', v[2]] for k, v in (state.get('batch') or {}).items()}  # looked at before any is written: a new one may get the name of one that is gone
    def seen_as(items):
        view, bad = _DataCopy(copy.deepcopy(dict(store.data, jobs=[]))), []
        for key in sorted(items, key=lambda k: (not k.startswith('bots:'), k)):  # Bots before what belongs to them
            entry = items[key] if isinstance(items[key], dict) else {}; value = sync_clean(key, entry.get('v')) if len(key) <= 200 and type(entry.get('t')) in (int, float) else None
            if value and value.get('provider') == AUTO: value.update(provider='', model='')
            if value is None or not sync_put(view, key, value, {'bots:' + str(value.get('botId'))}, copied=True): bad.append(sync_name(key, entry['v'] if isinstance(entry.get('v'), dict) else {}))
        return view.data, bad
    due = [(device, items, _digest(items)) for device, items, _ in others]; due = [x for x in due if (batch.get(x[0]['id']) or [''])[0] != x[2]]
    for device, items, _ in due:  # every Mac's looked at before one is written: one that stays broken does not make another backup of the rest at each try
        bad = seen_as(items)[1]
        if bad: return SYNC_NOT_WHOLE % (device['name'], sync_names(bad))
    failed = ''
    if not _backup_whole(store, state.get('own')):
        name, failed = sync_backup(store, 'safety', store.data, '這台 Mac 的「還原前」備份')
        if name: state['own'] = name
    for device, items, mark in due if not failed else ():
        name, failed = sync_backup(store, 'sync', seen_as(items)[0], '「%s」的「同步前」備份' % device['name'], ' '.join(device['name'].split())[:LABEL_MAX])
        if failed: break
        _, last, first = batch.get(device['id']) or ['', '', '']; first = first if first and backup_path(store, first) else name; batch[device['id']] = [mark, name, first]
        old = backup_path(store, last) if last not in (first, name) else None
        try:
            if old: old.unlink()  # between the first and this one, which was read back
        except OSError: pass
    try:
        if _digest([batch, state.get('own')]) != before: store.save()
    except OSError: return failed or SYNC_NOT_KEPT
    return failed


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


SYNC_WHOLE = ('bots', 'groups', 'knowledge', 'memories', 'deletedBots', 'settings', 'syncLast')  # what a round can change
SYNC_ASKED = ('mine', 'restored', 'before', 'own', 'batch', 'copies')  # what is remembered from a restore until 以這台為準 is done, or another way to join is chosen


def _words(messages): return [(m.get('id'), m.get('role'), m.get('content')) for m in messages]


def sync_mine(store, local, others, skipped, now, part):
    """Lock held. First round after 以這台為準 (offered once a backup was put back): what is on both sides stays as it is here and is made newer than
    every other Mac's version and deletion; what only the others have comes in as on any round, what they deleted does not. Every version of a conversation
    with something this one does not have is kept beside it, unless it was deleted since. Done again from the start when the round was not saved: a copy is
    known by its id, and filled when its words were not (sync_beside). part: under 0.02 seconds, from this
    round's own id, so two Macs put back at once never give one item the same time: the same one wins everywhere. Returns how many copies."""
    stamps, tombs, copied, talks = sync_marks(store)['stamps'], sync_marks(store)['tombs'], 0, {}
    for key, when in [x for _, _, gone in others for x in gone.items()]:
        if len(key) <= 200 and key not in local and key not in skipped and _stamp_ok(dict(t=when)): tombs[key] = max(tombs.get(key, 0), when)
    for key, value in list(local.items()):
        old = stamps[key]
        if old[1] and old[2] is False: continue  # came from another Mac in the round that was not saved
        if key == 'settings:fallbacks' and not value['order']: continue  # an empty list says nothing, as on any first round
        gone = max((g[key] for _, _, g in others if _stamp_ok(dict(t=g.get(key)))), default=0)
        found = sorted(((e, sync_clean(key, e.get('v'))) for e in (items.get(key) for _, items, _ in others) if _stamp_ok(e)), key=lambda x: -x[0]['t'])  # newest first
        if key == 'settings:shared' and found and found[0][1]:  # nor do empty rules; the sections of both are kept
            merged = dict(rules=value['rules'] or found[0][1]['rules'], sections=list(dict.fromkeys(value['sections'] + found[0][1]['sections'])))
            if sync_clean(key, merged): local[key] = value = merged; store.data['settings'].update(copy.deepcopy(merged))
        digest, seen, owner = _digest(value), [], _owner(key)
        if key.startswith('chats:') and owner not in talks:  # what is said in this Bot's conversations, here and in those about to come from another Mac: no copy of what is there already
            coming = [(k, sync_clean(k, e['v'])) for _, items, _ in others for k, e in items.items() if k.startswith('chats:') and _owner(k) == owner and k not in local and _stamp_ok(e) and e['t'] > tombs.get(k, -1)]
            talks[owner] = [set(_words(v.get('messages') or [])) for k, v in list(local.items()) + coming if v and k.startswith('chats:') and _owner(k) == owner]
        kept = talks.get(owner)
        for entry, theirs in found:
            if key.startswith('chats:') and theirs and entry['t'] > gone and not any(set(_words(theirs['messages'])) <= k for k in kept):
                kept.append(set(_words(theirs['messages']))); copied += 1; sync_beside(store, others, key, theirs)
        for entry, theirs in reversed(found): seen += _grown(key, [_digest(theirs), entry['t'], False, _history(entry.get('p'))]) if theirs else []
        seen = [x for i, x in enumerate(seen) if x != digest and x not in seen[i + 1:]][-20:]  # the others see that it grew from theirs, and make no copy of their own
        if found and all(theirs and _digest(theirs) == digest for _, theirs in found) and gone <= found[0][0]['t']:
            stamps[key] = [digest, found[0][0]['t'], key.startswith('chats:'), _history(found[0][0].get('p'))]; continue
        stamps[key] = [digest, max(now, gone + 0.002, found[0][0]['t'] + 0.001 if found else 0) + part, SYNC_UNSENT, seen if found else old[3]]
    return copied


def sync_beside(store, others, key, theirs):
    """Another Mac's version of a conversation, kept as one of its own under an id made from its words. One already there that says something else was
    written in since and stays as it is, here or on another Mac: this version then gets the next id. Only a copy this same unfinished round made is
    filled, when part of its words did not reach the disk and there is nothing else in it."""
    bot, words, made = store.find('bots', key.split(':')[1]), _words(theirs['messages']), sync_state(store).setdefault('copies', [])
    for n in range(1000):
        extra = _digest([key, words] + ([n] if n else []))[:16]; chat = next((c for c in bot['chats'] if c['id'] == extra), None); had = _words(chat_messages(bot, extra) or []) if chat else []
        if chat and set(words) <= set(had): return
        if chat and not (extra in made and set(had) <= set(words)) or not chat and any('chats:%s:%s' % (bot['id'], extra) in items for _, items, _ in others): continue
        if extra not in made: made.append(extra)
        if not chat: bot['chats'].append(dict(id=extra, title=((theirs['title'] or '對話') + '（另一台 Mac 的版本）')[:200], createdAt=NOW(), updatedAt=NOW(), messages=theirs['messages']))
        elif bot.get('chatId') == extra: bot['messages'] = theirs['messages']
        else: chat['messages'] = theirs['messages']
        return


def sync_bring_back(store, kept, tombs, local, when):
    """Lock held. A Bot deleted here is back, because another Mac still has it (not after 取代: there only what the folder has counts). The conversations deleted together with it
    (at that same time, or never shared) come back from 最近刪除 too; one that was deleted by itself does not."""
    kept = copy.deepcopy(kept); ensure_chats(kept); bot, stamps = store.find('bots', kept['id']), sync_marks(store)['stamps']
    for chat in kept['chats']:
        if tombs.get('chats:%s:%s' % (bot['id'], chat['id']), when) != when: continue
        if chat['id'] == kept['chatId']: bot['chatId'], bot['messages'] = chat['id'], kept.get('messages') or []
        bot['chats'].append(chat)
    if bot['chats'] and not bot.get('chatId'): bot['chatId'], bot['messages'] = bot['chats'][-1]['id'], bot['chats'][-1].pop('messages', None) or []
    for key, value in sync_items(store).items():
        if key.startswith('chats:%s:' % bot['id']): local[key] = value; stamps[key] = [_digest(value), when and when + 0.001, SYNC_UNSENT, []]; tombs.pop(key, None)


def sync_keep(store, state, folder, error='', undo=None, first=False):
    """Lock held. Save the data first and only then what is remembered of this round: a round cut short is done again, and nothing
    that is not on disk is ever taken for deleted here. Returns '' or why it could not; then nothing is sent, and the next round tries again.
    Before the data, what will be remembered is put beside what was: a round that ends in between can be told from a change made here (sync_resume).
    undo: conversations taken in this round, as they were. One whose file cannot be written goes back to that, so its old file is never taken for a newer version.
    first: the round 以這台為準 asked for (sync_mine) is done; that is forgotten in the very save that holds its result."""
    asked, stamps = {k: state[k] for k in SYNC_ASKED if first and k in state}, sync_marks(store)['stamps']; store._sync_unsaved, saved = True, False; state['lastError'] = error
    try:
        was = _marks_read(store.dir / 'sync-marks.json'); sync_marks_save(store, dict(stamps=was['stamps'], tombs=was['tombs'], next=sync_marks(store)))
        store._chat_swept = -CHAT_SWEEP_EVERY; store.save_chats()  # another Mac's changes can be in any conversation: look at all of them now, also in the first minute (the clock starts at 0 with the program)
        failed = {rel for rel in store._chat_failed if not rel.startswith('group.')}
        for key, (bot, chat, messages, stamp, extra) in (undo or {}).items():
            if '%s/%s.json' % (_chat_name(bot['id']), _chat_name(chat['id'])) not in failed: continue
            bot['chats'] = [c for c in bot['chats'] if c['id'] != extra]
            now = next(c for c in bot['chats'] if c['id'] == chat['id']); now.clear(); now.update(chat)
            if bot['chatId'] == chat['id']: bot['messages'] = messages
            else: now['messages'] = messages
            if stamp: stamps[key] = [stamp[0], stamp[1], stamp[2] or not stamp[1], stamp[3]]  # from a first round (0): what was written here still gets its copy next time
            else: stamps.pop(key, None)
        for k in asked if not failed else (): state.pop(k)
        store.save(); saved = not failed  # from here on it is only finished, never done again
        if failed: raise OSError('a conversation could not be written')
        sync_marks_save(store)
    except OSError:
        if not saved: state.update(asked)
        _sync_unwritten.add(folder); state['lastError'] = SYNC_NOT_KEPT
        return SYNC_NOT_KEPT
    store._sync_unsaved = False
    return ''


def sync_pass(app):
    """One round: note what changed here, take what is newer elsewhere, then write this Mac's file. Returns what happened.

    For every item this Mac remembers [digest, when it changed, whether this Mac made that version, the versions it grew from].
    A conversation both Macs wrote in is found by that last list: the newer one wins and the older one is kept as a copy."""
    store = app.store
    with _sync_lock:
        with store.lock:
            state = sync_state(store); folder = state.get('folder')
            if not folder or sync_moved(store, state): return dict(on=False)
            own = state['deviceId']
            try: sync_resume(store); failed = sync_keep(store, state, folder) if store.__dict__.get('_sync_unsaved') else ''  # a round that was cut short or not saved is finished first
            except OSError: _sync_unwritten.add(folder); state['lastError'] = failed = SYNC_NOT_KEPT
            if failed: return dict(on=True, error=failed)
            unsent = any(s[2] == SYNC_UNSENT for s in sync_marks(store)['stamps'].values())
        try:
            if not os.path.isdir(folder): raise RuntimeError('找不到同步資料夾。')
            others = sync_read_others(folder, own); seen_take(store, others)  # the others' schedules, to show only (schedview.py)
            sent_at, sent = sync_sent(folder, own) if unsent else (0, {})
            unread = sync_unread(folder, own, others) if state.get('mine') else ()
        except RuntimeError as exc:
            with store.lock:
                if sync_state(store) is not state or state.get('folder') != folder: return dict(on=False)
                marks = sync_marks(store); before = _digest([marks['stamps'], marks['tombs']])
                if marks['stamps']: sync_note(store, False, {}, time.time())  # what changed here has the time it changed, not the time the folder is back
                changed = _digest([marks['stamps'], marks['tombs']]) != before
                if changed: _sync_unwritten.add(folder)
                failed = sync_keep(store, state, folder, str(exc)) if changed or store.__dict__.get('_sync_unsaved') or state.get('lastError') != str(exc) else ''
            return dict(on=True, error=failed or str(exc))
        now, took, conflicts, undo = time.time(), 0, 0, {}
        with store.lock:
            if sync_state(store) is not state or state.get('folder') != folder or state['deviceId'] != own: return dict(on=False)  # switched off, moved, joined again or put back from a backup meanwhile
            marks = sync_marks(store); stamps, tombs = marks['stamps'], marks['tombs']
            before = _digest([stamps, tombs]); held = held_marks(store)
            for k, s in stamps.items():
                if s[2] == SYNC_UNSENT and sent.get(k) == (s[0], s[1]): s[2] = sent_at  # Zook ended right after sending it
            mine_wins = bool(state.get('mine')); failed = ''
            if mine_wins:  # all at once or not at all: a Bot left out now would lose to the others' versions later
                waits = backup_busy(store) or any(b.get('preparing') for b in store.data['bots']) or any(k.get('status') == 'processing' for k in store.data['knowledge'])
                failed = SYNC_BUSY if waits else sync_keep_others(store, state, others, unread)
            if failed: state['lastError'] = failed; return dict(on=True, error=failed)
            joining = mine_wins or not stamps  # first round on this Mac: where both sides have the same item, the folder's version is taken
            used = {k.split(':')[1] for _, items, _ in others for k in items if isinstance(k, str) and k.startswith('chats:')} | {e['v']['botId'] for _, items, _ in others for e in items.values() if isinstance(e, dict) and isinstance(e.get('v'), dict) and isinstance(e['v'].get('botId'), str)}  # #465: Bots in use on some Mac
            # 1. What changed on this Mac since the last round.
            skipped = {}; local = sync_note(store, joining, skipped, now); busy = _busy_bots(store)
            if mine_wins: whole = [{k: copy.deepcopy(store.data.get(k)) for k in SYNC_WHOLE}, copy.deepcopy([stamps, tombs]), list(state.get('bases') or [])]
            known = sync_bases(state.get('bases') or []); bases = sync_bases(known + [b for d, _, _ in others if isinstance(d, dict) for b in d.get('bases') or []])
            based = [b for b in bases if b not in known]
            if based and not joining:  # another Mac was put back and counts as 以這台為準: what is here goes to 還原前 first (joining has just done that)
                failed = sync_backup(store, 'safety', store.data, '有一台 Mac 還原了備份，要以它的內容為準，但這台 Mac 的「還原前」備份')[1]
                if failed: _sync_unwritten.add(folder); state['lastError'] = failed; return dict(on=True, error=failed)
            later, why = sync_older(store, others, local, skipped) if not based and not joining else ((), '')
            if mine_wins and not any(b.endswith(state['mine']) for b in bases): bases = sync_bases(bases + ['%012x%s' % (max([int(now * 1000)] + [int(b[:12], 16) + 1 for b in bases[-1:]]), state['mine'])])  # later than all it knows: never one of those forgotten
            if bases: state['bases'] = bases
            differ = sync_mine(store, local, others, skipped, now, int(state['mine'][:8], 16) / 2 ** 32 * 0.02) if mine_wins else 0
            both = sync_rejoin(store, folder, local, others, now) if joining and not mine_wins else []
            joining = joining and not mine_wins  # every version here is dated now, so the rest is a round like any other
            if not joining: store.data.pop('syncLast', None)
            # 2. What is newer on the other Macs.
            apart = joining
            for device, items, gone in others:
                if later and device['id'] in later: continue
                for key, when in sorted(({} if joining else gone).items(), key=lambda x: not str(x[0]).startswith('bots:')):  # a Mac that is joining keeps what it has; a Bot goes with its conversations still in it
                    if not isinstance(key, str) or len(key) > 200 or not isinstance(when, (int, float)) or isinstance(when, bool) or not 0 < when < now + 86400: continue
                    if key in stamps:
                        owner = _owner(key)
                        if when <= stamps[key][1] or (key in skipped and key != owner): continue
                        if key != owner and owner in stamps and gone.get(owner) == when:  # deleted with its Bot, which is still here
                            if stamps[owner][1] >= when: stamps[key][1] = max(now, when + 0.002)  # changed here later, so it stays: with its conversations
                            continue
                        if sync_unseen(stamps[key], when): stamps[key][1] = max(now, when + 0.002); continue  # written here and not sent by then (the folder was away): nobody who deleted it had seen that, so it stays
                        if not sync_remove(store, key): continue
                        stamps.pop(key); took += 1
                        for k in [k for k in stamps if _owner(k) == key]: stamps.pop(k); tombs[k] = when  # what was written here since went to 最近刪除 with its Bot, at the same time
                    tombs[key] = max(tombs.get(key, 0), when)
                for key in sorted((k for k in items if isinstance(k, str) and len(k) <= 200), key=lambda k: (not k.startswith('bots:'), k)):  # Bots before their conversations
                    entry = items[key]
                    if not _stamp_ok(entry) or key in skipped: continue
                    mine = stamps.get(key)
                    tie = mine and entry['t'] == mine[1] and isinstance(entry.get('h'), str) and entry['h'] > mine[0] and entry['t'] > tombs.get(key, -1)  # changed on two Macs at one and the same time: the larger digest wins, on every Mac
                    if entry['t'] <= max(mine[1] if mine else -1, tombs.get(key, -1)) and not tie: continue
                    value = sync_clean(key, entry.get('v'))
                    if value is None or (key.startswith('bots:') and _spare_starter(store, key, value, used)): continue
                    grew = []
                    if joining and key == 'settings:shared' and not value['rules'] and key in local and local[key]['rules']: grew, value = [_digest(['kept', _digest(value)])], dict(value, rules=local[key]['rules'])
                    if key == 'settings:fallbacks' and mine and not value['order'] and not _history(entry.get('p')):
                        # #426, #472③: an empty list never set there (a Mac just updated or joining, also one dated by 0.25.82) clears nothing here, and this list goes there instead.
                        # Cleared on purpose, it grew from a list (p): that one is taken.
                        if (local.get(key) or {}).get('order'): stamps[key] = [mine[0], max(now, entry['t'] + 0.001), SYNC_UNSENT, mine[3]]
                        continue
                    digest, history = _digest(value), (_history(entry.get('p')) + grew)[-20:]  # grew: this Mac's own rules were kept in theirs just now, at the same time
                    if tie and (digest <= mine[0] or _digest(['kept', digest]) in mine[3] or _digest(['kept', mine[0]]) in history): continue
                    if mine and mine[0] == digest: stamps[key] = [digest, entry['t'], key.startswith('chats:') and bool(mine[2]), history]; continue  # a conversation written in here still is: if another Mac wrote in it meanwhile, this Mac keeps the copy
                    theirs = {m['id'] for m in value['messages']} if key.startswith('chats:') else set()
                    bot = store.find('bots', key.split(':')[1]) if key.startswith('chats:') else None
                    was = next((c for c in bot.get('chats') or [] if c['id'] == key.split(':')[2]), None) if bot else None
                    if was: undo.setdefault(key, (bot, dict(was), chat_messages(bot, was['id']), mine, None))
                    if key.startswith('chats:') and mine and (joining or (mine[2] and mine[0] not in history)) and key in local and any(m['id'] not in theirs for m in local[key]['messages']):
                        # Both Macs wrote in this conversation. The other one is newer and wins; this Mac's version is kept as a copy.
                        if not was or bot['id'] in busy: continue
                        extra = ID(); undo[key] = undo[key][:4] + (extra,)
                        bot['chats'].append(dict(id=extra, title=((local[key]['title'] or '對話') + '（這台 Mac 的版本）')[:200], createdAt=NOW(), updatedAt=NOW(), messages=copy.deepcopy([m for m in chat_messages(bot, was['id']) if m.get('status') != 'running'])))
                        conflicts += 1
                    kept = next((b for b in store.data.get('deletedBots') or [] if 'bots:%s' % b.get('id') == key), None) if (key in tombs or key not in (state.get('replaced') or [])) and not store.find('bots', key.split(':')[1]) else None
                    if key == 'settings:shared' and mine and _digest(mine[:2]) not in history: apart = True  # not known to have seen this Mac's sections: kept, whichever other Mac's list comes next in this round
                    if apart and mine and key == 'settings:shared': history = list(dict.fromkeys(_grown(key, mine) + history))[-20:]  # the sections of both are kept: it grows from both
                    if sync_put(store, key, value, tombs, apart, copied=undo.get(key, (None,))[-1] is not None):
                        if kept: sync_bring_back(store, kept, tombs, local, tombs.get(key, 0))
                        stamps[key] = [digest, entry['t'], False, history]; tombs.pop(key, None); took += 1
            # 管理員 is never given by a name from another Mac: only by the user here, or with this Mac's own Bot coming back (sync_put).
            # 3. This Mac's file: everything it has, with when each item last changed.
            final = sync_items(store)
            for key, value in final.items():
                digest, old = _digest(value), stamps.get(key)
                if not old or old[0] != digest: stamps[key] = [digest, max(now, old[1] + 0.001 if old else 0), SYNC_UNSENT, _grown(key, old) if old else []]  # what taking the others' changes made here
                elif old[1] == 0 and (key != 'settings:fallbacks' or value['order']): old[1] = now  # #472③: an empty backup list never set here (a Mac just updated or joining) stays undated, so it never replaces another Mac's
            for key in list(tombs):
                if now - tombs[key] > 180 * 86400 and not any(key in items for _, items, _ in others): tombs.pop(key)  # forgotten after half a year, once no Mac's file, however old, still has it
            payload = dict(format=1, device=dict(id=own, name=state['deviceName']), at=NOW(), schedules=seen_mine(store),
                           items={k: dict(t=stamps[k][1], h=stamps[k][0], p=stamps[k][3], v=v) for k, v in final.items()}, tombs=dict(tombs),
                           bases=state.get('bases') or [])  # passed on, so it is known whichever Mac's file arrives first; also when empty: that tells this Zook from an older one
            raw = utf8(json.dumps(payload, ensure_ascii=False)) if mine_wins else b''
            if len(raw) > MAX_SYNC_FILE:  # nobody could read it: everything here goes back to what it was, and the round is still to be done
                store.data['settings'].clear(); store.data['settings'].update(whole[0].pop('settings'))
                for k, v in whole[0].items():
                    if v is None: store.data.pop(k, None)
                    else: store.data[k] = v
                for marked, v in zip((stamps, tombs), whole[1]): marked.clear(); marked.update(v)
                state.update(bases=whole[2], lastError=SYNC_TOO_BIG); store._mine_wait = time.time() + 600; return dict(on=True, error=SYNC_TOO_BIG)
            changed = _digest([stamps, tombs]) != before
            unsent = any(stamps[k][2] == SYNC_UNSENT for k in final)
            names, long = [d for d, _, _ in others], [name for name in skipped.values() if name]
            ahead = [d['name'] for d, items, gone in others if any(_too_new(e) for e in items.values()) or any(_too_new(dict(t=when)) for when in gone.values())]
            notice = ' '.join(x for x in (why, '%s或這台 Mac 的時鐘不準，那台的修改或刪除沒有同步。請檢查日期與時間。' % sync_names(ahead) if ahead else '',
                                          '太長的留在這台，沒有同步：%s。' % sync_names(long) if long else '') if x)
            held_told(store, held, '從另一台 Mac 同步來的 Bot，或另一台 Mac 換了它的模型')
            if both: log_activity(store, 'backup', '接回同步時，兩邊都改過的用了同步資料夾的版本：%s。這台原本的內容在「還原前」備份裡' % sync_names(both), by='Zook')
            if changed or took or conflicts or mine_wins or based or store.__dict__.get('_sync_unsaved') or notice != (state.get('lastError') or '') or names != state.get('others'):
                made = [name for x in (state.get('batch') or {}).values() for name in x[1:]]; state.update(lastAt=NOW(), others=names); failed = sync_keep(store, state, folder, notice, undo, mine_wins)
                if failed: return dict(on=True, error=failed)
                if mine_wins: backup_trim(store, 'sync', made)  # only now may older ones go
            else: state['lastAt'] = NOW()  # nothing to write down: the time is only shown
        target = os.path.join(folder, 'zook-sync-%s.json' % own)
        if changed or took or unsent or seen_beat(store, target, payload['schedules']) or folder in _sync_unwritten or not os.path.exists(target):
            with store.lock:  # written under the lock: a backup put back meanwhile has stopped syncing, and nothing from before it is published
                if sync_state(store) is not state or state.get('folder') != folder or state['deviceId'] != own: return dict(on=False)
                try:
                    fd, temp = tempfile.mkstemp(prefix='.zook-sync-', dir=folder)
                    try:
                        os.fchmod(fd, 0o600)
                        with os.fdopen(fd, 'w', encoding='utf-8') as f: json.dump(payload, f, ensure_ascii=False)
                        if os.path.getsize(temp) > MAX_SYNC_FILE: _sync_unwritten.add(folder); state['lastError'] = SYNC_TOO_BIG; store.save(); return dict(on=True, error=SYNC_TOO_BIG)  # the others would pass it over without a word
                        first = time.time(); os.replace(temp, target); _sync_unwritten.discard(folder); store._seen_wrote = _digest(payload['schedules'])
                        for k in final:  # a Bot that is answering waits, and so does what was written in it
                            if stamps[k][2] == SYNC_UNSENT: stamps[k][2] = first  # when it changed stays as it was: sending it late makes it no newer
                        if unsent:
                            try: sync_marks_save(store)
                            except OSError: pass  # told from the file itself after a restart
                    finally:
                        if os.path.exists(temp): os.unlink(temp)
                except OSError:
                    _sync_unwritten.add(folder)  # written on the next round, whether or not anything else changes
                    state['lastError'] = '寫不進同步資料夾。'; store.save()
                    return dict(on=True, error='寫不進同步資料夾。')
        if differ: log_activity(store, 'backup', '以這台為準：其他 Mac 有 %d 份對話內容不同，已另存成副本' % differ, by='Zook')
        if conflicts: log_activity(store, 'backup', '同步時有 %d 個對話兩台都改過，這台的版本另存成副本' % conflicts, by='Zook')
        return dict(on=True, took=took, conflicts=conflicts)


def sync_view(store):
    with store.lock:
        state = sync_state(store); moved = sync_moved(store, state)
        return dict(on=bool(state.get('folder')) and not moved, moved=moved, folder=state.get('folder') or '', deviceName=state['deviceName'], lastAt=state.get('lastAt') or '', lastError=state.get('lastError') or '', others=list(state.get('others') or []), restored=state.get('restored') or '', elsewhere=seen_view(store),
                    saveError='' if state.get('home') else SYNC_UNSAVED)


def sync_join(store, folder, replace, mine=False):
    """Switch syncing on (POST /api/sync). Lock held. Returns (status, message) when it did not switch on."""
    state = sync_state(store); kept = dict(state)
    # #421: a copy or a moved folder switched back on joins as a Mac of its own. Going on under the old id would make two
    # Zooks write one file, each overwriting the other and never reading it: the other Macs would see changes come and go.
    if sync_elsewhere(store, state): state['deviceId'] = secrets.token_hex(8)
    if mine and not state.get('restored'): raise ValueError('還原備份之後才能選「以這台為準」。')
    if replace or mine:
        if any(j['status'] == 'running' for j in store.data['jobs']) or any(g.get('status') == 'running' for g in store.data['groups']): return 409, '有 Bot 正在回覆，等它結束再開始同步。'
        own = sync_state(store)['deviceId']
        if replace and not sync_read_others(folder, own): raise ValueError('這個資料夾裡還沒有其他 Mac 的資料，無法取代。')
    before = {k: copy.deepcopy(store.data.get(k)) for k in ('bots', 'groups', 'knowledge', 'memories', 'deletedBots', 'syncLast')} if replace else {}
    own, failed = sync_backup(store, 'safety', store.data, '開始同步之前，這台 Mac 的「還原前」備份')  # what was here can be put back; read back before anything here changes (#470①: a folder it cannot write is said in plain words)
    if failed: state.clear(); state.update(kept); return 500, failed.replace('先不同步；會再試。', '還沒有開始同步，設定和資料都沒有變動。')
    backup_trim(store, 'sync')  # of rounds that were never finished
    try:
        sync_last_keep(store, state)
        state.update(folder=folder, home=str(store.dir), lastError='', lastAt='', mine=mine and secrets.token_hex(8), own=own, batch={}); store._mine_wait = 0
        for k in () if mine else SYNC_ASKED: state.pop(k, None)  # 以這台為準: they go once its first round is saved (sync_keep)
        if replace:
            store.data.pop('syncLast', None); state['replaced'] = ['bots:' + b['id'] for b in store.data['bots']]
            # This Mac's own Bots, knowledge and memories make way; nothing is reported as deleted to the others.
            for bot in list(store.data['bots']): sync_drop_bot(store, bot)
            store.data['knowledge'] = []; store.data['memories'] = []
        else: state.pop('replaced', None)  # merged this time: what an earlier 取代 set aside counts again
        store.save()
    except OSError:  # #446: not saved, so not switched on either, and nothing made way
        state.clear(); state.update(kept)
        for k, v in before.items():
            if v is None: store.data.pop(k, None)
            else: store.data[k] = v
        return 500, '同步設定沒能存檔（資料夾唯讀或磁碟滿），已維持暫停。'  # #466: why, in plain words
    try: sync_marks(store, reset=True)  # #446: only once saved; a failed save keeps what this Mac remembers, so its newer changes still win
    except OSError: pass  # fresh in memory already; the file is written again at the next round that changes it
    return None


def sync_route(handler, store, parts, path):
    """Only this Mac may set up or stop syncing. Lock NOT held: a round reads and writes files."""
    if handler.device: return handler.error(403, '這項功能只能在 Mac 上使用。')
    method = handler.command
    if path == '/api/sync' and method == 'GET': return handler.respond(200, sync_view(store))
    if path == '/api/sync/now' and method == 'POST':
        handler.body(); sync_if_on(handler.server)
        return handler.respond(200, sync_view(store))
    if path == '/api/sync/check' and method == 'POST':
        folder = sync_folder(handler.body().get('folder'))
        with store.lock: state = sync_state(store); own = '' if sync_elsewhere(store, state) else state['deviceId']  # a copy joins as a Mac of its own
        others = sync_read_others(folder, own)
        return handler.respond(200, dict(folder=folder, others=[dict(d, schedules=None) for d, _, _ in others], unread=len(sync_unread(folder, own, others))))
    if path == '/api/sync' and method == 'POST':
        body = handler.body(); folder = sync_folder(body.get('folder'))
        if body.get('join', 'merge') not in ('merge', 'replace', 'mine'): raise ValueError('合併方式無效。')
        replace, mine = body.get('join') == 'replace', body.get('join') == 'mine'
        with store.lock: failed = sync_join(store, folder, replace, mine)
        if failed: return handler.error(*failed)  # #470③: answered once the lock is let go; everything was decided and put back inside it
        log_activity(store, 'backup', '開始同步（%s）' % ('換成同步資料夾的內容' if replace else '以這台為準' if mine else '合併'))
        sync_if_on(handler.server)
        return handler.respond(200, sync_view(store))
    if path == '/api/sync' and method == 'DELETE':
        with store.lock:
            state = sync_state(store); folder, own = ('' if sync_moved(store, state) else state.get('folder')), state['deviceId']  # a copy never removes the file it shares an id with
            sync_last_keep(store, state); state.update(folder='', others=[], lastError=''); state.pop('mine', None); store.save(); sync_marks(store, reset=True)
        if folder:
            try: os.unlink(os.path.join(folder, 'zook-sync-%s.json' % own))
            except OSError: pass
        log_activity(store, 'backup', '停止同步')
        return handler.respond(200, sync_view(store))
    return handler.error(404, '找不到資源。')


def sync_folder(folder):
    if not isinstance(folder, str) or len(folder) > 1000: raise ValueError('資料夾無效。')
    chosen = pathlib.Path(folder.strip()).expanduser()
    if not folder.strip() or not chosen.is_absolute() or not chosen.is_dir(): raise ValueError('請選擇一個存在的資料夾。')
    return str(chosen.resolve())


def sync_if_on(app):
    """One round now, only while 多台 Mac 同步 is on. Never raises: a round that ended in a way nobody thought of is told on the settings page, until one is done."""
    if not (app.store.data.get('sync') or {}).get('folder'): return None  # one read, no lock: with syncing off nothing waits
    try: return sync_pass(app)
    except Exception:
        traceback.print_exc()
        with app.store.lock: sync_state(app.store)['lastError'] = SYNC_BROKE
        return None


def sync_within(app, wait):
    """A round waited for at most `wait` seconds, so a folder that hangs (a network drive) holds up nothing for long: before a
    phone's message is taken in (another Mac may have written that conversation last, #414) and as Zook closes (what was said in
    the last half minute reaches the others). A round cut short leaves the last whole file: it is written beside, then moved in."""
    if not (app.store.data.get('sync') or {}).get('folder'): return
    done = threading.Thread(target=sync_if_on, args=(app,), daemon=True); done.start(); done.join(wait)


class Syncing:
    """Mixed into App: a round every half minute while a folder is set."""
    def sync_tick(self):
        last = self.__dict__.get('sync_last', 0)
        if time.time() - last < float(os.environ.get('ZOOK_SYNC_EVERY') or SYNC_EVERY): return
        self.sync_last = time.time()
        with self.store.lock: on = bool((self.store.data.get('sync') or {}).get('folder'))
        if on and time.time() >= self.store.__dict__.get('_mine_wait', 0): sync_if_on(self)  # too much to send: looked at again only now and then
