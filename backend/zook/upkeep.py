# Looking after the data: backups, the activity record, monthly usage budgets and the rules every Bot follows.
# Loaded by backend/server.py into one shared namespace.

# ---- Backups: automatic copies as 設定 says (backupplus.py; daily and 14 kept unless changed), copies made by hand, and one before every restore.
BACKUP_KEEP = {'auto': 14, 'manual': 20, 'safety': 5, 'file': 5, 'sync': 10, 'older': 3}
BACKUP_KINDS = {'auto': '每日自動', 'manual': '手動', 'safety': '還原前', 'file': '從檔案加入', 'sync': '同步前', 'older': '舊版同步前'}  # older: this Mac's own data before it took something from a Mac with an older Zook; sync: another Mac's data as it was before 以這台為準 (sync.py); an older Zook does not know the name and passes it over
BACKUP_NAME = re.compile(r'zook-(auto|manual|safety|file|sync|older)-\d{8}-\d{6}\.(?:json(?:\.gz)?|zip)')  # one file with everything in it; compressed since conversations moved to their own files; .zip also holds files
MAX_BACKUP_FILE = 50 * 1024 * 1024


def backup_dir(store):
    """Where new backups go: the folder chosen in 設定 when it is there, else Zook's own."""
    return backup_chosen(store) or backup_home(store)


def backup_list(store):
    out, seen = [], set()
    for path in [p for folder in backup_folders(store) for p in folder.glob('zook-*')]:
        match = BACKUP_NAME.fullmatch(path.name)
        if not match or path.name in seen or path.is_symlink(): continue
        seen.add(path.name)
        try: stat = path.stat()
        except OSError: continue
        out.append(dict(name=path.name, kind=match.group(1), kindName=BACKUP_KINDS[match.group(1)], size=stat.st_size,
                        at=datetime.datetime.fromtimestamp(stat.st_mtime, datetime.timezone.utc).isoformat()))
    return sorted(out, key=lambda x: re.search(r'\d{8}-\d{6}', x['name']).group(0), reverse=True)


def backup_write(store, kind, data, label='', trim=True):
    """Save one copy of the data and drop the oldest ones of its kind. Passwords and keys are in the Keychain and are never part of a copy."""
    try: folder = backup_dir(store)
    except OSError: folder = backup_home(store)
    raw = backup_pack(data); name = backup_new_name(store, kind, 'json.gz')
    try: backup_save(folder, name, lambda out: backup_gzip(out, raw))
    except OSError:
        if folder == backup_home(store): raise
        folder = backup_home(store); backup_save(folder, name, lambda out: backup_gzip(out, raw))  # the chosen folder cannot be written now
    if trim: backup_trim(store, kind, (name,))  # several in one second: the one just made may carry the oldest name
    if label: backup_label_save(store, name, label)
    return name


def backup_daily(store):
    """Lock held. Makes the automatic copy when one is due (設定: on or off, daily or weekly). Not while one with files is being written."""
    if store.__dict__.get('backup_running') or not backup_due(store): return None
    return backup_make(store, 'auto')['name']


def backup_check(data):
    """A file is only accepted when it has the shape of Zook's data."""
    if not isinstance(data, dict) or not isinstance(data.get('bots'), list) or not isinstance(data.get('settings'), dict): raise ValueError('這不是 Zook 的備份檔。')
    data_shape(data)  # foreign.py: what loading needs
    for key in ('bots', 'groups', 'knowledge', 'memories', 'schedules', 'jobs', 'skills', 'connectors', 'accounts'):
        if not isinstance(data.get(key, []), list) or any(not isinstance(x, dict) or not isinstance(x.get('id'), str) for x in data.get(key, [])): raise ValueError('備份檔的內容不完整。')
    if any(not isinstance(b.get('name'), str) for b in data['bots']): raise ValueError('備份檔的內容不完整。')
    # Ids name folders (a Bot's workspace, conversation files): only the shape Zook makes.
    trash = data.get('deletedBots') or []
    if not isinstance(trash, list) or any(not isinstance(b, dict) or not SYNC_ID.fullmatch(str(b.get('id') or '')) for b in trash): raise ValueError('備份檔的內容不完整。')
    if any(not SYNC_ID.fullmatch(b['id']) for b in data['bots'] + (data.get('groups') or [])): raise ValueError('備份檔的內容不完整。')
    chats = lambda b: b.get('chats') if isinstance(b.get('chats'), list) else []
    if any(not isinstance(c, dict) or not SYNC_ID.fullmatch(str(c.get('id') or '')) for b in data['bots'] + trash for c in chats(b)): raise ValueError('備份檔的內容不完整。')
    # The Mac's disk ignores case: every id is lowercase, everywhere it is named, and two that differ only in case are refused.
    named = [x['id'] for x in data['bots'] + trash + (data.get('groups') or [])] + [c['id'] for b in data['bots'] + trash for c in chats(b)]
    upper = {i: i.lower() for i in named if i != i.lower()}
    if upper:
        def lower(value):
            if isinstance(value, dict): return {upper.get(k, k): lower(v) for k, v in value.items()}
            if isinstance(value, list): return [lower(v) for v in value]
            return upper.get(value, value) if isinstance(value, str) else value
        data.update(lower({k: v for k, v in data.items()}))
    for group in (data['bots'] + trash, data.get('groups') or [], *[chats(b) for b in data['bots'] + trash]):
        ids = [x['id'] for x in group]
        if len(ids) != len(set(ids)): raise ValueError('備份檔的內容不完整。')
    for item in data.get('schedules') or []:  # one whose time cannot be read comes back turned off; the rest of the copy is fine
        if item.get('on') and not (schedule_time_ok(item) and isinstance(item.get('content'), str)): item.update(on=False, lastStatus='failed', lastError='備份裡這個排程的設定不完整，請重新設定後再啟用。')
    foreign_check(data)  # folder names, attachments, model names (foreign.py)
    for g in data.get('groups') or []:
        if 'taskRun' in g and not task_run_ok(g['taskRun']): g.pop('taskRun')  # 任務引擎's books, only in the shape Zook writes
    if isinstance(data['settings'].get('backup'), dict): data['settings']['backup'].pop('folder', None)  # a place on some Mac's disk is never taken from a copy
    for bot in data['bots'] + [b for b in data.get('deletedBots') or [] if isinstance(b, dict)]:  # what this Mac allows is never in a copy
        bot['scripts'] = False; limit_locally(bot)
    data['settings'].update(gateFullSet=True, scriptsOff=True, heldTold=True)  # and the one-time upgrades do not grant it afterwards; what a restore holds in is told by the restore
    # The main file of a Zook that keeps conversations in their own files has no conversation in it. Putting it back as if it were whole would empty them all.
    if data.get('layout') is not None: raise ValueError('這個檔案是 Zook 的主檔，裡面沒有對話內容，不能當成備份。請改用「備份與還原」建立的備份檔。')
    for messages in foreign_talks(data):
        if any(not isinstance(m, dict) or any(not isinstance(m.get(k), (str, type(None))) for k in ('id', 'role', 'status', 'content', 'note')) for m in messages): raise ValueError('備份檔的內容不完整。')
        date_check_restored(messages)
    return codex_totals_clean(data) if 'codexTotals' in data else data


