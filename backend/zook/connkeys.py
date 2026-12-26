# Connectors keep no key in the data: a key typed into the command, the address or an environment variable goes to the Keychain and
# the data has a mark, 【已存金鑰1】, in its place. Also what must happen once when asked for several times together.
# Loaded by backend/server.py into one shared namespace.
_flow_lock = threading.Lock()


def flow_start(flows, key, make):
    """Start an install or a sign-in unless one is running for this key; None when there is one, so 取消 always stops the only one."""
    with _flow_lock:
        if flows.get(key) and flows[key].state == 'running': return None
        flows[key] = make()
        return flows[key]


def gmail_keep(store, address, password):
    """Save the Gmail account. The password goes under a new Keychain id; the one it replaces is deleted once this is saved."""
    ident = ID(); secret_set(ident, password)
    with store.lock:
        st = store.data['settings']; before, shared = st.get('gmail'), st.get('sharedMcp')
        st['gmail'] = dict(address=address, secretId=ident)
        st['sharedMcp'] = list(dict.fromkeys((shared or []) + [GMAIL_ID]))
        try: store.save()
        except Exception as exc:
            st['sharedMcp'] = shared
            if before: st['gmail'] = before
            else: st.pop('gmail')
            secret_drop(ident)
            if isinstance(exc, OSError): raise RuntimeError('沒有連接：無法儲存設定，請確認磁碟還有空間。')
            raise
    if (before or {}).get('secretId'): secret_drop(before['secretId'])


# ---- Keys inside a connector's settings
KEY_MARK = re.compile(r'【已存金鑰(\d{1,9})】')
_KEY_NAME = re.compile(r'(?i)token|passw(?:or)?d|passphrase|pwd|secret|authorization|(?:api|access|private|auth)[_-]?key|credential|cookie|(?:^|[_.-])(?:key|pat|pass|auth|sig|signature)$')
_KEY_NOT = re.compile(r'(?i)^-*(?:no|disable|enable|skip|use)[_-]|tokens$|tokens?[_-]?(?:limit|count|budget|type)$|[_-](?:file|path|dir|url|name)$')  # --no-auth, MAX_TOKENS, TOKEN_LIMIT, SECRET_NAME
_KEY_PLAIN = re.compile(r'(?i)true|false|yes|no|on|off|none|null|\$\{?\w+\}?|\{\w+\}')  # nor a name to be filled in: $TOKEN, {prompt}
_KEY_PARTS = (  # (before)(the key); a named group n must be the name of a key
    re.compile(r'(://[^/\s:@]*:)([^/\s@]+)(?=@)'),
    re.compile(r'((?P<n>[A-Za-z0-9_.-]+)\s*:\s*(?:(?:bearer|basic|token)\s+)?)(?!//)([^\s"\'][^"\'\n]*)', re.I),  # a header, to its end
    re.compile(r'(\bbearer\s+)([A-Za-z0-9._~+/=-]{8,})', re.I),
    re.compile(r'((?P<n>[A-Za-z0-9_.-]+)=)([^\s&#"\']+)'),  # NAME=value, --name=value, ?name=value
    re.compile(r'()((?<![A-Za-z0-9_-])(?:(?:sk|pk|rk|xai|ghp|gho|ghs|glpat|hf|xox[abprs])[-_][-_A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,}|AIza[-_A-Za-z0-9]{12,}|AKIA[0-9A-Z]{12,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{4,}))'))


def key_named(name): return bool(_KEY_NAME.search(name)) and not _KEY_NOT.search(name)


def _keys_out(text, put):
    """The text with each key in it given to put(), which says what stands there instead."""
    def swap(found):
        name, value = found.groupdict().get('n'), found.group(found.re.groups)
        return found.group(0) if (name is not None and not key_named(name)) or _KEY_PLAIN.fullmatch(value) else found.group(1) + put(value)
    for part in _KEY_PARTS: text = part.sub(swap, text)
    return text


def command_keys_out(command, put):
    """A command line with the keys in it swapped by put(): --api-key VALUE, --token=VALUE, NAME=VALUE, a header, an address."""
    try: words = shlex.split(command)
    except ValueError: return _keys_out(command, put)
    out, swaps, flag, before = [], [], '', ''
    def note(value):
        mark = put(value); swaps.append((value, mark)); return mark
    for word in words:
        whole = re.fullmatch(r'(-{0,2}([A-Za-z0-9_.-]+)=)(.+)', word, re.S)
        if flag and not word.startswith('-') and not _KEY_PLAIN.fullmatch(word): new = note(word)
        elif whole and not re.fullmatch(r'-\w*c', before) and key_named(whole.group(2)) and not _KEY_PLAIN.fullmatch(whole.group(3)): new = whole.group(1) + note(whole.group(3))
        else: new = _keys_out(word, note)
        flag = word if re.fullmatch(r'--?[A-Za-z0-9_.-]+', word) and key_named(word) else ''
        out.append(new); before = word
    if out == words: return command
    text = command  # as it was typed, when swapping there gives the same words; else written again
    for value, mark in sorted(swaps, key=lambda x: -len(x[0])): text = text.replace(value, mark)
    try: same = shlex.split(text) == out
    except ValueError: same = False
    return text if same else ' '.join(w if re.fullmatch(r'[\w@%+=:,./【】-]+', w) else shlex.quote(w) for w in out)


