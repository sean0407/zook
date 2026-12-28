# Skills and connector inventory, icons, schedule rules. Loaded by backend/server.py into one shared namespace.
def connector_keep_secrets(record, found):
    """Put a copied connector's keys in the Keychain. The first is the one the edit form shows; the rest are kept by name."""
    saved = []
    try:
        for index, (key, value) in enumerate(found.items()):
            ident = ID(); key_note(ident); secret_set(ident, value); saved.append(ident)
            if index == 0: record['secretName'], record['secretId'] = key, ident
            else: record['moreSecrets'][key] = ident
    except (ValueError, RuntimeError) as exc:
        for ident in saved: secret_delete(ident)
        if isinstance(exc, RuntimeError): raise  # the Keychain, not the key
        raise ValueError('這個連接器的金鑰含有鑰匙圈存不了的字元，無法複製。請改用「新增連接器」手動輸入。')


def connector_secret_ids(record):
    return [x for x in [record.get('secretId')] + list((record.get('moreSecrets') or {}).values()) if x]  # sign-in tokens are removed with oauth_logout


_discovered = {}   # home folder -> (when, what was found). Looking through every Skill folder takes seconds, so it is not redone for every message.
DISCOVER_KEEP = 30


def discovered():
    """Skills, connectors and plugins found on this Mac. Re-read at most every 30 seconds, and at once after anything is changed in Zook."""
    key = str(pathlib.Path.home()); hit = _discovered.get(key)
    if not hit or time.time() - hit[0] > DISCOVER_KEEP: hit = _discovered[key] = (time.time(), runtime_module().discover())
    return copy.deepcopy(hit[1])


def forget_discovered():
    _discovered.clear(); _followed.clear()


_skill_copy_lock = threading.Lock()  # one copy at a time: an update by hand and one that follows the source never meet


def skill_copy(source, target, expect=None, still=None):
    """expect: the stamp the copy must still have, or it is left alone (changed in the meantime). still: (lock, check) held and checked
    for the swap itself, so the Skill cannot be removed or its folder reused in between. Returns the new copy's stamp."""
    files = skill_files(source)
    if not any(relative == 'SKILL.md' for relative, _ in files): raise ValueError('這個資料夾裡沒有 SKILL.md。')
    lock, check = still or (contextlib.nullcontext(), lambda: True)
    with _skill_copy_lock:
        temp = pathlib.Path(tempfile.mkdtemp(prefix='.incoming-', dir=str(target.parent))); old = None
        try:
            for relative, path in files:
                out = temp / relative; out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(path), str(out))
            made = skill_stamp(temp)
            with lock:
                if not check() or (expect is not None and skill_stamp(target) != expect): raise ValueError('這個 Skill 剛被改過或移除。')
                if target.exists(): old = target.with_name('.old-' + ID()); os.replace(str(target), str(old))  # moved aside, not deleted first: the Skill is gone only for an instant
                os.replace(str(temp), str(target))
        except BaseException:
            if old and not target.exists(): os.replace(str(old), str(target))  # otherwise the old one stays aside rather than being lost
            shutil.rmtree(str(temp), ignore_errors=True); raise
        if old: shutil.rmtree(str(old), ignore_errors=True)
        return made


_followed, _following = {}, threading.Lock()  # data folder -> when imported Skills were last checked against their source


def skills_follow(store, data):
    """Start bringing imported Skills up to date with their source, in the background so a reply never waits. Checked at most every 30 seconds."""
    key = str(store.dir)
    if time.monotonic() - _followed.get(key, -DISCOVER_KEEP) < DISCOVER_KEEP or not _following.acquire(blocking=False): return
    _followed[key] = time.monotonic()
    found = {}  # taken now: the list is changed further once this returns
    try:
        with store.lock: off = set(store.data['settings'].get('disabledPlugins') or [])
        for item in data['skills']:
            root = data['_private']['skills'].get(item['id'], {}).get('root')
            if root and item.get('source') not in ('zook', 'builtin') and item.get('plugin') not in off:
                found.setdefault(same_name(item['name']), []).append((item.get('plugin') or item['source'], root, pathlib.Path(item.get('path') or root).parent.name))
    except Exception: _following.release(); return
    def run():
        try: skills_follow_now(store, found)
        except Exception as exc: print('Skill 依來源更新失敗：%s' % type(exc).__name__, file=sys.stderr)
        finally: _following.release()
    try: threading.Thread(target=run, daemon=True).start()
    except BaseException: _following.release(); raise