def backup_restore(app, name, stop=False):
    """Lock held. Put a copy back. What is there now is saved first, so a restore can itself be undone.
    stop (停止後還原): what is answering now is stopped first, once the copy is known to be readable and 還原前 is written."""
    store = app.store
    path = backup_path(store, name)
    if not path: raise ValueError('找不到這份備份。')
    if store.__dict__.get('backup_restoring'): raise Busy('上一次還原的檔案還在補回，完成後再試。')
    if backup_too_big(path): raise ValueError('備份檔太大。')
    try: data = backup_check(backup_read(path))
    except (OSError, EOFError, UnicodeError, RecursionError, KeyError, json.JSONDecodeError, _zipfile.BadZipFile): raise ValueError('這份備份無法讀取，資料沒有變動。')
    busy = backup_busy(store)
    if busy and not stop: raise Busy(backup_busy_text(busy))
    left_out = data.pop('connectorsLeft', [])  # foreign.py
    foreign_skills(store, data, BACKUP_NAME.fullmatch(name).group(1))
    try: safety = backup_write(store, 'safety', store.data)
    except OSError: raise ValueError('磁碟寫不進去（可能空間不足），沒有還原，資料沒有變動。')
    except BackupTooBig: raise ValueError('現在的資料太大，沒辦法先另存一份可以還原的備份，所以沒有還原，資料沒有變動。請先刪掉不用的對話或知識。')
    held = held_marks(store)
    stopped = backup_stop_busy(app, store) if busy else []  # 停止後還原: only once the copy of what is there now is safely written
    halted = sync_halt(store)  # saved first: if Zook stops halfway, the older data is never sent to the other Macs
    # This Mac's own pairing, sign-ins and sync stay as they are: they belong to the machine, not to the copy.
    keep = {key: copy.deepcopy(store.data.get(key)) for key in ('remoteDevices', 'sync') if key in store.data}
    keep['sync'] = dict(keep.get('sync') or {}, restored=NOW(), before=safety)  # 以這台為準 is offered when syncing is switched on again (sync.py)
    keep['codexTotals'] = copy.deepcopy(store.data.get('codexTotals') or {})  # and the running totals of its own Codex conversations (#430)
    keep_settings = {key: copy.deepcopy(store.data['settings'][key]) for key in ('remote', 'remoteExpiry', 'backup') if key in store.data['settings']}  # and where and how this Mac backs up
    # A triggered schedule goes on from where it is now, so files and mails it has already handled do not start it again.
    progress = {x['id']: {k: copy.deepcopy(x[k]) for k in ('watchSeen', 'mailState', 'mailWaiting') if k in x} for x in store.data['schedules']}
    for item in data.get('schedules') or []:
        now_at = store.find('schedules', item['id'])
        if now_at and (now_at.get('trigger'), now_at.get('watchFolder'), now_at.get('mailFrom'), now_at.get('mailSubject')) == (item.get('trigger'), item.get('watchFolder'), item.get('mailFrom'), item.get('mailSubject')): item.update(progress[item['id']])
    undo, root, aside, swapped = store.dir / '.before-restore', store.chat_root(), store.dir / (CHAT_FOLDER + '.old'), False
    before, counts, had_chats = store.data, store.__dict__.get('_recent_counts'), root.is_dir()
    try:
        shutil.copy2(str(store.path), str(undo))  # going back needs no more room on the disk
        data.pop('sync', None); data.update(keep)  # a backup from before #421 still names a folder and an id: never taken (#421)
        data.setdefault('settings', {}).update(keep_settings)  # with this Mac's phones goes how long they stay valid
        if 'backup' not in keep_settings: data['settings'].pop('backup', None)
        browser_keep_local(store.data, data)  # a copy never turns the browser on
        usage_detect_keep_local(store.data, data)  # nor 自動偵測使用量
        restore_keep_access(store.data, data)  # what this Mac allows each Bot is what it allows now (gate.py)
        foreign_quiet(data)  # nothing in it is still going on, before it is written (foreign.py)
        here = copy.deepcopy(store.data)
        _write_whole(store.path, json.dumps(data, ensure_ascii=False)); swapped = True
        Store.keep_aside = True  # the conversations that are there now stay in chats.old until the copy is known to be in place
        try: fresh = Store(store.dir, recover=False)  # runs the same upgrades an old data file gets at startup
        finally: Store.keep_aside = False
        restore_keep_access(here, fresh.data)  # and after the upgrades the loaded file got
        store.data = fresh.data; _active['data'] = store.data
        store.chat_forget()  # the files on disk are the copy's now
        auto_migrate(store, tell=False)  # a copy from before #359 may have Bots on 自動選擇: fixed now, told below with the rest
        lost = skills_without_files(store); store.save(everything=True)  # the last thing that can fail: until here everything can still go back
    except Exception as exc:
        # Back to exactly what was there: the main file, and the conversation files if they had already been swapped.
        if swapped: os.replace(str(undo), str(store.path))
        store.data = _active['data'] = before; store._recent_counts = counts
        if swapped and (aside.is_dir() or not had_chats):
            shutil.rmtree(str(root), ignore_errors=True)
            if aside.is_dir(): os.replace(str(aside), str(root))
        store.chat_forget()
        try: store.save(everything=True)
        except OSError: pass
        raise ValueError(('磁碟寫不進去（可能空間不足），沒有還原，資料沒有變動' if isinstance(exc, OSError) else '這份備份無法讀取，資料沒有變動') + ('，但%s的回覆已經停止。' % '、'.join(x['name'] for x in stopped) if stopped else '。'))
    finally:
        if undo.exists(): undo.unlink()
    shutil.rmtree(str(aside), ignore_errors=True)
    keys_move_soon(store)  # a copy made by an earlier version may hold keys (connkeys.py)
    held_names = held_told(store, held, '還原備份後，這些 Bot 不是這台 Mac 現在允許的樣子')
    files = backup_is_files(path)
    if files:  # the files that are missing now are put back in the background; the user is told when it is done
        store.__dict__['backup_restoring'] = True
        threading.Thread(target=backup_files_restore, args=(store, path), daemon=True).start()
    else: knowledge_requeue(store)  # 處理中 in the copy: read again, or said to be missing (knowledge.py)
    # Older data must not be sent to the other Macs as if it were new, nor its gaps as deletions: syncing stops until it is switched on again.
    return safety, halted, dict(restored=backup_counts(store.data), held=held_names, filesPending=files, stopped=stopped, skillsLost=lost, **connectors_told(store.data['connectors'], left_out))


