# Connectors and custom CLIs keep no key in the data: a key typed into the command, the address or an environment variable goes to the
# Keychain and the data has a mark, 【已存金鑰1】, in its place. What an earlier version left written out is moved once (keys_move). Also what must happen once when asked for several times together.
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
KEY_GONE = '這台 Mac 沒有這個連接器的金鑰。請按「編輯」重新貼上金鑰。'
KEY_LATER = '現在讀不到這個連接器的金鑰（鑰匙圈鎖住或沒有回應）。金鑰還在，不用重新設定；請解鎖鑰匙圈，稍後再試。'
_KEY_NAME = re.compile(r'(?i)token|passw(?:or)?d|passphrase|pwd|secret|authorization|(?:api|access|private|auth)[_-]?key|credential|cookie|(?:^|[_.-])(?:key|pat|pass|auth|sig|signature)$')
_KEY_NOT = re.compile(r'(?i)^-*(?:no|disable|enable|skip|use)[_-]|tokens$|tokens?[_-]?(?:limit|count|budget|type)$|[_-](?:file|path|dir|url|name|env|var|stdin|store|helper|mode|method|type|provider)$|tokeni[sz]er')  # --no-auth, MAX_TOKENS, TOKEN_LIMIT, SECRET_NAME, --password-stdin
_REF = r'(?:\$\{?\w+\}?|\$\{(?:env|input):[\w-]+\}|\$\([^()\n]*\)|`[^`\n]*`)'  # filled in when it runs: $TOKEN, ${TOKEN}, $(cat file)
_PLACES = 'Users|home|root|Volumes|Library|Applications|private|etc|var|opt|run|tmp|usr|srv|mnt|app|data|config|secrets?|keys?|certs?|workspace'
_SCHEME = re.compile(r'(?i:bearer|basic|token|api-?key|digest)')
_KEY_PLAIN = re.compile(r'(?i)true|false|yes|no|on|off|none|null|%s|\{\w+\}|(?:%s[ =])?%s(?:[:/@._-]?%s)*(?:/[\w./ -]*)?' % (_SCHEME.pattern, _SCHEME.pattern, _REF, _REF)
                        + r'|(?-i:(?:~|\.\.?)/\S*|/(?:%s)(?:[/:].*)?)' % _PLACES)  # nor where a file is
_SIGN_PART = r'(?:[a-z]{1,10}|authorization|authenticat(?:ion|ed)|credentials|certificate|interactive|impersonation|integrated|passwordless|unauthenticated)\d?'  # the long words sign-in modes are made of
_SIGN_IN = re.compile(r'(?i)(?:urn:ietf:params:oauth:[\w:-]+|%s(?:[-_]%s){0,5})' % (_SIGN_PART, _SIGN_PART))  # --auth oauth: how to sign in, not a key
_OPTION = r'--(?:[a-z]+(?:-[a-z0-9]+)*)?(?:=\S*)?|-[a-z]+(?:-[a-z]+)*(?:=\S*)?|-[A-Za-z]'  # the next option, not the value of the one before
_KEY_WORD = r'''(?:"[^"\n]*"|'[^'\n]*'|\$\([^()\n]*\)|\\.|[^\s;"'\\%s])+|["'][^\s"']+'''  # as a shell reads it, with its quotes
_KEY_LINES = r'''(?:"(?:\\[\s\S]|[^"\\])*"|'[^']*')'''  # quotes that open right after the =, to where they close: a key may be several lines long
_KEY_PARTS = (  # (before)(the key); a named group n must be the name of a key
    re.compile(r'(://[^/\s:@]*:)([^/\s@]+)(?=@)'),
    re.compile(r'((?P<n>[A-Za-z0-9_.-]+)\\?(?P<q>["\'])\s*:\s*\\?(?P=q)(?:(?:bearer|basic|token)\s+)?)((?:\\.|(?!(?P=q))[^\n])+)', re.I),  # "name": "value"
    re.compile(r'((?<![\w./@-])(?P<n>[A-Za-z0-9_.-]+)\\?["\']?\s*:\s*(?:(?:bearer|basic|token)\s+)?)(?!//)([^\s"\'\\\[{][^"\'\n]*)', re.I),  # a header, to its end; not image/name:latest
    re.compile(r'(\bbearer\s+)([A-Za-z0-9._~+/=-]{8,})', re.I),
    re.compile(r'((?<![A-Za-z0-9_.-])(?!--env=)(?P<n>[A-Za-z0-9_.-]+)=)((?:(?<==)%s)?(?:%s)|(?<==)%s)' % (_KEY_LINES, _KEY_WORD % '&#', _KEY_LINES)),  # NAME=value, --name=value, ?name=value, --env=NAME=value
    re.compile(r'()((?<![A-Za-z0-9_-])(?:(?:sk|pk|rk|xai|ghp|gho|ghs|glpat|hf|xox[abprs])[-_][-_A-Za-z0-9]{10,}|github_pat_[A-Za-z0-9_]{10,}|AIza[-_A-Za-z0-9]{12,}|AKIA[0-9A-Z]{12,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{4,}))'))