def connector_hidden(record, known=()):
    """(the connector with a mark where a key is, {number: key}). Nothing is saved. Numbers go on after the ones in the settings and in
    known. The keys are only those written out in the record: ones already in the Keychain have a mark, and connector_values reads them."""
    out, found, numbers = copy.deepcopy(record), {}, {}
    env = out.get('env') or {}
    texts = [out.get('command') or '', out.get('url') or ''] + [str(v) for v in env.values()]
    last = max([int(n) for text in texts for n in KEY_MARK.findall(text)] + [int(n) for n in known] + [0])
    def put(value):
        if not value or KEY_MARK.search(value): return value
        number = numbers.setdefault(value, str(last + len(numbers) + 1)); found[number] = value
        return '【已存金鑰%s】' % number
    if out.get('command'): out['command'] = command_keys_out(out['command'], put)
    if out.get('url'): out['url'] = _keys_out(out['url'], put)
    if env: out['env'] = {k: put(v) if key_named(k) and not _KEY_PLAIN.fullmatch(v) else _keys_out(v, put) for k, v in env.items()}
    if found:
        for one in [out.get('oauth')] + list(out.get('otherAccounts') or []):  # a sign-in remembers the address it is for
            for key in ('url', 'resource'):
                if one and one.get(key): one[key] = _keys_out(one[key], put)
    return out, found


def connector_values(record):
    """{number: key} for every mark connector_hidden shows for this connector."""
    return dict((blob_get(record['private']) or {}) if record.get('private') else {}, **connector_hidden(record)[1])


def keys_in(text, values): return KEY_MARK.sub(lambda found: values.get(found.group(1), found.group(0)), text)


def connector_lock(record, known):
    """Before a connector is saved: its keys go to a new Keychain item and marks stand in their place. known: the keys behind the marks
    the edit form showed. Returns the item's id, '' when there is no key."""
    out, found = connector_hidden(record, known)
    used = set(KEY_MARK.findall(' '.join([record.get('command') or '', record.get('url') or ''] + list((record.get('env') or {}).values()))))
    if used - set(known): raise ValueError('找不到【已存金鑰%s】，請把它換成金鑰本身再儲存。' % min(used - set(known), key=int))
    keep = dict({n: known[n] for n in used}, **found)
    if keep: ident = ID(); blob_set(ident, keep); out['private'] = ident
    record.clear(); record.update(out)
    return record.get('private', '')


def connector_open(config, values):
    """Put the keys back into what a program is started with or an address is reached at. True when one is missing."""
    if 'args' in config: config.update(command=keys_in(config['command'], values), args=[keys_in(x, values) for x in config['args']], env={k: keys_in(v, values) for k, v in config['env'].items()})
    else: config['url'] = keys_in(config['url'], values)
    return bool(KEY_MARK.search(json.dumps(config, ensure_ascii=False)))


def _connector_name_free(store, record):
    """Lock held."""
    if any(same_name(c['name']) == same_name(record['name']) and c['id'] != record['id'] for c in store.data['connectors']): raise ValueError('已經有同名的連接器（大小寫不同也算同名）。')


def connector_save(store, body, existing):
    """A connector added or edited in the window, with its keys. Returns the saved record."""
    record, secret = connector_fields(body, connector_hidden(existing)[0] if existing else None)
    with store.lock: _connector_name_free(store, record)
    more = body.get('moreSecrets') if isinstance(body.get('moreSecrets'), dict) else {}
    private = connector_lock(record, connector_values(existing) if existing else {})
    try: written = connector_keys_write(record, secret, {k: v.strip() for k, v in more.items() if k in record['moreSecrets'] and isinstance(v, str) and v.strip()})  # new Keychain items; nothing changed if one fails
    except Exception: blob_delete(private); raise
    old_keys, drop = connector_publish(store, record, written)  # saved with its keys as one change (myskills.py)
    for blob in drop: blob_delete(blob)  # the address or the way to sign in changed, or the keys in its settings were saved again
    for old in old_keys: secret_drop(old)  # the keys these replaced
    return record


def connector_copy_save(store, name, config, ident):
    """A connector of another tool, as Zook's own copy: once, however many times it was asked for together. Returns (record, was it on)."""
    record, found = connector_from_config(name, config)
    connector_keep_secrets(record, found); private = ''
    try:
        private = connector_lock(record, {}); record['origin'] = ident
        with store.lock:
            _connector_name_free(store, record)
            st = store.data['settings']; shared = st.get('sharedMcp') or []
            st['sharedMcp'] = [x for x in shared if x != ident]
            try: store.add('connectors', record)
            except Exception: st['sharedMcp'] = shared; raise
    except Exception:  # not saved: its keys go too
        for key in connector_secret_ids(record): secret_drop(key)
        blob_delete(private); raise
    return record, ident in shared


def settings_shown(data):
    """The connectors and custom CLIs without the keys typed into them: for an export, a backup and the page."""
    out = dict(data)
    if data.get('connectors'): out['connectors'] = [connector_hidden(c)[0] if isinstance(c, dict) else c for c in data['connectors']]
    if data.get('customProviders'): out['customProviders'] = [{k: command_keys_out(v, lambda key: '【金鑰】') if k in CUSTOM_LINES and isinstance(v, str) else v for k, v in c.items()} for c in P.custom_list(data)]
    return out


CUSTOM_LINES = ('args', 'model_args', 'install', 'login', 'status')


def custom_no_key(item, old):
    """A custom CLI is saved as it is typed, so a key is not taken there. What was already saved may stay as it is."""
    found = []
    def look(value):
        if re.search(r'\d', value) and len(value) >= 8 and not re.match(r'[/~.]|https?:', value): found.append(value)
        return value
    for key in CUSTOM_LINES:
        if item.get(key) != (old or {}).get(key): command_keys_out(item.get(key) or '', look)
    if found: raise ValueError('指令或參數裡有金鑰，沒有儲存。請先在終端機用這個 CLI 自己的方式登入或設定金鑰，再把金鑰從這裡拿掉。')