def sync_halt(store):
    """Lock held. Stop syncing after the data went back in time. True when it was on."""
    sync = store.data.get('sync') or {}
    if not sync.get('folder'): return False
    if not sync_moved(store, sync):  # a copy never removes the file it shares an id with (#421)
        try: os.unlink(os.path.join(sync['folder'], 'zook-sync-%s.json' % sync.get('deviceId')))
        except OSError: pass
    sync.update(folder='', others=[], lastError=''); sync.pop('mine', None); sync_marks(store, reset=True); store.save()
    return True


def recover_data(store):
    """The data file cannot be read. Keep it under another name, load the newest backup that is whole, and say what happened.
    Sets store.data and returns the note the window shows once."""
    kept = 'swarmr.corrupt-%s.json' % datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
    try: os.replace(store.path, store.dir / kept)
    except OSError: kept = ''
    for backup in backup_list(store):
        if backup['kind'] in ('file', 'sync') or backup_too_big(backup_path(store, backup['name']) or pathlib.Path('/nonexistent')): continue  # a file brought in from elsewhere, or another Mac's data, was never this Mac's
        try:
            store.data = backup_check(backup_read(backup_path(store, backup['name'])))
        except (OSError, ValueError, UnicodeError, RecursionError, EOFError, KeyError, TypeError, _zipfile.BadZipFile): continue
        # Nothing on this Mac says what it allows now, and the copy may be from before something was taken back: every Bot is held in,
        # no connector or custom CLI is on, and phones pair again.
        left_out = store.data.pop('connectorsLeft', []); restore_keep_access(NOTHING_HERE(), store.data); store.data['remoteDevices'] = []
        store.data['sync'] = dict(store.data.get('sync') or {}, restored=NOW())  # as after a restore: 以這台為準 is offered (sync.py)
        log_activity(store, 'backup', '資料檔無法讀取，改用備份 %s（損壞的檔案留存為 %s）' % (backup['name'], kept or '無法留存'), by='Zook')
        held_told(store, {}, '資料檔無法讀取、改用備份，這台 Mac 不確定之前允許什麼')
        store.data.setdefault('skills', []); lost = skills_without_files(store)
        return dict(at=NOW(), backup=backup['name'], backupAt=backup['at'], kept=kept, skillsLost=lost, **connectors_told(store.data['connectors'], left_out))
    log_activity(store, 'backup', '資料檔無法讀取，也沒有可用的備份，從全新狀態開始（損壞的檔案留存為 %s）' % (kept or '無法留存'), by='Zook')
    store.data = seeds()
    return dict(at=NOW(), backup='', backupAt='', kept=kept)


# ---- Activity: who changed or approved what, and what each reply did: auditlog.py.


# ---- CLIs Zook no longer supports. Data from before (or a restored backup) may still name them.
REMOVED_PROVIDERS = {'opencode': 'OpenCode', 'copilot': 'GitHub Copilot', 'kimi': 'Kimi'}


def drop_removed_providers(store):
    """Runs on every load, after a sync and when a deleted Bot comes back. A Bot set to a removed CLI switches to the default in 設定, and the settings
    forget it; the activity record says what changed. Does nothing once no data names them. API keys already in the Keychain are left as they are."""
    data, gone = store.data, set(REMOVED_PROVIDERS)
    settings = data.get('settings') if isinstance(data.get('settings'), dict) else {}
    named = lambda x: isinstance(x, str) and x in gone
    dropped = {a.get('id') for a in data.get('accounts') or [] if isinstance(a, dict) and named(a.get('provider'))}
    if dropped: data['accounts'] = [a for a in data.get('accounts') or [] if not (isinstance(a, dict) and named(a.get('provider')))]
    default = named(settings.get('provider'))
    moved, changed = [], bool(dropped)
    for bot in list(data.get('bots') or []) + list(data.get('deletedBots') or []):
        if not isinstance(bot, dict): continue
        if named(bot.get('provider')) or (default and not bot.get('provider') and bot.get('model')):  # its own CLI, or 使用預設 with that CLI's model
            bot.update(provider='', model='', account=''); changed = True  # the default in 設定: never 自動選擇 (#359)
            if any(b is bot for b in data.get('bots') or []): moved.append(str(bot.get('name') or '未命名'))
        elif bot.get('account') in dropped: bot['account'] = ''; changed = True
        if isinstance(bot.get('fallbacks'), list) and any(named(x) for x in bot['fallbacks']): bot['fallbacks'] = [x for x in bot['fallbacks'] if not named(x)]; changed = True
        clean_fallback_models(bot)  # #425: checked on every load, as a backup's copy is; not worth a line in the activity record
    if default: settings.pop('provider'); settings.pop('model', None)
    for key in ('fallbacks', 'addedProviders', 'hiddenProviders'):
        value = settings.get(key)
        if isinstance(value, list) and any(named(x) for x in value):
            settings[key] = [x for x in value if not named(x)]; changed = True
    clean_fallback_models(settings)
    names = '、'.join(REMOVED_PROVIDERS.values())
    if moved: log_activity(store, 'bot', 'Zook 已不再支援 %s。這些 Bot 原本使用它們，已改用設定的預設模型：%s' % (names, '、'.join(moved)), by='Zook')
    elif changed or default: log_activity(store, 'setting', 'Zook 已不再支援 %s，相關的帳號與設定已移除%s。' % (names, '，預設提供者改回 Codex' if default else ''), by='Zook')
    if default and moved: log_activity(store, 'setting', 'Zook 已不再支援 %s。預設提供者原本是其中之一，已改回 Codex。' % names, by='Zook')
    return moved