def key_named(name): return bool(_KEY_NAME.search(name)) and not _KEY_NOT.search(name)


def _key_plain(value, name=''):
    """Whether a value that stands where a key would is an ordinary setting. The one place this is decided, for every kind of text."""
    return bool(KEY_MARK.search(value)) or any(_KEY_PLAIN.fullmatch(value.strip(ends)) for ends in ('"\'', '"\' ,}]')) or bool(re.search(r'(?i)(?:^|[_.-])auth$', name) and _SIGN_IN.fullmatch(value.strip('"\'')))


def _keys_out(text, put):
    """The text with each key in it given to put(key, its name or ''), which says what stands there instead."""
    def swap(found):
        name, value = found.groupdict().get('n'), found.group(found.re.groups)
        return found.group(0) if (name is not None and not key_named(name)) or _key_plain(value, name or '') else found.group(1) + put(value, name or '')
    for part in _KEY_PARTS: text = part.sub(swap, text)
    return text


def _words_out(words, put):
    """The words of a command, with the keys in them swapped. None stands between two commands."""
    out, flag, before = [], '', ''
    for word in words:
        if word is None: out.append(None); flag = before = ''; continue
        whole = re.fullmatch(r'(-{0,2}([A-Za-z0-9_.-]+)=)(.+)', word, re.S)
        if flag and not re.fullmatch(_OPTION, word) and not _key_plain(word, flag.rstrip(':')): new = put(word, flag.rstrip(':'))
        elif re.fullmatch(r'-\w*c', before): new = _script_out(word, put)
        elif whole and key_named(whole.group(2)):
            name, value = whole.group(2), whole.group(3); new = whole.group(1) + (_keys_out(value, put) if _key_plain(value, name) else put(value, name))
        else:
            new = _keys_out(word, put)
            if re.search(r'\s', new): new = _script_out(new, put)
        if not (flag.endswith(':') and _SCHEME.fullmatch(word)):  # Authorization: Bearer VALUE, as three words
            bare = word.strip('"\''); flag = bare if re.fullmatch(r'--?[A-Za-z0-9_.-]+|[A-Za-z0-9_.-]+:', bare) and key_named(bare.rstrip(':')) else ''
        out.append(new); before = word
    return out


_SCRIPT = re.compile(r"""([;&|()<>\n]+)|(?:\$\([^()\n]*\)|`[^`\n]*`|"(?:\\.|[^"\\])*"|'[^']*'|\\.|[^\s;&|()<>])+""", re.S)
_QUOTED = re.compile(r"""(?s)"(?:\\.|[^"\\])*"|'[^']*'""")