def skills_follow_now(store, found):
    """A source that moved is found again by name: the one inside the folder it came from (two or more there: left alone), or else the
    only one in the same tool. The folder counts only two levels or more under home. A changed source is copied in
    unless Zook's copy was changed since; then only the new place is remembered and the update button is offered."""
    with store.lock: mine = copy.deepcopy(store.data.get('skills') or [])
    for record in mine:
        origin = record.get('originPath')
        if not origin or not record.get('stamp') or not own_folder(record.get('folder')): continue
        if not os.path.isfile(os.path.join(origin, 'SKILL.md')):
            options = found.get(same_name(record.get('name'))) or []
            parent = pathlib.PurePath(os.path.normpath(origin)).parent
            try: deep = len(parent.relative_to(pathlib.Path.home().resolve()).parts) >= 2  # a folder of its own, like ~/Developer/<repo>; not ~/Developer itself
            except ValueError: deep = False
            near = {o for o in options if deep and pathlib.PurePath(o[1]).is_relative_to(parent)}
            picked = near if near else {o for o in options if o[0] == record.get('origin')}  # two near ones is left alone, not guessed from the tool
            if len(picked) != 1: continue
            tool, origin, folder_name = picked.pop()
            if same_name(skill_title(pathlib.Path(origin), folder_name)[0]) != same_name(record.get('name')): continue  # read again: the folder may have changed since it was listed
            record['origin'] = tool  # from now on it belongs to the tool it was found under
        stamp = skill_stamp(origin); target = store.dir / 'skills' / record['folder']
        if not stamp: continue
        change = dict(originPath=origin, **({'origin': record['origin']} if 'origin' in record else {}))
        expect = record.get('copyStamp', record['stamp'])
        if stamp != record['stamp'] and skill_stamp(target) == expect:
            alive = lambda: any(x['id'] == record['id'] and x.get('folder') == record['folder'] for x in store.data['skills'])
            try: made = skill_copy(origin, target, expect, (store.lock, alive))
            except (ValueError, OSError): continue
            change.update(stamp=stamp, copyStamp=made)
        elif origin == record['originPath']: continue
        with store.lock:
            hit = next((x for x in store.data['skills'] if x['id'] == record['id'] and x.get('folder') == record['folder']), None)
            if hit: hit.update(change); store.save()
        if hit and 'stamp' in change: log_activity(store, 'skill', '依來源更新 Skill：%s' % record.get('name', ''), by='這台 Mac')



def _key_later(data, item):
    """A built-in connector whose key cannot be read now: it is set up, only not used until it can."""
    item.update(needsSetup=False, needsKey=True, keyLater=True); data['_private']['mcp'][item['id']] = dict(transport='stdio', missingKey=KEY_LATER)


def inventory_for(store, tokens=True, testing=''):
    """Discovered Skills/MCP minus anything from disabled plugins (also removed from the private config). tokens=False leaves out the
    sign-ins that may have to be renewed over the network: enough to check a Bot's choices, not to run a reply (marked '_light')."""
    data = discovered()
    if not tokens: data['_light'] = True
    with store.lock: own = copy.deepcopy(store.data.get('connectors') or []); gmail = dict(store.data['settings'].get('gmail') or {}); shared_on = set(store.data['settings'].get('sharedMcp') or [])
    # Built-in Gmail: listed always, usable once an address and app password have been saved.
    item = {'id': GMAIL_ID, 'name': 'Gmail', 'source': 'builtin', 'transport': 'stdio', 'status': 'configured', 'gmail': True, 'address': gmail.get('address', ''),
            'needsSetup': not gmail.get('address')}
    password = secret_get(gmail['secretId']) if gmail.get('secretId') else ''
    keys = data['_private']['secrets'] = [password]  # every key taken from the Keychain here, only in memory: redactor.py takes them out of what is shown
    if gmail.get('address') and password:
        data['_private']['mcp'][GMAIL_ID] = dict(transport='stdio', command=sys.executable, args=[str(pathlib.Path(__file__).with_name('gmail_mcp.py'))],
                                                 env={'ZOOK_GMAIL_ADDRESS': gmail['address'], 'ZOOK_GMAIL_PASSWORD': password})
    elif gmail.get('address') and secret_unread(gmail.get('secretId')): _key_later(data, item)
    else: item['needsSetup'] = True
    data['mcp'].insert(1, item)
    with store.lock: google = dict(store.data['settings'].get('google') or {})
    access = (google_access(store) if tokens else 'light') if google else ''
    data['mcp'].insert(2, {'id': GOOGLE_ID, 'name': 'Google（Gmail、行事曆、雲端硬碟）', 'source': 'builtin', 'transport': 'stdio', 'status': 'configured', 'google': True,
                           'address': google.get('email', ''), 'write': bool(google.get('write')), 'needsSetup': not access, 'needsLogin': bool(google) and google_needs_login(store), 'accounts': google_accounts(store)})
    if not access and blob_unread(google.get('secretId')): _key_later(data, data['mcp'][2])
    if access and tokens:
        keys.append(access)
        data['_private']['mcp'][GOOGLE_ID] = dict(transport='stdio', command=sys.executable, args=[str(pathlib.Path(__file__).with_name('google_mcp.py'))],
                                                  env=dict({'ZOOK_GOOGLE_TOKEN': access, 'ZOOK_GOOGLE_WRITE': '1' if google.get('write') else '0'},
                                                           **({'ZOOK_GOOGLE_API': os.environ['ZOOK_GOOGLE_API']} if os.environ.get('ZOOK_GOOGLE_API') else {})))
    for record in own:  # Connectors added in Zook itself; they do not depend on any other app's settings.
        ident = 'zook:' + record['id']; secret = secret_get(record['secretId']) if record.get('secretId') else ''; keys.append(secret)
        if record['transport'] == 'stdio':
            parts = shlex.split(record['command'])
            config = dict(transport='stdio', command=parts[0], args=parts[1:], env=dict(record.get('env') or {}))
            if secret and record.get('secretName'): config['env'][record['secretName']] = secret
        else:
            config = dict(transport='http', url=record['url'], headers=dict(record.get('headers') or {}))
            if secret: config['headers']['Authorization'] = 'Bearer ' + secret
            elif record.get('oauth') and tokens and (ident in shared_on or ident == testing):  # a sign-in is refreshed only for a connector the user turned on here, or is testing (#303: tested before it is on)
                access = oauth_access(store, record)
                if access: config['headers']['Authorization'] = 'Bearer ' + access; keys.append(access)
            config['noCredentials'] = 'Authorization' not in config['headers']  # nothing to be refused: it has simply never been signed in
        values = connector_values(record); keys += values.values()  # typed into its settings (connkeys.py)
        waiting = connector_open(config, values)
        waiting = waiting or bool(record.get('secretName')) and not secret  # brought in from a pack: the key has not been pasted yet
        for key, sid in (record.get('moreSecrets') or {}).items():
            value = secret_get(sid) if sid else ''; keys.append(value)
            if value and record['transport'] == 'stdio': config['env'][key] = value
            elif not value: waiting = True
        later = keys_unread(record) or bool(config.get('noCredentials')) and blob_unread((record.get('oauth') or {}).get('secretId')); waiting = waiting or later
        if waiting: config['missingKey'] = KEY_LATER if later else KEY_GONE  # never started or reached without its key, or with a mark in its place (runtime.py)
        data['_private']['mcp'][ident] = config
        data['mcp'].insert(3 + own.index(record), {'id': ident, 'name': record['name'], 'source': 'zook', 'transport': record['transport'], 'status': 'configured',
                            'editable': True, 'config': connector_view(record), 'needsKey': waiting, 'keyLater': later, 'icon': catalog_icon_for_url(record.get('url')) if record['transport'] == 'http' else None,
                            'canLogin': record['transport'] == 'http' and not record.get('secretName') and not secret,
                            'signedIn': bool(record.get('oauth')) and not oauth_needs_login(store, record['id']),
                            'needsLogin': bool(record.get('oauth')) and oauth_needs_login(store, record['id']), 'accounts': oauth_accounts(record)})
    copied = {record.get('origin') for record in own if record.get('origin')}
    for item in data['mcp']:
        if item['id'] in copied: item['copied'] = True  # Zook now has its own copy, so this one is no longer handed to Bots
        elif item.get('source') in ('codex', 'claude'): item['copyable'] = True
        if item.get('source') != 'builtin': item['about'] = catalog_about(item.get('name'), (item.get('config') or {}).get('url', ''))
    skills_follow(store, data)
    with store.lock: mine = copy.deepcopy(store.data.get('skills') or [])
    names = set()
    for record in mine:  # Skills kept in Zook's own folder; they stay even when the tool they came from is removed
        if not own_folder(record.get('folder')): continue
        root = store.dir / 'skills' / record['folder']
        if not (root / 'SKILL.md').is_file(): continue
        name, description = skill_title(root, record['name']); ident = ZOOK_SKILL + record['id']
        data['_private']['skills'][ident] = {'path': str(root / 'SKILL.md'), 'root': str(root), 'shared': record.get('origin') == 'shared'}
        data['skills'].append({'id': ident, 'name': name, 'description': description[:1500], 'path': str(root / 'SKILL.md'), 'source': 'zook', 'origin': record.get('origin', ''), 'removable': True,
                               'editable': not record.get('originPath')})  # written in Zook (by hand, a template, a pack); an imported one follows its source
        names.add(same_name(name))
    for item in data['skills']:
        if item['source'] != 'zook' and same_name(item['name']) in names: item['imported'] = True
    data['skills'].sort(key=lambda x: (x['name'].lower(), x['id']))
    with store.lock: off = set(store.data['settings'].get('disabledPlugins') or [])
    for plugin in data.get('plugins', []): plugin['enabled'] = plugin['id'] not in off
    for key in ('skills', 'mcp'):
        drop = {x['id'] for x in data[key] if x.get('plugin') in off}
        data[key] = [x for x in data[key] if x['id'] not in drop]
        for ident in drop: data['_private'][key].pop(ident, None)
    return data