SETTING_NAMES = {'permissionMode': '主動性', 'webSearch': '上網搜尋', 'browserAutomation': '排程與觸發可用內建瀏覽器', 'provider': '預設提供者', 'model': '預設模型', 'fallbacks': '備用模型', 'fallbackModels': '備用模型', 'access': '存取範圍', 'accessFolder': '存取範圍',
                 'features': '功能開關', 'effort': '思考強度', 'remote': '手機連線', 'remoteExpiryDays': '手機自動失效期限', 'autoUpdateCheck': '自動檢查更新', 'usageDetectEvery': '自動偵測使用量', 'scheduleNotify': '通知', 'phoneNotify': '手機通知', 'sharedMcp': '共用連接器', 'disabledSkills': 'Skills 開關',
                 'disabledPlugins': '插件開關', 'backup': '備份設定', 'rules': '自訂指示', 'budgets': '用量預算', 'budgetOver': '用量預算', 'sync': '多台 Mac 同步', 'voiceLang': '語音輸入語言', 'streamReplies': '回覆逐字顯示', 'queueWhenBusy': 'Bot 忙碌時排隊', 'usageCardSort': '剩餘額度排序', 'usageCardOrder': '剩餘額度排序', 'defaultAccounts': '預設帳號', 'keepCli': '保持 CLI 開啟', 'backgroundRuns': '結束時繼續在背景跑', 'autoCompact': '對話過長時自動整理'}
BOT_FIELD_NAMES = {'name': '名稱', 'persona': '人格檔案', 'instructions': '工作指示', 'provider': '模型', 'model': '模型', 'account': '帳號', 'permissionMode': '主動性', 'access': '存取範圍', 'accessFolder': '存取範圍',
                   'fallbacks': '備用模型', 'fallbackModels': '備用模型', 'features': '功能開關', 'effort': '思考強度', 'isAdmin': '管理員身分', 'enabledMcp': '連接器', 'scripts': '允許本機腳本'}


def activity_hint(store, parts):
    """The name of what a request is about, read before the request runs (a deleted item has no name afterwards)."""
    if len(parts) < 3 or parts[0] != 'api': return ''
    collection = {'bots': 'bots', 'groups': 'groups', 'schedules': 'schedules', 'connectors': 'connectors', 'knowledge': 'knowledge', 'skills': 'skills'}.get(parts[1])
    if not collection: return ''
    with store.lock: item = next((x for x in store.data.get(collection) or [] if x.get('id') == parts[2]), None)
    if not item: return ''
    return str(item.get('name') or item.get('title') or (item.get('content') or '')[:30] or '')[:60]


def describe_request(method, parts, body, hint, result):
    """(kind, text) for a change worth recording, or None. Messages, uploads and window layout are not recorded."""
    if len(parts) < 2 or parts[0] != 'api': return None
    area, n, named = parts[1], len(parts), ('「%s」' % hint if hint else '')
    result = result if isinstance(result, dict) else {}
    if area == 'bots':
        if n == 2 and method == 'POST': return 'bot', '新增 Bot「%s」' % (result.get('name') or body.get('name') or '')
        if n == 3 and method == 'DELETE': return 'bot', '刪除 Bot' + named
        if n == 4 and parts[3] == 'restore': return 'bot', '喚回 Bot「%s」' % (result.get('name') or '')
        if n == 3 and method == 'PATCH':
            changed = list(dict.fromkeys(BOT_FIELD_NAMES[k] for k in body if k in BOT_FIELD_NAMES))
            return ('bot', '修改 Bot%s：%s' % (named, '、'.join(changed))) if changed else None
        return None
    if area == 'groups':
        if n == 2 and method == 'POST': return 'bot', '新增群組「%s」' % (result.get('name') or '')
        if n == 3 and method == 'PATCH': return 'bot', '修改群組' + named
        if n == 3 and method == 'DELETE': return 'bot', '刪除群組' + named
        return None
    if area == 'settings' and method == 'PATCH':
        changed = list(dict.fromkeys(SETTING_NAMES[k] for k in body if k in SETTING_NAMES))
        return ('setting', '變更設定：' + '、'.join(changed)) if changed else None
    if area == 'schedules':
        if n == 2 and method == 'POST': return 'schedule', '新增排程：' + str(body.get('content') or '')[:60]
        if n == 3 and method == 'PATCH': return 'schedule', '修改排程' + named
        if n == 3 and method == 'DELETE': return 'schedule', '刪除排程' + named
        if n == 4 and parts[3] == 'run': return 'schedule', '手動執行排程' + named
        return None
    if area == 'knowledge':
        if method == 'POST': return 'data', '新增知識「%s」' % str(body.get('title') or result.get('title') or '')[:60]
        return 'data', ('刪除知識' if method == 'DELETE' else '修改知識') + named
    if area == 'memories' and method == 'DELETE': return 'data', '刪除一則記憶'
    if area == 'connector-catalog' and method == 'POST': return 'connector', '加入連接器「%s」' % (result.get('name') or parts[-1])
    if area == 'connectors':
        if n == 2 and method == 'POST': return 'connector', '新增連接器「%s」' % (result.get('name') or body.get('name') or '')
        if n == 3 and method == 'PATCH': return 'connector', '修改連接器' + named
        if n == 3 and method == 'DELETE': return 'connector', '移除連接器' + named
        if n == 4 and parts[3] in ('login', 'logout', 'account'): return 'connector', {'login': '登入連接器', 'logout': '登出連接器', 'account': '切換連接器帳號'}[parts[3]] + named
        return None
    if area in ('google', 'gmail') and n <= 3: return 'connector', ('中斷 %s 連線' if method == 'DELETE' else '連接或切換 %s 帳號') % ('Gmail' if area == 'gmail' else 'Google')
    if area == 'skills':
        if n == 3 and parts[2] == 'import': return 'connector', '匯入 Skill'
        if n == 3 and parts[2] == 'template': return 'connector', '從範本加入 Skill「%s」' % (result.get('name') or '')
        if n == 3 and method == 'DELETE': return 'connector', '移除 Skill' + named
        return None
    if area == 'connector-copy' and method == 'POST': return 'connector', '加入 Skill 或連接器'
    if area == 'remote':
        if parts[2:] == ['pairing'] and method == 'POST': return 'device', '開始配對新裝置'
        if n == 4 and parts[2] == 'devices' and method == 'DELETE': return 'device', '移除已配對的裝置'
        return None
    if area == 'providers' and method in ('POST', 'DELETE', 'PATCH'): return 'setting', '變更模型或帳號設定'
    if area == 'quota' and parts[2:] == ['auto'] and method == 'POST':
        every = result.get('usageDetectEvery', body.get('every'))
        return 'setting', '變更設定：自動偵測使用量（%s）' % USAGE_DETECT_NAMES.get(every, every)
    if area == 'update' and parts[2:] == ['apply']: return 'setting', '安裝更新'
    return None