def _script_out(text, put):
    """A command inside a command (sh -c '…'), read as a shell reads it: its words keep their quotes, and ; & | ( ) and a new line end one."""
    pieces = list(_SCRIPT.finditer(text))
    if len(pieces) == 1 and pieces[0].group(0) == text:  # one word: only what is inside its quotes can be a command again
        return _QUOTED.sub(lambda q: q.group(0)[0] + _script_out(q.group(0)[1:-1], put) + q.group(0)[-1], _keys_out(text, put))
    out, at = [], 0
    for piece, new in zip(pieces, _words_out([None if p.group(1) else p.group(0) for p in pieces], put)):
        out += [text[at:piece.start()], piece.group(0) if new is None else new]; at = piece.end()
    return ''.join(out) + text[at:]


def command_keys_out(command, put):
    """A command line with the keys in it swapped by put(): --api-key VALUE, --token=VALUE, NAME=VALUE, a header, an address."""
    try: words = shlex.split(command)
    except ValueError: return _script_out(_keys_out(command, put), put)
    swaps = []
    def note(value, name):
        mark = put(value, name); swaps.append((value, mark)); return mark
    out = _words_out(words, note)
    if out == words: return command
    text = command  # as it was typed, when swapping there gives the same words; else written again
    for value, mark in sorted(swaps, key=lambda x: -len(x[0])): text = text.replace(value, mark)
    try: same = shlex.split(text) == out
    except ValueError: same = False
    return text if same else ' '.join(w if re.fullmatch(r'[\w@%+=:,./【】-]+', w) else shlex.quote(w) for w in out)


def _marker(texts, known=()):
    """(put, found): put(key) gives the mark that stands for a key and notes it in found, {number: key}. Numbers go on after the ones in
    the texts and in known."""
    found, numbers = {}, {}
    last = max([int(n) for text in texts for n in KEY_MARK.findall(text)] + [int(n) for n in known] + [0])
    def put(value, name=''):
        if not value or KEY_MARK.search(value): return value
        number = numbers.setdefault(value, str(last + len(numbers) + 1)); found[number] = value
        return '【已存金鑰%s】' % number
    return put, found


KEYS_LATER = '現在讀不到鑰匙圈（鎖住或沒有回應），這次沒有動作。原本的金鑰和登入都還在；請解鎖鑰匙圈，稍後再試。'


class KeyLater(RuntimeError):
    """The Keychain could not be read just now: never taken for a key that is not there."""


def connector_hidden(record, known=()):
    """(the connector with a mark where a key is, {number: key}). Nothing is saved. Numbers go on after the ones in the settings and in
    known. The keys are only those written out in the record: ones already in the Keychain have a mark, and connector_values reads them."""
    out = copy.deepcopy(record)
    for key in ('command', 'url'):
        if not isinstance(out.get(key) or '', str): out[key] = ''  # one odd record must not stop the page or a backup
    if out.get('env'): out['env'] = {str(k): str(v) for k, v in out['env'].items()} if isinstance(out['env'], dict) else {}
    env = out.get('env') or {}
    put, found = _marker([out.get('command') or '', out.get('url') or ''] + list(env.values()), known)
    if out.get('command'): out['command'] = command_keys_out(out['command'], put)
    if out.get('url'): out['url'] = _keys_out(out['url'], put)
    if env: out['env'] = {k: put(v) if key_named(k) and not _key_plain(v, k) else _script_out(_keys_out(v, put), put) for k, v in env.items()}
    if found:
        for one in [out.get('oauth')] + list(out.get('otherAccounts') or []):  # a sign-in remembers the address it is for
            for key in ('url', 'resource'):
                if isinstance(one, dict) and isinstance(one.get(key), str): one[key] = _keys_out(one[key], put)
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


def connector_still(store, opened):
    """Lock held. An edit is saved over what it opened with only: not over another edit's settings and keys, nor after a removal."""
    now = next((c for c in store.data['connectors'] if c['id'] == opened['id']), None)
    if not now or any(now.get(k) != opened.get(k) for k in ('name', 'transport', 'command', 'url', 'env', 'private')):
        raise RuntimeError('這個連接器剛在別處改過或移除，這次沒有存。請關閉後重新打開，再改一次。')