# Official icons come from apps already installed on this Mac (or icon files shipped inside a plugin).
# Nothing is downloaded; items without a match keep their letter badge.
_APPS = [pathlib.Path('/Applications'), pathlib.Path.home() / 'Applications', pathlib.Path.home() / 'Applications/Chrome Apps.localized']
ICON_APPS = {'word': 'Microsoft Word', 'excel': 'Microsoft Excel', 'powerpoint': 'Microsoft PowerPoint', 'outlook': 'Microsoft Outlook',
             'onenote': 'Microsoft OneNote', 'gdocs': 'Google Docs', 'gsheets': 'Google Sheets', 'gslides': 'Google Slides', 'gdrive': 'Google Drive',
             'zoom': 'zoom.us', 'obsidian': 'Obsidian', 'telegram': 'Telegram', 'claude': 'Claude', 'chatgpt': 'ChatGPT', 'grok': 'Grok Bot'}
# Official icons bundled with Zook (frontend/icons), downloaded once from each vendor's own site.
BUNDLED_ICONS = {'gmail', 'gcalendar', 'gchat', 'gcontacts', 'notebooklm', 'gemini', 'perplexity', 'asana', 'nodejs'}
ICON_RULES = [('gmail', r'gmail'), ('gcalendar', r'google ?calendar|gcal'), ('gchat', r'google ?chat'), ('gcontacts', r'google ?(people|contacts)'),
              ('notebooklm', r'notebooklm'), ('gemini', r'gemini'), ('perplexity', r'perplexity'), ('asana', r'asana'), ('nodejs', r'\bnode(js|_repl|\b)'),
              ('figma', r'figma'), ('gdocs', r'google ?docs|gdocs'), ('gsheets', r'google ?sheets|gsheets'),
              ('gslides', r'google ?slides|logi-slide|gslides'), ('gdrive', r'gdrive|google ?drive'), ('word', r'\bdocx\b|\bword\b'),
              ('excel', r'\bxlsx\b|\bexcel\b'), ('powerpoint', r'pptx|powerpoint'), ('outlook', r'outlook'), ('onenote', r'onenote'),
              ('zoom', r'\bzoom\b'), ('obsidian', r'obsidian'), ('telegram', r'telegram')]