def note_request(handler, code, result):
    """Called for every answered request; records the ones that changed something."""
    if code >= 300 or handler.command not in ('POST', 'PATCH', 'DELETE') or getattr(handler, 'noted', False): return
    handler.noted = True
    try:
        parts = [unquote(p) for p in urlsplit(handler.path).path.strip('/').split('/')]
        found = describe_request(handler.command, parts, getattr(handler, 'last_body', None) or {}, getattr(handler, 'hint', ''), result)
        if found:
            device = getattr(handler, 'device', None)
            log_activity(handler.server.store, found[0], found[1], by=('手機：' + str(device.get('name') or '已配對裝置')) if device else '')
    except Exception: pass


# ---- Budgets: a monthly Token ceiling per model, counted from Zook's own replies.
BUDGET_LIMITS = (0, 1_000_000, 5_000_000, 10_000_000, 50_000_000, 100_000_000, 500_000_000)
BUDGET_OVER = ('warn', 'switch', 'stop')
BUDGET_NEAR = 0.8


def budget_month(): return datetime.datetime.now().strftime('%Y-%m')


def budget_limit(store, provider):
    value = (store.data['settings'].get('budgets') or {}).get(provider)
    return value if isinstance(value, int) and value > 0 else 0


def budget_used(store, provider):
    return int(((store.data.get('spend') or {}).get(budget_month()) or {}).get(provider) or 0)


def budget_state(store, provider):
    """'' when there is no ceiling or plenty left, 'near' from 80 percent, 'over' when used up."""
    limit = budget_limit(store, provider)
    if not limit: return ''
    used = budget_used(store, provider)
    return 'over' if used >= limit else 'near' if used >= limit * BUDGET_NEAR else ''


def budget_blocks(store, provider):
    """What a used-up budget does to a reply: 'switch' to a backup model, 'stop', or nothing."""
    over = store.data['settings'].get('budgetOver') or 'warn'
    return over if over in ('switch', 'stop') and budget_state(store, provider) == 'over' else ''


def budget_add(app, provider, usage):
    """Lock held. Count one reply and say so once when a ceiling is near or reached."""
    store = app.store
    tokens = sum(v for v in ((usage or {}).get('input'), (usage or {}).get('output')) if isinstance(v, int) and v > 0)
    if not tokens: return
    spend = store.data.setdefault('spend', {}); month = budget_month()
    for old in sorted(spend)[:-6]: spend.pop(old, None)
    before = budget_state(store, provider)
    spend.setdefault(month, {})[provider] = budget_used(store, provider) + tokens
    after = budget_state(store, provider)
    if after and after != before:
        name = provider_label(provider).split('（')[0]
        over = store.data['settings'].get('budgetOver') or 'warn'
        text = '這個月的用量預算已用完' + {'switch': '，之後改用備用模型。', 'stop': '，之後不再用它回覆。'}.get(over, '。') if after == 'over' else '這個月的用量已達預算的 80%。'
        app.notify(name, text, 'page', 'usage', '', always=True)
        log_activity(store, 'setting', '%s：%s' % (name, text), by='Zook')


def budget_view(store):
    providers = [p['id'] for p in provider_info()] if callable(globals().get('provider_info')) else []
    month = (store.data.get('spend') or {}).get(budget_month()) or {}
    ids = list(dict.fromkeys(providers + list(month) + list(store.data['settings'].get('budgets') or {})))
    return dict(month=budget_month(), over=store.data['settings'].get('budgetOver') or 'warn', limits=list(BUDGET_LIMITS),
                items=[dict(id=p, name=provider_label(p).split('（')[0], used=int(month.get(p) or 0), limit=budget_limit(store, p), state=budget_state(store, p)) for p in ids if P.spec(store.data, p)])