def connector_save(store, body, existing):
    """A connector added or edited in the window, with its keys. Returns the saved record."""
    record, secret = connector_fields(body, connector_hidden(existing)[0] if existing else None)
    with store.lock: _connector_name_free(store, record)
    more = body.get('moreSecrets') if isinstance(body.get('moreSecrets'), dict) else {}
    try: private = connector_lock(record, connector_values(existing) if existing else {})
    except ValueError:
        with store.lock: existing and connector_still(store, existing)  # its keys went with another edit
        if existing and keys_unread(existing): raise RuntimeError(KEY_LATER)
        raise
    try: written = connector_keys_write(record, secret, {k: v.strip() for k, v in more.items() if k in record['moreSecrets'] and isinstance(v, str) and v.strip()})  # new Keychain items; nothing changed if one fails
    except Exception: blob_delete(private); raise
    old_keys, drop = connector_publish(store, record, written, existing)  # saved with its keys as one change (myskills.py)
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


def keys_used(data): return json.dumps([data.get(k) for k in ('settings', 'connectors', 'accounts', 'customProviders')])


_secret_failed, _secret_hang = set(), [0.0]  # the ids that could not be read the last time, and until when a Keychain that hung is not asked again


def secret_hung(): return time.monotonic() < _secret_hang[0]


def secret_failed(ident, began):
    """A read failed: noted, never kept as an answer. After one that took its whole time the others do not each wait as long."""
    with _secret_lock:
        _secret_failed.add(ident)
        if time.monotonic() - began > 1: _secret_hang[0] = time.monotonic() + KEYS_HUNG_SECONDS
    return ''


def secret_unread(ident): return ident in _secret_failed


def blob_unread(blob_id): return bool(blob_id) and any(secret_unread(_blob_part_id(blob_id, i, group)) for group in (0, 1) for i in range(40))


def keys_unread(record):
    """Whether a key of this connector could not be read just now: it may well be there, so nobody is asked to paste it again."""
    return blob_unread(record.get('private')) or any(secret_unread(x) for x in connector_secret_ids(record))


def key_gone(record): return KEY_LATER if keys_unread(record) else KEY_GONE


def keys_settle(store):
    """At the start, before anything else uses the Keychain: what was being written there when Zook ended (oauth.py, key_note) and
    nothing uses is deleted. One that cannot be deleted now is tried again at the next start, and so is what is left when the Keychain
    has not answered for KEYS_SETTLE_SECONDS: opening never waits longer for it."""
    path, notes = store.dir / KEY_NOTES, key_notes(store.dir)
    if store.data['settings'].get('recovered'): notes = {}  # the data is an older copy: a key it does not name may still be wanted
    used, left = keys_used(store.data), {}
    _keys_by.end = time.monotonic() + KEYS_SETTLE_SECONDS; late = lambda: time.monotonic() >= _keys_by.end
    for ident, pieces in notes.items():
        if ident in used:
            try: now = _blob_group(ident) if pieces and not late() else None
            except KeyLater: now = None
            if late() or pieces and not now: left[ident] = pieces; continue  # the Keychain cannot be read now
            parts = [_blob_part_id(ident, i, 1 - now[1]) for i in range(pieces)]
        else: parts = [_blob_part_id(ident, i, group) for group in (0, 1) for i in range(pieces)] or [ident]
        if not all([not late() and secret_delete(x) for x in parts]): left[ident] = pieces
    del _keys_by.end
    try:
        if left: _write_whole(path, json.dumps(left))
        elif path.exists(): path.unlink()
    except OSError: pass


def _line_shown(text):
    """A line of a custom CLI without its keys. Where a key of several lines ends cannot be told for sure: the whole field is left out."""
    put = lambda key, name: '【金鑰】'; out = command_keys_out(text, put)
    return '【金鑰】' if '\n' in text and (out != text or _script_out(_keys_out(text, put), put) != text or _mark_cut(text)) else out