def icon_source(key):
    if key == 'figma':
        found = sorted(pathlib.Path.home().glob('.claude/plugins/cache/*/figma/*/Figma Icon (Full-color).svg'))
        return found[-1] if found else None
    name = ICON_APPS.get(key)
    if not name: return None
    return next((d / (name + '.app') for d in _APPS if (d / (name + '.app')).is_dir()), None)


def icon_tool():
    env = os.environ.get('ZOOK_ICON_TOOL')
    if env: return pathlib.Path(env)
    return pathlib.Path(__file__).resolve().parents[2] / 'MacOS' / 'zook-icon'


_icon_keys = {}


def icon_for(name):
    text = str(name or '').lower()
    key = next((k for k, pattern in ICON_RULES if re.search(pattern, text)), None)
    if not key: return None
    if key in BUNDLED_ICONS: return '/icons/%s.png' % key
    if key not in _icon_keys: _icon_keys[key] = bool(icon_source(key)) and icon_tool().is_file()
    return '/api/icons/' + key if _icon_keys[key] else None


def icon_png(store, key):
    """PNG bytes for a known icon key, rendered once and cached in the data folder."""
    if key not in ICON_APPS and key != 'figma': return None
    cache = store.dir / 'icons'; cache.mkdir(exist_ok=True, mode=0o700)
    out = cache / (key + '.png')
    if not out.is_file():
        source, tool = icon_source(key), icon_tool()
        if not source or not tool.is_file(): return None
        try: subprocess.run([str(tool), str(source), str(out), '128'], timeout=20, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (subprocess.SubprocessError, OSError): return None
    try: return out.read_bytes()
    except OSError: return None


def integrations(store):
    data = inventory_for(store)
    with store.lock: on = set(store.data['settings'].get('sharedMcp') or []); records = {ZOOK_SKILL + x['id']: dict(x) for x in store.data.get('skills') or []}
    connectors = [(re.sub(r'[^a-z0-9]', '', m['name'].lower()), m['id'] in on and not (m.get('needsSetup') or m.get('needsKey') or m.get('copied'))) for m in data['mcp']]
    for item in data['skills']:
        if item.get('imported'): continue
        notes = skill_notes(data['_private']['skills'].get(item['id'], {}).get('path', ''), connectors)
        if notes: item['notes'] = notes
        record = records.get(item['id'])
        if record and record.get('originPath') and record.get('stamp') and os.path.isfile(os.path.join(record['originPath'], 'SKILL.md')):
            item['canUpdate'] = skill_stamp(record['originPath']) != record['stamp']
    with_icons = lambda items, field: [dict(x, icon=x.get('icon') or icon_for(x.get(field)) or icon_for(x.get('plugin', '')) ) for x in items]
    return dict(skills=with_icons(data['skills'], 'name'), mcp=with_icons(data['mcp'], 'name'), plugins=with_icons(data.get('plugins', []), 'displayName'), providers=provider_info())


def validate_selection(bot, inventory):
    for field, key in [('enabledMcp', 'mcp')]:
        values = bot.get(field, [])
        ids = {x['id'] for x in inventory[key]}
        if not isinstance(values, list) or len(values) > 100 or any(not isinstance(x, str) or x not in ids for x in values) or len(set(values)) != len(values):
            raise ValueError('所選整合項目不存在或重複：' + field)
    if not isinstance(bot.get('allowCommands', False), bool): raise ValueError('allowCommands 無效。')


def clean_model(value):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', value) else None


def normalize_models(items, source):
    result, seen = [], set()
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or item.get('hidden') is True or item.get('visibility') in ('hide', 'hidden'): continue
        mid = clean_model(item.get('id') or item.get('slug') or item.get('model'))
        if not mid or mid in seen: continue
        name = item.get('displayName') or item.get('display_name') or mid
        if not isinstance(name, str) or len(name) > 128 or not re.fullmatch(r'[\w .:/()+-]+', name): name = mid
        result.append(dict(id=mid, name=name, source=source)); seen.add(mid)
    return result


def codex_models_cli(binary):
    # model/list reads metadata only; no model generation or conversation is started.
    result = codex_rpc(binary, 'model/list', {'limit': 100, 'includeHidden': False})
    return normalize_models(result.get('data', []) if isinstance(result, dict) else [], 'cli')


def codex_rpc(binary, method, params, env=None):
    """One read-only JSON-RPC call to a short-lived `codex app-server`."""
    proc = subprocess.Popen([binary, 'app-server', '--listen', 'stdio://'], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True, env=env)
    messages = queue.Queue(maxsize=128)
    def read_output():
        try:
            for line in proc.stdout:
                if len(line) > MAX_BODY: break
                try: messages.put_nowait(json.loads(line))
                except (ValueError, queue.Full): break
        except (OSError, ValueError): pass
    threading.Thread(target=read_output, daemon=True).start()
    def send(message):
        proc.stdin.write((json.dumps(message)+'\n').encode()); proc.stdin.flush()
    def response(request_id, timeout=7):
        deadline = __import__('time').monotonic() + timeout
        while True:
            remaining = deadline - __import__('time').monotonic()
            if remaining <= 0: raise TimeoutError()
            try: item = messages.get(timeout=min(remaining, 0.2))
            except queue.Empty:
                if proc.poll() is not None and messages.empty(): raise TimeoutError()
                continue
            if isinstance(item, dict) and item.get('id') == request_id:
                if 'error' in item: raise ValueError('model request failed')
                return item.get('result')
    try:
        send({'jsonrpc':'2.0','id':1,'method':'initialize','params':{'clientInfo':{'name':'swarmr','version':'1.0.0'}}})
        response(1)
        send({'jsonrpc':'2.0','method':'initialized','params':{}})
        send({'jsonrpc':'2.0','id':2,'method':method,'params':params})
        return response(2)
    finally:
        try: os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError: pass
        try: proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            try: os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            try: proc.wait(timeout=1)
            except subprocess.TimeoutExpired: pass
        try: os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        if proc.stdin: proc.stdin.close()
        if proc.stdout: proc.stdout.close()


# Claude's short names for its newest models, shown in plain words (#75).
CLAUDE_ALIASES = {'opus': 'Opus（最強）', 'sonnet': 'Sonnet（均衡）', 'haiku': 'Haiku（最快）'}


def model_list(provider):
    binary = find_cli(provider); models = []; source = 'none'
    s = P.spec(_active['data'], provider) or {}
    if s.get('kind') == 'grok':
        if binary:
            try:
                out = subprocess.run([binary, 'models'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=20).stdout
                models = [dict(id=m, name=m, source='cli') for m in P.parse_grok_models(ANSI.sub('', out.decode('utf-8', 'replace'))) if clean_model(m)]
            except (OSError, subprocess.SubprocessError): pass
        source = 'cli' if models else 'none'
        note = '清單來自這台 Mac 上的 Grok。' if models else '讀不到 Grok 的型號清單，請確認已安裝 Grok。'
        return dict(provider=provider, models=models, source=source, status='available' if models else 'unavailable', note=note, detectedAt=NOW())
    if s.get('kind') == 'antigravity':
        if binary:
            try:
                out = subprocess.run([binary, 'models'], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=25).stdout.decode('utf-8', 'replace')
                for line in ANSI.sub('', out).splitlines():
                    parts = line.strip().split('\t')
                    if len(parts) == 2 and clean_model(parts[0]): models.append(dict(id=parts[0], name=parts[1], source='cli'))
            except (OSError, subprocess.SubprocessError): pass
        return dict(provider=provider, models=models, source='cli' if models else 'none', status='available' if models else 'unavailable',
                    note='清單來自這台 Mac 上的 Antigravity。' if models else '讀不到 Antigravity 的型號清單，請確認已登入 Antigravity。', detectedAt=NOW())
    if s.get('kind') == 'cursor':
        if binary:
            try: models = cursor_models(binary, _active['dir'])
            except (OSError, subprocess.SubprocessError): pass
        return dict(provider=provider, models=models, source='cli' if models else 'none', status='available' if models else 'unavailable',
                    note='清單來自你的 Cursor，能用哪些看你的 Cursor 方案。' if models else '讀不到 Cursor 的型號清單，請確認已登入 Cursor。', detectedAt=NOW())
    if s.get('kind') == 'generic':
        names = s.get('model_names') or {}
        models = [dict(id=m, name=names.get(m, m), source='config') for m in s.get('models', []) if clean_model(m)]
        note = '常用的型號。' if models else '這一家沒有型號清單，會用它建議的。'
        return dict(provider=provider, models=models, source='config' if models else 'none', status='available' if models else 'unavailable', note=note, detectedAt=NOW())
    if provider == 'codex':
        if binary:
            try: models = codex_models_cli(binary)
            except (OSError, ValueError, TimeoutError, BrokenPipeError): pass
        if models: source = 'cli'; note = '清單來自這台 Mac 上的 Codex；有些型號要看你的方案能不能用。'
        else:
            try:
                cache = pathlib.Path.home()/'.codex/models_cache.json'
                if cache.stat().st_size > 8 * 1024 * 1024: raise ValueError()
                data = json.loads(cache.read_text(encoding='utf-8'))
                models = normalize_models(data.get('models', []) if isinstance(data, dict) else [], 'cache')
            except (OSError, UnicodeError, ValueError): pass
            if models: source = 'cache'; note = '清單來自上次記下的資料；有些型號要看你的方案能不能用。'
            else: note = '讀不到 Codex 的型號清單，請確認 Codex 已安裝並登入。'
    else:
        aliases = []
        if binary:
            try:
                help_result = subprocess.run([binary, '--help'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=4, check=True)
                help_text = help_result.stdout[:131072].decode('utf-8', errors='replace')
                example = re.search(r"an alias for the latest model.*?model's full name", help_text, re.S)
                if example: aliases = re.findall(r"'([A-Za-z0-9_-]+)'", example.group(0))
            except (OSError, subprocess.SubprocessError): pass
        if not aliases and s.get('kind') == 'claude': aliases = list(CLAUDE_ALIASES)  # its --help wording changes between versions; these names keep working
        models = [dict(id=x, name=CLAUDE_ALIASES.get(x, x), source='alias') for x in dict.fromkeys(aliases) if clean_model(x)]
        seen = {x['id'] for x in models}
        files = []
        for f in glob.iglob(str(pathlib.Path.home()/'.claude/projects/*/*.jsonl')):
            try: files.append((os.path.getmtime(f), f))
            except OSError: pass
        files.sort(reverse=True); consumed = 0
        for _, filename in files[:50]:
            try:
                if os.path.getsize(filename) > 2*1024*1024: continue
                with open(filename, encoding='utf-8') as f:
                    for line in f:
                        consumed += len(line)
                        if consumed > 5*1024*1024: break
                        try: event = json.loads(line)
                        except ValueError: continue
                        if not isinstance(event, dict) or event.get('type') != 'assistant': continue
                        message = event.get('message'); message = message if isinstance(message, dict) else {}
                        mid = clean_model(message.get('model'))
                        if mid and mid not in seen and mid != '<synthetic>':
                            models.append(dict(id=mid, name=mid, source='cache')); seen.add(mid)
                if consumed > 5*1024*1024: break
            except (OSError, UnicodeError): continue
        source = 'alias' if aliases else ('cache' if models else 'none')
        note = '常用的型號，加上你最近用過的；能用哪些看你的方案。' if models else '讀不到 Claude 的型號，請確認 Claude 已安裝。'
    return dict(provider=provider, models=models, source=source, status='available' if models else 'unavailable', note=note, detectedAt=NOW())


class Busy(Exception): pass
class NotReady(Busy): pass  # a Bot still being prepared (#374, core.bot_model)


SCHEDULE_WEEKLY = dict(daily=range(7), weekdays=range(5), mon=[0], tue=[1], wed=[2], thu=[3], fri=[4], sat=[5], sun=[6])
SCHEDULE_REPEATS = set(SCHEDULE_WEEKLY) | {'once', 'hourly', 'monthly'}


def schedule_fields(store, body, record):
    """Check and apply what the schedule form sends. Times are the Mac's local time."""
    timing = lambda: (record.get('time'), record.get('repeat'), record.get('date'), record.get('day'), bool(record.get('on')))
    before = timing()
    # A schedule talks to one Bot or one group, never both.
    if body.get('groupId'):
        if not store.find('groups', body['groupId']): raise ValueError('找不到這個群組。')
        record.update(groupId=body['groupId'], botId='')
    elif body.get('botId') or 'botId' in body:
        if not store.find('bots', body['botId']): raise ValueError('找不到這個 Bot。')
        record.update(botId=body['botId'], groupId='')
    if 'content' in body:
        if not isinstance(body['content'], str) or not body['content'].strip() or len(body['content']) > 30000: raise ValueError('請填寫要 Bot 做的事。')
        record['content'] = body['content'].strip()
    if 'name' in body:  # may be empty: the list then shows the first words of what it does
        if not isinstance(body['name'], str) or len(body['name'].strip()) > SCHEDULE_NAME_MAX: raise ValueError('名稱最多 %d 個字。' % SCHEDULE_NAME_MAX)
        record['name'] = body['name'].strip()
    if 'time' in body:
        if not isinstance(body['time'], str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', body['time']): raise ValueError('時間格式無效。')
        record['time'] = body['time']
    if 'repeat' in body:
        if not isinstance(body['repeat'], str) or body['repeat'] not in SCHEDULE_REPEATS: raise ValueError('重複方式無效。')
        record['repeat'] = body['repeat']
    if 'date' in body:
        try: record['date'] = datetime.datetime.strptime(str(body['date']), '%Y-%m-%d').strftime('%Y-%m-%d')
        except ValueError: raise ValueError('日期無效。')
    if 'day' in body:
        if type(body['day']) is not int or not 1 <= body['day'] <= 31: raise ValueError('每月的日期無效。')
        record['day'] = body['day']
    for key in ('on', 'catchUp', 'quiet'):
        if key in body:
            if not isinstance(body[key], bool): raise ValueError('設定無效。')
            record[key] = body[key]
    if body.get('on') is True and record.get('groupId') and not store.find('groups', record['groupId']):  # #452: paused because its group is gone
        raise ValueError('這個排程的群組已刪除，請改選 Bot 或群組。')
    if body.get('on') is True and record.get('botId') and not store.find('bots', record['botId']) and not store.find('groups', record.get('groupId')):  # #440: paused because its Bot is gone
        raise ValueError('這個排程的 Bot 已刪除，請先喚回或改選 Bot。')
    if not (record.get('botId') or record.get('groupId')) or not record.get('content') or not record.get('time'): raise ValueError('請選擇 Bot 或群組、填寫內容和時間。')
    now = datetime.datetime.now()
    if record.get('on') and not schedule_time_ok(record): raise ValueError('請重新選擇時間和重複方式。')  # saved by something that broke it
    restart = 'since' not in record or timing() != before and bool(record.get('on') or before[-1])  # a new name or wording leaves the run it is waiting for alone
    if record.get('repeat') == 'monthly' and not record.get('day'): raise ValueError('請選擇每月幾號。')
    if record.get('repeat') == 'once':
        if not record.get('date'): raise ValueError('請選擇日期。')
        if record.get('on') and restart and datetime.datetime.strptime(record['date'] + ' ' + record['time'], '%Y-%m-%d %H:%M') <= now:
            raise ValueError('這個時間已經過了，請改日期或時間。')
    if record.get('on'): record.pop('done', None)
    if restart: record['since'] = now.isoformat(); record.pop('held', None); record.pop('watchLoop', None)  # only times after this moment count
    return record


def schedule_time_ok(item):
    """Whether a saved schedule's time can be read at all."""
    if not isinstance(item.get('time'), str) or not re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', item['time']): return False
    if not isinstance(item.get('repeat') or '', str) or item.get('repeat') and item['repeat'] not in SCHEDULE_REPEATS: return False
    return isinstance(item.get('since', ''), str) and (item.get('repeat') != 'monthly' or type(item.get('day') or 1) is int and 1 <= (item.get('day') or 1) <= 31)


SCHEDULE_HISTORY = 20
SCHEDULE_NAME_MAX = 60
SCHEDULE_TITLE_WORDS = 18


def schedule_title(item):
    """What a schedule is called: its name, or the first words of what it does (also frontend/js/20-models.js scheduleTitle)."""
    if (item.get('name') or '').strip(): return item['name'].strip()
    text = re.sub(r'\s+', ' ', re.sub(r'[*_`>#|]+', '', item.get('content') or '')).strip()
    return text if len(text) <= SCHEDULE_TITLE_WORDS else text[:SCHEDULE_TITLE_WORDS] + '…'
MAX_SCHEDULES = 50
SCHEDULE_TOOLS = ('zook_create_schedule', 'zook_update_schedule', 'zook_delete_schedule')
REPEAT_NAMES = dict(daily='每天', weekdays='週一到週五', mon='每週一', tue='每週二', wed='每週三', thu='每週四', fri='每週五', sat='每週六', sun='每週日',
                    hourly='每小時', monthly='每月', once='只一次')


def schedule_when(item):
    """When a schedule runs, in words."""
    repeat, at = item.get('repeat'), item.get('time') or ''
    if trigger_when(item): return trigger_when(item)
    if repeat == 'hourly': return '每小時的 %s 分' % at[3:]
    if repeat == 'monthly': return '每月 %s 號 %s' % (item.get('day'), at)
    if repeat == 'once': return '%s %s（只一次）' % (_once_day(item.get('date')), at)  # #77④: with its weekday
    return '%s %s' % (REPEAT_NAMES.get(repeat, '每天'), at)


def _once_day(date):
    try: return day_label(datetime.datetime.strptime(str(date), '%Y-%m-%d').date())
    except ValueError: return str(date or '')


def schedule_target_name(store, item):
    found = store.find('groups', item['groupId']) if item.get('groupId') else store.find('bots', item.get('botId'))
    return found['name'] if found else '已刪除的對象'


def schedule_tool_body(store, bot, group_id, args, creating):
    """What a Bot's schedule tool asks for, in the shape the schedule form sends. Lock held."""
    body = {}
    target = str(args.get('target') or '').strip()
    if target:
        bots = [b for b in store.data['bots'] if b['name'].strip().lower() == target.lower()]
        groups = [g for g in store.data['groups'] if g['name'].strip().lower() == target.lower()]
        if bots and groups: raise RuntimeError('「%s」同時是 Bot 和群組的名稱，請說清楚是哪一個。' % target)
        if not bots and not groups: raise RuntimeError('找不到名為「%s」的 Bot 或群組。' % target)
        body['groupId' if groups else 'botId'] = (groups or bots)[0]['id']
    elif creating:  # by default: the conversation the request came from
        body['groupId' if group_id else 'botId'] = group_id or bot['id']
    for key in ('name', 'content', 'repeat', 'time', 'date'):
        if key in args: body[key] = args[key]
    if 'day' in args:
        try: body['day'] = int(str(args['day']).strip())
        except ValueError: raise RuntimeError('day 要是 1 到 31 的數字。')
    if 'enabled' in args:
        if args['enabled'] not in ('on', 'off'): raise RuntimeError('enabled 只能是 on 或 off。')
        body['on'] = args['enabled'] == 'on'
    return body


def shortened(text, limit):
    """Text for a card, cut at the limit and saying so: a sentence cut short never reads as a whole one."""
    text = str(text or '')
    return text if len(text) <= limit else '%s…（還有 %d 字，請看詳細內容）' % (text[:limit], len(text) - limit)


def describe_schedule_call(store, bot, group_id, name, args):
    """The approval card's sentence for a schedule tool: what will be created, changed or deleted."""
    try:
        if name == 'zook_create_schedule':
            body = schedule_tool_body(store, bot, group_id, args, True)
            item = dict(body, groupId=body.get('groupId', ''), botId=body.get('botId', ''))
            return '建立排程%s：%s，在「%s」執行「%s」' % ('「%s」' % shortened(str(args['name']).strip(), 60) if str(args.get('name') or '').strip() else '', schedule_when(item), schedule_target_name(store, item), shortened(args.get('content'), 200))
        item = store.find('schedules', args.get('schedule_id'))
        if not item: return '修改排程' if name == 'zook_update_schedule' else '刪除排程'
        what = '「%s」（%s）' % (shortened(item.get('content'), 40), schedule_when(item))
        if (item.get('name') or '').strip(): what = '「%s」' % item['name'].strip() + what
        if name == 'zook_delete_schedule': return '刪除排程' + what
        body = schedule_tool_body(store, bot, group_id, args, False)
        after = dict(item, **{k: v for k, v in body.items() if k in ('repeat', 'time', 'date', 'day')})
        changes = []
        if schedule_when(after) != schedule_when(item): changes.append('改成' + schedule_when(after))
        if 'name' in body: changes.append('名稱改成「%s」' % shortened(body['name'], 60))
        if 'content' in body: changes.append('內容改成「%s」' % shortened(body['content'], 200))
        if 'botId' in body or 'groupId' in body: changes.append('對象改成「%s」' % schedule_target_name(store, dict(groupId=body.get('groupId', ''), botId=body.get('botId', ''))))
        if 'on' in body: changes.append('啟用' if body['on'] else '停用')
        return '修改排程' + what + ('，' + '、'.join(changes) if changes else '')
    except (RuntimeError, ValueError, TypeError, KeyError):
        return {'zook_create_schedule': '建立排程', 'zook_update_schedule': '修改排程'}.get(name, '刪除排程')


def schedule_instructions():
    now = datetime.datetime.now()
    return ('\n排程：使用者要你在固定時間、定期或之後某個時間做事時，用 zook_create_schedule 建立排程，不要說你做不到；Zook 會先請使用者核准。'
            '在群組裡沒有指定對象時，排程建給這個群組。用 zook_list_schedules 查看現有排程，zook_update_schedule、zook_delete_schedule 修改或刪除。'
            '現在是這台 Mac 的 %s（週%s），時間一律用這台 Mac 的時間。' % (now.strftime('%Y-%m-%d %H:%M'), '一二三四五六日'[now.weekday()]))
MAX_NOTICES = 100


def schedule_approval_wait():
    try: return float(os.environ.get('ZOOK_SCHEDULE_APPROVAL_WAIT') or SCHEDULE_APPROVAL_WAIT)
    except ValueError: return SCHEDULE_APPROVAL_WAIT


def tool_wait(scheduled):
    """How long a CLI waits on one Zook tool call: the approval wait plus room for the tool itself."""
    return int(schedule_approval_wait() + 600) if scheduled else APPROVAL_TIMEOUT + 60


def describe_send(label, args):
    """The approval card's sentence for sending mail: who gets it and the subject."""
    if str(label or '').lower().replace('-', '_') not in SEND_TOOLS or not isinstance(args, dict) or not args.get('to'): return None
    text = '寄信給 %s' % _people(args['to'])
    for key, name in (('cc', '副本'), ('bcc', '密件副本')):
        if args.get(key): text += '，%s %s' % (name, _people(args[key]))
    return text + '，主旨「%s」%s' % (shortened(args.get('subject'), 80), '，內容開頭：' + shortened(re.sub(r'\s+', ' ', str(args['body'])), 80) if args.get('body') else '')


def _people(value, most=10):
    """Every address, so nobody is added out of sight; a very long list says how many more there are."""
    people = [str(x) for x in (value if isinstance(value, list) else [value] if value else [])]
    return '、'.join(people[:most]) + ('，以及另外 %d 位' % (len(people) - most) if len(people) > most else '')


def describe_write(label, args):
    """The approval card's sentence for Google's calendar and Drive changes, so a phone shows what is being approved."""
    name = str(label or '').lower(); args = args if isinstance(args, dict) else {}
    short = lambda key, n=60: shortened(args.get(key), n)
    if name == 'calendar_create':
        return '建立行程「%s」，%s 到 %s%s%s' % (short('title'), short('start', 25), short('end', 25), '，地點 ' + short('location', 40) if args.get('location') else '', '，邀請 ' + _people(args['attendees']) if args.get('attendees') else '')
    if name == 'calendar_update':
        changes = ['%s 改成「%s」' % (n, short(k, 40)) for k, n in (('title', '標題'), ('start', '開始'), ('end', '結束'), ('location', '地點'), ('description', '說明')) if args.get(k) is not None]
        if args.get('attendees') is not None: changes.append('與會者改成 ' + (_people(args['attendees']) or '沒有人'))
        return '修改行程（編號 %s）：%s' % (short('event_id', 40), '、'.join(changes) or '沒有指定要改什麼')
    if name == 'drive_upload': return '上傳檔案「%s」到 Google 雲端硬碟（%d 字）' % (short('name'), len(str(args.get('content') or '')))
    if name == 'drive_update': return '覆寫 Google 雲端硬碟上的檔案（編號 %s，%d 字）' % (short('file_id', 60), len(str(args.get('content') or '')))
    return None


def first_sentence(text, limit=120):
    """The first sentence of a reply, without Markdown marks, for a notification."""
    for line in re.sub(r'[*_`>#|]+', '', text or '').splitlines():
        line = line.strip(' -•\t')
        if not line: continue
        found = re.match(r'(.+?(?:[。！？!?]|\.(?=\s|$)))', line)
        line = found.group(1) if found else line
        return line if len(line) <= limit else line[:limit - 1] + '…'
    return ''


def schedule_add_run(item, run):
    """Keep the schedule's most recent runs: when, how it went and where the conversation is."""
    run = dict(run, id=ID(), at=NOW())
    item['runs'] = ((item.get('runs') or []) + [run])[-SCHEDULE_HISTORY:]
    return run


def schedule_last_due(item, now):
    """The most recent moment this schedule was meant to run, at or before now (local time)."""
    hour, minute = int(item['time'][:2]), int(item['time'][3:])
    repeat = item.get('repeat')
    if repeat == 'hourly':
        moment = now.replace(minute=minute, second=0, microsecond=0)
        return moment if moment <= now else moment - datetime.timedelta(hours=1)
    if repeat == 'once':
        try: moment = datetime.datetime.strptime('%s %s' % (item.get('date'), item['time']), '%Y-%m-%d %H:%M')
        except ValueError: return None
        return moment if moment <= now else None
    if repeat == 'monthly':
        year, month = now.year, now.month
        for _ in range(2):
            moment = datetime.datetime(year, month, min(int(item.get('day') or 1), calendar.monthrange(year, month)[1]), hour, minute)
            if moment <= now: return moment
            year, month = (year, month - 1) if month > 1 else (year - 1, 12)
        return None
    days = SCHEDULE_WEEKLY.get(repeat, range(7))
    for back in range(8):
        moment = (now - datetime.timedelta(days=back)).replace(hour=hour, minute=minute, second=0, microsecond=0)
        if moment <= now and moment.weekday() in days: return moment
    return None