def upkeep_fields(data, body, changes):
    """Checks the settings this file owns. Used by update() for kind 'settings'."""
    backup_fields(data, body, changes)
    if 'rules' in body:
        if not isinstance(body['rules'], str) or len(body['rules']) > 10000: raise ValueError('自訂指示太長，最多 10000 字。')
        changes['rules'] = body['rules'].strip()
    if 'recoveredSeen' in body:
        if body['recoveredSeen'] is not True: raise ValueError('recoveredSeen 無效。')
        changes['recovered'] = None
    usage_card_fields(body, changes)
    # #364: the conversation switches are not in 設定 any more and an old saved value is dropped at load (fixed on); the checks
    # stay for Zook's own tests of the other path.
    if 'queueWhenBusy' in body:
        if not isinstance(body['queueWhenBusy'], bool): raise ValueError('queueWhenBusy 無效。')
        changes['queueWhenBusy'] = body['queueWhenBusy']
    if 'autoCompact' in body:
        if not isinstance(body['autoCompact'], bool): raise ValueError('autoCompact 無效。')
        changes['autoCompact'] = body['autoCompact']
    if 'appearance' in body:
        if body['appearance'] not in ('system', 'light', 'dark'): raise ValueError('深淺色設定無效。')
        changes['appearance'] = body['appearance']
    if 'textSize' in body:
        if body['textSize'] not in ('small', 'normal', 'large', 'xlarge'): raise ValueError('字體大小設定無效。')
        changes['textSize'] = body['textSize']
    if 'backgroundRuns' in body:
        if not isinstance(body['backgroundRuns'], bool): raise ValueError('backgroundRuns 無效。')
        changes['backgroundRuns'] = body['backgroundRuns']
    if 'keepCli' in body:
        if not isinstance(body['keepCli'], bool): raise ValueError('keepCli 無效。')
        changes['keepCli'] = body['keepCli']
    if 'choiceButtons' in body:
        if not isinstance(body['choiceButtons'], bool): raise ValueError('choiceButtons 無效。')
        changes['choiceButtons'] = body['choiceButtons']
    if 'streamReplies' in body:
        if not isinstance(body['streamReplies'], bool): raise ValueError('streamReplies 無效。')
        changes['streamReplies'] = body['streamReplies']
    if 'onboarded' in body:
        if body['onboarded'] is not True: raise ValueError('onboarded 無效。')
        changes['onboarded'] = True
    if 'budgetOver' in body:
        if body['budgetOver'] not in BUDGET_OVER: raise ValueError('預算用完後的做法無效。')
        changes['budgetOver'] = body['budgetOver']
    if 'budgets' in body:
        value = body['budgets']
        if not isinstance(value, dict) or len(value) > 50 or any(not isinstance(k, str) or not P.spec(data, k) or v not in BUDGET_LIMITS or isinstance(v, bool) for k, v in value.items()): raise ValueError('用量預算無效。')
        changes['budgets'] = {k: v for k, v in dict(data['settings'].get('budgets') or {}, **value).items() if v}


# #364 (2026-11-30): 設定 keeps only what Grok Bot would show. What it no longer offers is fixed: the whole Mac and 全部允許 (core.py),
# the conversation switches on, the browser only for the user's own turns, a phone valid 30 days (mobile.py), the system's language
# for voice input, update checks on. A value an older version saved is dropped at load, never an error; the two defaults Bots used
# to follow (思考強度, 分工給小幫手) are first written into each Bot that followed them, so no Bot changes how it works.
RETIRED_SETTINGS = ('permissionMode', 'access', 'accessFolder', 'effort', 'voiceLang', 'streamReplies', 'queueWhenBusy', 'autoCompact', 'keepCli',
                    'backgroundRuns', 'choiceButtons', 'autoUpdateCheck', 'browserAutomation', 'usageCardSort')  # the six switches: dropped, so on


def fixed_settings(data):
    settings = data['settings']
    effort, features = settings.get('effort'), settings.get('features') if isinstance(settings.get('features'), dict) else {}
    multi = features.pop('multi', None)
    for bot in data.get('bots', []) + [b for b in data.get('deletedBots') or [] if isinstance(b, dict)]:
        if effort in EFFORTS and effort != 'standard' and not bot.get('effort'): bot['effort'] = effort
        own = bot.get('features') if isinstance(bot.get('features'), dict) else {}
        if multi is True and 'multi' not in own: bot['features'] = dict(own, multi=True)
    for key in RETIRED_SETTINGS: settings.pop(key, None)


def rules_block():
    rules = str(((_active.get('data') or {}).get('settings') or {}).get('rules') or '').strip()
    return '【自訂指示】（所有 Bot 都要遵守；與其他指示衝突時以這裡為準）\n' + rules[:10000] if rules else ''


def upkeep_route(handler, store, parts, path):
    """Backups, the activity record and budgets. Only this Mac may use them. Lock held."""
    if handler.device: return handler.error(403, '這項功能只能在 Mac 上使用。')
    method, n = handler.command, len(parts)
    if path == '/api/activity' and method == 'GET': return activity_route(handler, store)  # auditlog.py
    if path == '/api/budget' and method == 'GET': return handler.respond(200, budget_view(store))
    if parts[:2] == ['api', 'backups']:
        if backup_route(handler, store, parts, path): return
    if path == '/api/backups/file' and method == 'POST':
        name = backup_write(store, 'file', backup_check(handler.body(MAX_BACKUP_FILE).get('data'))); log_activity(store, 'backup', '從檔案加入一份備份')
        return handler.respond(201, dict(name=name, items=backup_list(store)))
    if n == 4 and parts[3] == 'restore' and method == 'POST':
        try: safety, stopped, more = backup_restore(handler.server, parts[2], stop=handler.body().get('stop') is True)
        except Busy as exc: return handler.error(409, str(exc))
        halted = '、'.join(('群組「%s」' if x['type'] == 'group' else 'Bot「%s」') % x['name'] for x in more['stopped'])
        log_activity(store, 'backup', '還原備份 %s（還原前的資料另存為 %s）%s%s' % (parts[2], safety, '，並停止同步' if stopped else '', '；還原前先停止了%s的回覆' % halted if halted else ''))
        return handler.respond(200, dict(more, ok=True, safety=safety, syncStopped=stopped))
    if n == 3 and method == 'DELETE':
        found = backup_path(store, parts[2])
        if not found: return handler.error(404, '找不到這份備份。')
        found.unlink(); backup_label_save(store); log_activity(store, 'backup', '刪除備份 ' + parts[2])
        return handler.respond(200, backup_view(store))
    return handler.error(404, '找不到資源。')


# ---- Old jobs: a finished reply keeps its details only while it is recent, so the data file and the window stay small.
JOBS_FULL_PER_BOT = 10   # the newest finished replies of each Bot keep what it did and its approvals
JOBS_WITH_ANSWER = 3     # only the very newest also keep a second copy of the answer; the conversation always has it
JOBS_SLIM_DAYS = 30      # after that only what usage figures and the files list need; older than this is added to the totals
JOB_SLIM_KEEP = ('id', 'botId', 'groupId', 'chatId', 'messageId', 'status', 'createdAt', 'finishedAt', 'usage', 'fallback', 'effort', 'plan', 'long', 'origin', 'queueId',
                 'errorKind', 'failureKind', 'failureCard', 'quotaResetAt')  # why it failed (errors.py): its sentence alone may name several models


def _job_time(job):
    try: return datetime.datetime.fromisoformat(str(job.get('finishedAt') or job.get('createdAt'))).timestamp()
    except ValueError: return 0