def connector_shown(record):
    """A connector without its keys. A field of several lines with a key in it is one mark, of a number no key has: it cannot be saved over the settings."""
    out = connector_hidden(record)[0]; mark = '【已存金鑰%d】' % (max([int(n) for n in KEY_MARK.findall(json.dumps(out, ensure_ascii=False))] + [0]) + 1)
    def whole(new, old): return mark if isinstance(old, str) and '\n' in old and not KEY_MARK.fullmatch(new) and (new != old or _mark_cut(new)) else new
    for key in ('command', 'url'):
        if out.get(key): out[key] = whole(out[key], record.get(key))
    if out.get('env'): out['env'] = {k: whole(v, record['env'].get(k)) for k, v in out['env'].items()}
    return out


class KeysOut:
    """What a program prints, line by line, without the keys it was given: whole, and each line of one of several lines: a long one
    wherever it stands, a short one (which may be an ordinary word) when it is all of a line, at once, or stands with the others."""
    def __init__(self, keys):
        self.said, self.ones, self.many, self.alone = [], set(), [], set(); rows = []
        for key in keys:
            parts = [x.strip() for x in key.split('\n') if x.strip()]
            if len(parts) < 2: self.ones.add(key); continue
            self.ones.update([' '.join(parts), '\\n'.join(parts)] + [x for x in parts if len(x) >= 8]); rows.append(parts); self.alone.update(map(self._bare, parts))
        self.ones = sorted(filter(None, self.ones), key=len, reverse=True)
        ends = lambda x: {self._out(x), '【金鑰】'}  # other words may stand before the first line and after the last
        self.many = ['\n'.join([a] + ['【金鑰】'] * (len(parts) - 2) + [b]) for parts in rows if any(len(x) < 8 for x in parts) and len(''.join(parts)) >= 8 for a in ends(parts[0]) for b in ends(parts[-1])]

    def _bare(self, line): return line.strip(' \t"\'`')

    def _out(self, line):
        for key in self.ones: line = line.replace(key, '【金鑰】')
        return line

    def add(self, line):
        """The last lines, with this one."""
        self.said = (self.said + ['【金鑰】' if self.alone and self._bare(line) in self.alone else self._out(line)[:8000]])[-200:]
        if self.many:
            text = '\n'.join(self.said)
            for key in self.many: text = text.replace(key, '【金鑰】')
            self.said = text.split('\n')
        return self.said


def settings_shown(data):
    """The connectors and custom CLIs without the keys typed into them: for an export, a backup and the page."""
    out = dict(data)
    if data.get('connectors'): out['connectors'] = [connector_shown(c) if isinstance(c, dict) else c for c in data['connectors']]
    if data.get('customProviders'): out['customProviders'] = [{k: _line_shown(v) if k in CUSTOM_LINES and isinstance(v, str) else v for k, v in c.items()} for c in P.custom_list(data)]
    return out


CUSTOM_LINES = ('args', 'model_args', 'install', 'login', 'status')


def custom_no_key(item, old):
    """A custom CLI gets its keys on its command line, where other programs can see them, so a new one is not taken. What was already saved may stay as it is."""
    found = []
    def look(value, name):
        if not re.match(r'["\']?(?:[/~.`]|\$\(|https?:)', value): found.append(value)
        return value
    for key in CUSTOM_LINES:
        if item.get(key) != (old or {}).get(key): command_keys_out(item.get(key) or '', look)
    if found: raise ValueError('指令或參數裡有金鑰，沒有儲存。請先在終端機用這個 CLI 自己的方式登入或設定金鑰，再把金鑰從這裡拿掉。')


def custom_hidden(item, known=()):
    """(the custom CLI with a mark where a key is, {number: key}). A key is kept just as it is written in its line, quotes and all, so the
    line with the keys put back is the very same text, whatever then reads it (shlex, or bash for the install command)."""
    out = dict(item); lines = [k for k in CUSTOM_LINES if isinstance(item.get(k), str)]
    put, found = _marker([item[k] for k in lines], known)
    def seen(text): left = []; command_keys_out(text, lambda value, name: left.append(value) or value); return sorted(left, key=len, reverse=True)
    for key in lines:
        if not seen(item[key]): continue
        out[key] = _script_out(_keys_out(_script_out(item[key], put) if '\n' in item[key] else item[key], put), put)  # a key of several lines is one word
        for value in seen(out[key]): out[key] = out[key].replace(value, put(value))
    return out, found


def custom_open(item, *lines, again=True):
    """The custom CLI with its keys back in the lines named. Raises RuntimeError when one is missing: a mark is never used in its place."""
    marks = {n for k in lines if isinstance(item.get(k), str) for n in KEY_MARK.findall(item[k])} if item.get('custom') else ()
    if not marks: return item
    values = blob_get(item.get('private')) or {}
    if not marks <= set(values) and again and not secret_hung():  # the Keychain may only have been locked the last time
        with _secret_lock: _secret_cache.clear()
        values = blob_get(item.get('private')) or {}
    if not marks <= set(values) and blob_unread(item.get('private')):
        raise RuntimeError('現在讀不到自訂 CLI「%s」的金鑰（鑰匙圈鎖住或沒有回應）。金鑰還在，不用重新設定；請解鎖鑰匙圈，稍後再試。' % (item.get('name') or item.get('id')))
    if not marks <= set(values):
        raise RuntimeError('這台 Mac 沒有自訂 CLI「%s」的金鑰。請重新設定金鑰：在終端機用這個 CLI 自己的方式設定，再到「編輯設定」把寫著【已存金鑰】的部分拿掉。' % (item.get('name') or item.get('id')))
    return dict(item, **{k: keys_in(item[k], values) for k in lines if isinstance(item.get(k), str)})


P.OPEN_KEYS[0] = custom_open


def custom_key_issue(item):
    try: custom_open(item, *CUSTOM_LINES, again=False); return ''
    except RuntimeError as exc: return str(exc)


def custom_keys(provider):
    """The keys kept for this custom CLI, as they are written and as a shell reads them, longest first."""
    def read(value):
        try: return ' '.join(shlex.split(value))
        except ValueError: return value.strip('"\'')
    item = P.spec(_active['data'], provider) or {}; values = list((blob_get(item.get('private')) or {}).values())
    if item.get('custom'):  # and those still written out in its lines
        new, found = custom_hidden(item); values += found.values()
        for text, now in ((item[k], new[k]) for k in CUSTOM_LINES if isinstance(item.get(k), str) and '\n' in item[k] and new[k] != item[k]):
            if _key_cut('customProviders', {'args': now}, {'args': text}):  # where the key ends is not known: from its start on, all of it
                values += ['\n'.join(x.strip(' "\'}],') for x in text[at:].split('\n')) for at in (text.find(v) for v in found.values()) if at >= 0]
    return sorted({x for v in values for x in (v, read(v)) if x}, key=len, reverse=True)


def custom_save(store, body):
    """A custom CLI added or edited in the window. A mark stands for a key it already has; a new key is not taken (custom_no_key)."""
    with store.lock: before = copy.deepcopy(P.spec(store.data, str(body.get('id'))) or {})
    values = (blob_get(before.get('private')) or {}) if any(isinstance(body.get(k), str) and body[k].strip() != before.get(k) for k in CUSTOM_LINES) else {}
    pieces = blob_size(before.get('private'))
    with store.lock:
        item = P.validate_custom(body, set(P.CATALOG) | {c['id'] for c in P.custom_list(store.data)}); old = P.spec(store.data, item['id']) or {}
        for key in CUSTOM_LINES:  # a form opened before the keys were moved sends the line with its key
            if values and old.get('private') == before.get('private') and item[key] == keys_in(old.get(key) or '', values): item[key] = old[key]
        custom_no_key(item, old)
        marks = lambda x, *lines: {n for k in lines or CUSTOM_LINES for n in KEY_MARK.findall(x.get(k) or '')}
        for key in CUSTOM_LINES:  # a key stays in the line it was typed into: in another one it would show in the arguments of another command
            new = marks(item, key) - marks(old, key)
            if new: raise ValueError('【已存金鑰%s】只能留在原本那一欄，沒有儲存。請把它從別的欄位拿掉；那裡也需要金鑰時，請在終端機用這個 CLI 自己的方式重新設定金鑰。' % min(new, key=int))
        private, was = old.get('private') or '', store.data['customProviders']
        store.data['customProviders'] = [c for c in P.custom_list(store.data) if c['id'] != item['id']] + [dict(item, private=private) if private and marks(item) else item]
        if private and not marks(item): key_note(private, pieces if private == before.get('private') else 40)  # before the data stops naming it (keys_settle)
        try: store.save()
        except Exception: store.data['customProviders'] = was; raise
    if private and not marks(item): blob_delete(private)
    return item