def trim_jobs(store):
    """Lock held. Returns True when something was made smaller. A running reply, and one a schedule is still waiting on, are left alone."""
    jobs, changed, seen = store.data['jobs'], False, {}
    waiting = {run.get('jobId') for item in store.data.get('schedules') or [] for run in item.get('runs') or [] if run.get('status') == 'running'}
    talking = {g['id'] for g in store.data.get('groups') or [] if g.get('status') == 'running'}  # a discussion still reads its own earlier replies
    alive = {b['id'] for b in store.data['bots']}
    for job in reversed(jobs):
        if job.get('status') == 'running' or (job['botId'] in alive and open_approvals(job)) or job.get('slim') or job['id'] in waiting or job.get('groupId') in talking: continue
        seen[job['botId']] = seen.get(job['botId'], 0) + 1
        if seen[job['botId']] > JOBS_WITH_ANSWER and job.get('content'):
            said = job.pop('content'); named = [] if job.get('plan') else named_paths(said)
            folders = [] if job.get('plan') else named_folders(said)
            if folders: job['namedFolders'] = list(dict.fromkeys((job.get('namedFolders') or []) + folders))[:10]  # the files its answer named still count for 產出
            if named: job['wrote'] = list(dict.fromkeys((job.get('wrote') or []) + named))[:50]
            changed = True
        if seen[job['botId']] <= JOBS_FULL_PER_BOT and job['botId'] in alive: continue  # a deleted Bot's replies keep only their usage figures
        wrote = [str((c.get('arguments') or {}).get('path') or '')[:300] for c in job.get('toolCalls') or [] if c.get('name') == 'native_write'] + (job.get('wrote') or [])
        small = {k: job[k] for k in JOB_SLIM_KEEP if k in job}
        if job.get('error'): small['error'] = str(job['error'])[:600]
        if wrote: small['wrote'] = [p for p in dict.fromkeys(wrote) if p][:50]
        if job.get('namedFolders'): small['namedFolders'] = job['namedFolders'][:10]
        job.clear(); job.update(small, slim=True, toolCalls=[], approvals=[]); changed = True
    cutoff = time.time() - JOBS_SLIM_DAYS * 86400
    old = [j for j in jobs if j.get('slim') and _job_time(j) < cutoff]
    if old:
        archive = store.data.setdefault('usageArchive', {})
        for job in old:
            u = job.get('usage')
            if not isinstance(u, dict): continue
            usage_daily_fold(store, job)
            row = archive.setdefault(job['botId'], dict(replies=0, groupReplies=0, input=0, cachedInput=0, output=0, costUsd=0.0, hasCost=False, models={}))
            row['replies'] += 1; row['groupReplies'] += 1 if job.get('groupId') else 0
            for k in ('input', 'cachedInput', 'output'): row[k] += _int(u.get(k))
            if isinstance(u.get('costUsd'), (int, float)) and not isinstance(u.get('costUsd'), bool): row['costUsd'] += u['costUsd']; row['hasCost'] = True
            label = '%s · %s' % (u.get('provider', ''), u.get('model') or '預設模型')
            row['models'][label] = row['models'].get(label, 0) + _int(u.get('input')) + _int(u.get('output'))
        gone = {id(j) for j in old}
        jobs[:] = [j for j in jobs if id(j) not in gone]; changed = True
    return changed


def state_view(store, whole=False):
    """Lock held. What the window and the phone load: everything except the trimmed jobs and the usage totals, which only the usage page needs."""
    view = dict(settings_shown(store.data), rev=store.rev, customProviders=[{k: c.get(k) for k in ('id', 'name')} for c in P.custom_list(store.data)])  # no key typed into either (connkeys.py)
    view['jobs'] = [dict({k: v for k, v in j.items() if k not in ('thinking', 'cliSession', 'cliPid', 'runner')}, **({'failure': failure_info(j)} if j.get('status') == 'failed' else {}), **({'mayRepeat': True} if may_repeat(j) else {}))
                    for j in store.data['jobs'] if not j.get('slim') and not j.get('internal')]
    if not whole: view['bots'] = [page_bot(b) for b in store.data['bots']]  # the newest part of each open conversation; older parts are asked for
    if not whole: view['groups'] = [page_group(g) for g in store.data['groups']]
    view.pop('usageArchive', None); view.pop('usageDaily', None); view['rings'] = usage_rings(store); view['bots'] = bots_with_backup(store, view['bots'])  # #132: what a reply really tries next
    view['cliTable'] = cli_table_view(store)  # #246: every menu of models, levels and access is made from it (clitable.py)
    view['knowledge'] = knowledge_view(store)  # a file's text only as a preview (knowledge.py)
    view['deletedBots'] = [{k: b.get(k) for k in ('id', 'name', 'color', 'shape', 'deletedAt')} for b in store.data.get('deletedBots') or [] if isinstance(b, dict)]  # their conversations stay on disk
    return view


# ---- Sending once: a message carries an id made by the window or the phone. If the answer to a send is lost on the way and the
# same message is sent again, the first send's result comes back instead of a second reply being started.
SEND_ONCE_SECONDS = 600
SEND_ID = re.compile(r'[A-Za-z0-9_-]{8,64}')


def send_key(target, body):
    """The key for one message to one Bot or group, or None when the sender gave no usable id (older apps)."""
    client = body.get('clientId')
    if not isinstance(client, str) or not SEND_ID.fullmatch(client): return None
    return (target, client, hashlib.sha256(str(body.get('content')).encode('utf-8', 'replace')).hexdigest())


def send_seen(app, key):
    """Lock held. What the first send of this message returned, if it was accepted within the last ten minutes."""
    sends, now = app.__dict__.setdefault('recent_sends', {}), time.monotonic()
    for old in [k for k, (until, _) in sends.items() if until < now]: sends.pop(old)
    return sends[key][1] if key and key in sends else None


def send_remember(app, key, result, seconds=SEND_ONCE_SECONDS):
    """Lock held. Only an accepted send is remembered: one that was refused can simply be tried again (unless it was refused after the
    answer 'accepted', intake.py: then asking again hears why)."""
    if key: app.__dict__.setdefault('recent_sends', {})[key] = (time.monotonic() + seconds, result)


# ---- Making once (#63): the window sends an id with what a form makes (a Bot, a group, a schedule, a note), new each time the
# form opens. Making a Bot can take a few seconds; a second press before the first answered sends the same request again and
# gets what the first one made instead of a second Bot of the same name. Requests without an id are made as before.
CREATE_ONCE_SECONDS = 120


def create_seen(handler, kind, body):
    """Lock held. What an earlier request from the same form made, while it is still there; otherwise None, and what this
    request makes is remembered when it is answered (create_done)."""
    client = body.get('clientId')
    handler.create_key = key = ('make:' + kind, client) if isinstance(client, str) and SEND_ID.fullmatch(client) else None
    made = send_seen(handler.server, key)
    item = handler.server.store.find(kind, made) if made else None
    if item: handler.noted = True  # nothing new was made: no second line in the activity record
    return item


def create_done(handler, code, result):
    """Called for every answer (lock held for the ones create_seen looked at)."""
    key, handler.create_key = getattr(handler, 'create_key', None), None
    if key and code == 201 and isinstance(result, dict) and isinstance(result.get('id'), str): send_remember(handler.server, key, result['id'], CREATE_ONCE_SECONDS)


# ---- Deleted Bots: a Bot that is deleted is kept aside with its conversations, so it can be brought back with one click.
TRASH_KEEP, TRASH_DAYS = 30, 30


def trash_bot(store, bot):
    """Lock held. Called just before a Bot is removed from the list."""
    kept = copy.deepcopy(bot); kept['deletedAt'] = NOW(); kept.pop('queue', None)  # what was waiting for it is not sent later by surprise
    kept['place'] = next((i for i, b in enumerate(store.data['bots']) if b is bot), None)  # #451④: 復原 puts it back where it was
    trash = store.data.setdefault('deletedBots', [])
    trash[:] = [b for b in trash if isinstance(b, dict) and b.get('id') != bot['id']] + [kept]
    trash_trim(store)


def trash_trim(store):
    """Lock held. Beyond the newest TRASH_KEEP, a Bot goes for good once it has been deleted for TRASH_DAYS: the window says it can be brought back."""
    trash = store.data.get('deletedBots') or []; since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=TRASH_DAYS)
    def old(bot):
        try: return datetime.datetime.fromisoformat(str(bot.get('deletedAt'))) <= since
        except (ValueError, TypeError): return True  # found in an old copy: not known when
    gone = [b for b in trash[:-TRASH_KEEP] if old(b)]; trash[:] = [b for b in trash if not any(b is x for x in gone)]
    forget_trashed_copies(store, gone)  # Zook's copies of group files in its workspace go too (#213)


def restore_bot(store, bot_id):
    """Lock held. Put a deleted Bot back, with its conversations. Its group seats and schedules were removed when it was deleted and do not return."""
    trash = store.data.get('deletedBots') or []
    kept = next((b for b in trash if b.get('id') == bot_id), None)
    if not kept or store.find('bots', bot_id): raise ValueError('找不到可以喚回的 Bot。')
    bot = copy.deepcopy(kept); bot.pop('deletedAt', None); bot.pop('queue', None)  # what was waiting then is not sent now
    if bot.pop('recovered', None): hold_in(bot)  # found in an old copy, not deleted here
    if bot.get('provider') in REMOVED_PROVIDERS: bot.update(provider='', model='', account='')  # set to a CLI Zook no longer has: the default in 設定
    if bot.get('isAdmin') and any(b.get('isAdmin') for b in store.data['bots']): bot['isAdmin'] = False  # there is one 管理員
    bot.setdefault('isAdmin', False); bot['pinned'] = False; bot['scripts'] = False  # local scripts are switched on again on purpose, if at all
    for key, value in (('enabledSkills', []), ('enabledMcp', []), ('allowCommands', True), ('persona', ''), ('webSearch', False), ('messages', [])): bot.setdefault(key, value)
    if bot.get('provider') == AUTO: auto_fix_old(store, bot)  # deleted while it was on 自動選擇: a fixed model (#359)
    elif bot.get('provider') and not P.spec(store.data, bot['provider']): bot.update(provider='', model='')
    if bot.get('account') and not find_account(bot['account']): bot['account'] = ''
    ensure_chats(bot)
    section = bot.get('section') or '我的 Bots'
    if section not in store.data['settings'].setdefault('sections', []): store.data['settings']['sections'].append(section)
    place, bots = bot.pop('place', None), store.data['bots']
    if type(place) is int and place >= 0: bots.insert(min(place, len(bots)), bot)  # from a file: anything else, or too big, goes last
    else: bots.append(bot)
    trash.remove(kept)
    return bot


def recover_deleted_bots(store):
    """Lock held, once. Bots deleted before Zook kept them aside are looked up in the older copies of the data that are still on
    this Mac, so their usage rows can show a name and they can be brought back."""
    if store.data['settings'].get('trashSeeded'): return False
    store.data['settings']['trashSeeded'] = True
    alive = {b['id'] for b in store.data['bots']} | {b.get('id') for b in store.data.get('deletedBots') or []}
    wanted = ({j['botId'] for j in store.data['jobs']} | set(store.data.get('usageArchive') or {})) - alive
    if not wanted: return True
    files = [p for p in list(store.dir.glob('swarmr*.json')) + [f for folder in backup_folders(store) for f in folder.glob('zook-*')] if p != store.path]
    def age(path):
        try: return path.stat().st_mtime
        except OSError: return 0
    for path in sorted(files, key=age, reverse=True)[:60]:  # the newest copy that still has the Bot is the closest to how it was
        if not wanted: break
        try:
            if path.is_symlink() or (backup_too_big(path) if path.name.startswith('zook-') else path.stat().st_size > MAX_BACKUP_FILE): continue
            old = backup_read(path)
        except (OSError, ValueError, UnicodeError, RecursionError, EOFError, KeyError, _zipfile.BadZipFile): continue
        for bot in (old.get('bots') if isinstance(old, dict) and isinstance(old.get('bots'), list) else []):
            if isinstance(bot, dict) and bot.get('id') in wanted and isinstance(bot.get('name'), str) and bot['name'].strip():
                wanted.discard(bot['id'])
                found = dict(copy.deepcopy(bot), deletedAt='', recovered=path.name); foreign_bot(found); hold_in(found)  # an old copy is not what this Mac allows now
                store.data.setdefault('deletedBots', []).append(found)
    trash_trim(store)
    return True