# ---- Keys an earlier version left written out in the data: moved once, at the start or after a restore, in the background.
KEYS_MOVE_SECONDS, KEYS_SETTLE_SECONDS, KEYS_HUNG_SECONDS = 20, 5, 30
_keys_by, _keys_move_lock = threading.local(), threading.Lock()


def secret_wait():
    """How long one call to the Keychain may take: 20 seconds, and in keys_move and keys_settle no longer than what is left of their
    time. Once that is over no call is started: it counts as one that did not answer."""
    left = getattr(_keys_by, 'end', float('inf')) - time.monotonic()
    if left <= 0: raise subprocess.TimeoutExpired('security', 0)
    return min(20, left)


def keys_move_soon(store): threading.Thread(target=keys_move, args=(store,), daemon=True).start()


def keys_move(store, limit=KEYS_MOVE_SECONDS):
    """Each connector and custom CLI with a key in its settings, on its own: the key is written to the Keychain, read back, and only then
    is the data saved with a mark in its place. Whatever fails, that one stays as it was, still works, and is tried again at the next start.
    limit is for all of them together. It is passed only by ending the call under way then, and by a write to the disk already begun
    (the note or the data): that is not broken off."""
    with _keys_move_lock:
        whole = time.monotonic() + limit; _keys_by.end = whole - min(2, limit / 10)  # the rest is kept for saying what was not moved, or a Keychain that hangs at every start would leave none for it
        try:
            with _lock_by(store): todo = [(kind, x['id'], x.get('name')) for kind in _KEYS_OF for x in store.data.get(kind) or [] if isinstance(x, dict) and isinstance(x.get('id'), str)]
            left, stopped = [], False
            for kind, ident, name in todo:
                stopped = time.monotonic() >= _keys_by.end
                if stopped: break  # the others are for the next start
                if not _key_move(store, kind, ident): left.append(str(name or '沒有名稱'))
            _keys_by.end = whole
            if left or not stopped:
                with _lock_by(store):
                    if time.monotonic() < _keys_by.end: _keys_told(store, left, stopped)  # else at the next start
        except KeyLater: pass  # the data was in use all that time: the next start tries again
        finally: del _keys_by.end


@contextlib.contextmanager
def _lock_by(store):
    """The store's lock, waited for no longer than what is left of keys_move's time. KeyLater when it was not free by then."""
    if not store.lock.acquire(timeout=max(0, _keys_by.end - time.monotonic())): raise KeyLater(KEYS_LATER)
    try:
        with store.lock: yield  # entered as every other hold is (SaveLock)
    finally: store.lock.release()


_KEYS_OF = dict(connectors=connector_hidden, customProviders=custom_hidden)


def _key_move(store, kind, ident):
    """True when no key is left written out in this one."""
    at = lambda: next((i for i, x in enumerate(store.data.get(kind) or []) if isinstance(x, dict) and x.get('id') == ident), None)
    for _ in range(3):  # again when it was edited meanwhile
        with _lock_by(store): old = copy.deepcopy(store.data[kind][at()]) if at() is not None else None
        if not old: return True
        blob, late = '', lambda: time.monotonic() >= _keys_by.end
        try:
            if not _KEYS_OF[kind](old)[1]: return True
            if late(): return False
            known = blob_get(old['private']) if old.get('private') else {}
            new, found = _KEYS_OF[kind](old, known)  # known is None when the Keychain cannot be read: an error, so it stays
            keep = dict(known, **found); pieces = blob_size(old.get('private'))
            if late() or not _key_back(kind, new, keep, old) or _key_cut(kind, new, old): return False
            blob = ID(); blob_set(blob, keep)
            if blob_get(blob) != keep: raise RuntimeError('Keychain')
        except Exception: late() or blob_delete(blob); return False  # what is not deleted now is at the next start: blob_set noted it (keys_settle)
        with _lock_by(store):
            if late(): return False
            here = at(); same = here is not None and store.data[kind][here] == old
            if same:
                if old.get('private'): key_note(old['private'], pieces)
                if late(): return False
                rows = store.data[kind]; was = rows[here]; rows[here] = dict(new, private=blob)
                try: store.save()
                except Exception: rows[here] = was; return False  # the new item is not deleted here: the data on the disk may already name it (keys_settle)
        # The limit does not hold for this one necessary end: once the data names the new item its note is taken back, also when the save
        # took the rest of the time. (Were it not, keys_settle still looks in the data first and deletes nothing that is in use.)
        if same: key_noted(blob); late() or blob_delete(old.get('private')); return True
        late() or blob_delete(blob)
    return False


def _key_back(kind, new, values, old):
    """Whether the settings with the keys put back are what they were (which may have marks of keys already moved)."""
    def back(x): return keys_in(x, values) if isinstance(x, str) else [back(y) for y in x] if isinstance(x, list) else {k: back(v) for k, v in x.items()} if isinstance(x, dict) else x
    if kind != 'connectors': return back(new) == back(old)
    words = lambda x: shlex.split(x.get('command') or '')  # a command may have been written again with other quotes
    return back(dict(new, command='')) == back(dict(old, command='')) and back(words(new)) == back(words(old))


def _mark_cut(text):
    if '\n' not in text or not KEY_MARK.search(text): return False
    try: words = shlex.split(text)
    except ValueError: return True  # nobody can say where the key ends
    return '<<' in text or any('\n' in word and KEY_MARK.search(word) and (not re.fullmatch(r'-\w*c', before) or _mark_cut(word)) for before, word in zip([''] + words, words))


def _key_cut(kind, new, old):
    """Whether a mark may stand for only the first line of a key: it is in a word, or a value, that goes on over more lines."""
    def open_quote(text):
        try: shlex.split(text); return False
        except ValueError: return '\n' in text
    if any(new.get(k) != old.get(k) and (_mark_cut(new[k]) or open_quote(old[k])) for k in (('command',) if kind == 'connectors' else CUSTOM_LINES)): return True
    return kind == 'connectors' and any('\n' in v and KEY_MARK.search(v) for v in (new.get('env') or {}).values())


def _keys_told(store, left, stopped):
    """Lock held. Said once, until it has worked."""
    st = store.data['settings']
    if bool(left) == bool(st.get('keysMoveTold')): return
    if left:
        st['keysMoveTold'] = True; text = '「%s」%s的舊金鑰還沒搬進鑰匙圈。照常可以用，下次打開 Zook 會再試。' % (left[0][:40], '等項目' if stopped else '等 %d 項' % len(left) if len(left) > 1 else '')
        log_activity(store, 'setting', text, by='Zook'); app = getattr(store, 'notice_app', None)
        if app is not None: app.notify('舊金鑰還沒搬進鑰匙圈', text, 'page', 'activity', '', always=True)
    else: st.pop('keysMoveTold')
    if time.monotonic() >= _keys_by.end: return  # the line above took the rest of the time: no other write is begun, the next save writes this too
    try: store.save()
    except Exception: pass  # tried again by itself (chatfiles.py, save_again)
