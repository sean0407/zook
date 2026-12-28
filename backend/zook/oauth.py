# Signing in to remote connectors in the browser (OAuth 2.1 with PKCE, as MCP servers ask for it).
# Tokens live only in the Keychain. Loaded by backend/server.py into one shared namespace.
OAUTH_TIMEOUT = 15
OAUTH_FLOW_MINUTES = 10
_oauth_lock = threading.Lock()   # one token refresh at a time
_BLOB_PART = 480                 # a Keychain entry holds one short line, so long tokens are kept in pieces


KEY_NOTES, _notes_lock = 'keys-writing.json', threading.Lock()


def key_notes(folder):
    """{Keychain id: how many pieces, 0 for a single key} written since the last start. Never a key."""
    try: notes = json.loads((folder / KEY_NOTES).read_text(encoding='utf-8'))
    except (OSError, ValueError): return {}
    return {k: v for k, v in notes.items() if ACCOUNT_ID.fullmatch(k) and type(v) is int and 0 <= v <= 40} if isinstance(notes, dict) else {}


def key_note(ident, pieces=0):
    """Before an id is written to the Keychain, it is noted beside the data, so that one Zook ended on before it was saved can be
    deleted at the next start (connkeys.py, keys_settle)."""
    folder = _active.get('dir')
    if not folder: return
    with _notes_lock:
        notes = key_notes(folder)
        if notes.get(ident, -1) >= pieces: return
        try: _write_whole(folder / KEY_NOTES, json.dumps(dict(notes, **{ident: pieces})))
        except OSError: pass  # saving the data will say so


def key_noted(ident):
    """The data on the disk names this id now: an earlier version of Zook, which may not know where, does not delete it at its start."""
    with _notes_lock:
        folder = _active.get('dir'); notes = key_notes(folder) if folder else {}
        if notes.pop(ident, None) is None: return
        try: _write_whole(folder / KEY_NOTES, json.dumps(notes)) if notes else (folder / KEY_NOTES).unlink()
        except OSError: pass


def blob_set(blob_id, value):
    """Keep a small dictionary in the Keychain. Its pieces are in one of two groups: a new value goes into the group not in use, first
    piece last, and only then is the old group deleted, so a write that fails leaves what was there."""
    text = base64.urlsafe_b64encode(json.dumps(value, separators=(',', ':')).encode()).decode()
    pieces = [text[i:i + _BLOB_PART] for i in range(0, len(text), _BLOB_PART)]
    if not ACCOUNT_ID.fullmatch(blob_id or '') or len(pieces) > 40: raise RuntimeError('授權資料太大，無法保存。')
    now = _blob_group(blob_id)  # KeyLater when it cannot be read: nothing is written, or it could be over the value in use
    group = 1 - now[1] if now else 0; made = []
    key_note(blob_id, max(len(pieces), (now[2] or 40) if now else 0))
    pieces[0] = '%d.%d:%s' % (now[0] + 1 if now else 1, len(pieces), pieces[0])
    try:
        for index in reversed(range(len(pieces))): made.append(index); secret_set(_blob_part_id(blob_id, index, group), 'part:' + pieces[index])
    except Exception:
        for index in made: secret_delete(_blob_part_id(blob_id, index, group))
        raise
    if now: _blob_drop(blob_id, now[1], now[2] or 40)


def _blob_part_id(blob_id, index, group=0):
    return hashlib.sha256((('%s/b/%d' if group else '%s/%d') % (blob_id, index)).encode()).hexdigest()[:32]


def _blob_group(blob_id):
    """(turn, group, how many pieces) of the value in use, or None. The first piece starts with its turn and the number of pieces; one
    written by an older version has neither (turn 0, count None). Two groups are there only when Zook ended in between: the later one counts.
    Raises KeyLater when either cannot be read now (connkeys.py): the other one may be the older."""
    found = []
    for group in (0, 1):
        first = secret_get(_blob_part_id(blob_id, 0, group))
        if secret_unread(_blob_part_id(blob_id, 0, group)): raise KeyLater(KEYS_LATER)
        if not first.startswith('part:'): continue
        head = re.match(r'part:(\d+)\.(\d+):', first)
        found.append((int(head.group(1)), group, int(head.group(2))) if head else (0, group, None))
    return max(found, key=lambda x: x[0]) if found else None


def blob_get(blob_id):
    """None when there is none, and also when it cannot be read now: blob_unread tells the two apart."""
    if not ACCOUNT_ID.fullmatch(blob_id or ''): return None
    for _ in range(2):  # once more when it was renewed while it was read
        try: now, pieces = _blob_group(blob_id), []
        except KeyLater: return None
        if not now: return None
        for index in range(now[2] or 40):
            piece = secret_get(_blob_part_id(blob_id, index, now[1]))
            if not piece.startswith('part:'): break
            pieces.append(piece.rsplit(':', 1)[1])
        try: return json.loads(base64.urlsafe_b64decode(''.join(pieces)))
        except ValueError: pass
    return None


def blob_size(blob_id):
    """How many pieces to note before it is deleted (key_note)."""
    try: now = _blob_group(blob_id) if ACCOUNT_ID.fullmatch(blob_id or '') else None
    except KeyLater: now = None
    return (now[2] or 40) if now else 40


def blob_delete(blob_id):
    """Called once the data does not name it. Noted first, so what cannot be deleted now is deleted at a later start (keys_settle)."""
    if not ACCOUNT_ID.fullmatch(blob_id or '') or blob_id in keys_used(_active['data']): return  # another one still has marks for it
    _blob_gone.add(blob_id); _oauth_held.pop(blob_id, None)  # first: a reply still running with it neither uses it nor writes it back
    pieces = blob_size(blob_id); key_note(blob_id, pieces)
    if _active.get('dir'): pieces = max(pieces, key_notes(_active['dir']).get(blob_id, 0))
    if all(_blob_drop(blob_id, group, pieces) for group in (0, 1)): key_noted(blob_id)


def _blob_drop(blob_id, group, pieces):
    """True when nothing of it is left: each piece was deleted or is surely not there. A piece missing says nothing of the next one."""
    return all(secret_delete(_blob_part_id(blob_id, index, group)) for index in range(pieces))


def _is_local_host(host):
    """This Mac, or an address inside a private network, in any of the spellings a system accepts (127.1, 2130706433, localhost.)."""
    host = str(host or '').strip().rstrip('.').lower()
    if not host or host == 'localhost' or host.endswith('.localhost'): return True
    try: address = ipaddress.ip_address(host)
    except ValueError:
        try: address = ipaddress.ip_address(socket.inet_aton(host)) if re.fullmatch(r'[0-9a-fx.]+', host) else None
        except OSError: address = None
    if address is None: return False
    return address.is_loopback or address.is_private or address.is_link_local or address.is_unspecified or address.is_reserved or address in ipaddress.ip_network('100.64.0.0/10') if address.version == 4 else \
        address.is_loopback or address.is_private or address.is_link_local or address.is_unspecified or address.is_reserved or bool(address.ipv4_mapped and _is_local_host(str(address.ipv4_mapped)))


def _place(parsed):
    """Scheme, host and port, with the default port filled in, for comparing two addresses."""
    try: port = parsed.port
    except ValueError: port = -1
    return parsed.scheme, (parsed.hostname or '').rstrip('.').lower(), port or {'https': 443, 'http': 80}.get(parsed.scheme)


def _oauth_url(url, local=False):
    """Only HTTPS and never with a password inside. Addresses on this Mac or a private network are allowed only for a connector that is itself local."""
    parsed = urllib.parse.urlparse(str(url or ''))
    inside = _is_local_host(parsed.hostname or '')
    if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or parsed.password or (inside and not local) or (parsed.scheme == 'http' and not (inside and local)):
        raise RuntimeError('登入服務的網址無效。')
    return url


def _same_place(url, local):
    return _is_local_host(urllib.parse.urlparse(str(url or '')).hostname or '') if local is None else local


def _oauth_request(url, form=None, body=None, headers=None, local=False):
    """One request without following redirects. Returns (status, headers, parsed JSON or {})."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs): return None
    data = urllib.parse.urlencode(form).encode() if form is not None else json.dumps(body).encode() if body is not None else None
    sent = dict({'Accept': 'application/json', 'User-Agent': 'Zook'}, **(headers or {}))
    if form is not None: sent['Content-Type'] = 'application/x-www-form-urlencoded'
    elif body is not None: sent['Content-Type'] = 'application/json'
    request = urllib.request.Request(_oauth_url(url, local), data=data, headers=sent, method='POST' if data is not None else 'GET')
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=OAUTH_TIMEOUT) as response:
            status, got, raw = response.status, response.headers, response.read(1 << 20)
    except urllib.error.HTTPError as exc: status, got, raw = exc.code, exc.headers, exc.read(1 << 20)
    except (urllib.error.URLError, OSError, ValueError): raise RuntimeError('連不上登入服務，請確認網路後再試。')
    try: parsed = json.loads(raw) if raw else {}
    except ValueError: parsed = {}
    return status, got, parsed if isinstance(parsed, dict) else {}


def oauth_discover(mcp_url):
    """Where to sign in for this connector: its authorization server's endpoints."""
    local = _is_local_host(urllib.parse.urlparse(str(mcp_url or '')).hostname or '')
    parsed = urllib.parse.urlparse(_oauth_url(mcp_url, local)); origin = '%s://%s' % (parsed.scheme, parsed.netloc); path = parsed.path.rstrip('/')
    status, headers, _ = _oauth_request(mcp_url, body={'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 'zook', 'version': '1'}}},
                                        headers={'Accept': 'application/json, text/event-stream'}, local=local)
    if status < 400: raise RuntimeError('這個連接器不需要登入。')
    hint = re.search(r'resource_metadata="([^"]+)"', headers.get('WWW-Authenticate', '') or '')
    resource = {}
    for candidate in ([hint.group(1)] if hint else []) + [origin + '/.well-known/oauth-protected-resource' + path, origin + '/.well-known/oauth-protected-resource']:
        try: code, _, found = _oauth_request(candidate, local=local)
        except RuntimeError: continue
        if code == 200 and found.get('authorization_servers'): resource = found; break
    # The token must be meant for this connector. A connector naming some other service as its resource would be handed that service's token.
    named = urllib.parse.urlparse(str(resource.get('resource') or mcp_url)); named_path = named.path.rstrip('/')
    if _place(named) != _place(parsed) or named.username or named.password or not (path == named_path or path.startswith(named_path + '/')):
        raise RuntimeError('這個連接器宣告的登入對象和它的網址不一致，為了安全不進行登入。')
    servers = resource.get('authorization_servers') if isinstance(resource.get('authorization_servers'), list) else []
    issuer = str(servers[0]).rstrip('/') if servers else origin
    at = urllib.parse.urlparse(_oauth_url(issuer, local)); base = '%s://%s' % (at.scheme, at.netloc); tail = at.path.rstrip('/')
    for candidate in (base + '/.well-known/oauth-authorization-server' + tail, base + '/.well-known/openid-configuration' + tail, issuer + '/.well-known/openid-configuration'):
        try: code, _, meta = _oauth_request(candidate, local=local)
        except RuntimeError: continue
        if code == 200 and meta.get('authorization_endpoint') and meta.get('token_endpoint'):
            if meta.get('issuer') and str(meta['issuer']).rstrip('/') != issuer: raise RuntimeError('登入服務回報的身分和連接器指定的不一致，為了安全不進行登入。')
            methods = meta.get('code_challenge_methods_supported')
            if isinstance(methods, list) and 'S256' not in methods: raise RuntimeError('這個連接器的登入方式不夠安全，Zook 不支援。')
            for key in ('authorization_endpoint', 'token_endpoint', 'registration_endpoint'):
                if meta.get(key): _oauth_url(meta[key], local)
            scopes = resource.get('scopes_supported') if isinstance(resource.get('scopes_supported'), list) else []
            offered = meta.get('scopes_supported') if isinstance(meta.get('scopes_supported'), list) else []
            if 'offline_access' in offered and 'offline_access' not in scopes: scopes = list(scopes) + ['offline_access']  # so the sign-in can be renewed without asking again
            return dict(authorize=meta['authorization_endpoint'], token=meta['token_endpoint'], register=meta.get('registration_endpoint') or '',
                        resource=str(resource.get('resource') or mcp_url), scope=' '.join(str(x) for x in scopes[:30]), local=local)
    raise RuntimeError('這個連接器不支援在瀏覽器登入。如果它使用金鑰，請用「編輯」貼上金鑰。')


def oauth_begin(app, record, add=False):
    """Start a sign-in. Returns the page to open in the browser."""
    if secret_hung(): raise RuntimeError(KEYS_LATER)  # said before the browser opens, not after the user signed in there
    if record.get('transport') != 'http': raise ValueError('只有遠端連接器可以登入。')
    values = connector_values(record); url = keys_in(record['url'], values)  # a key in the address is in the Keychain (connkeys.py)
    if KEY_MARK.search(url): raise RuntimeError(key_gone(record))
    meta = oauth_discover(url)
    named = urllib.parse.unquote(meta['resource'])  # goes into the address the browser opens
    if any(urllib.parse.unquote(key) in named for key in values.values()): raise RuntimeError('這個連接器的網址裡有金鑰，登入時會被帶進瀏覽器，所以沒有開始登入。請用「編輯」把網址改成不含金鑰的，再登入。')
    if not meta['register']: raise RuntimeError('這個連接器需要事先申請的應用程式編號，Zook 目前不支援。')
    redirect = 'http://127.0.0.1:%d/oauth/callback' % app.server_address[1]
    status, _, client = _oauth_request(meta['register'], local=meta['local'], body=dict(client_name='Zook', redirect_uris=[redirect], grant_types=['authorization_code', 'refresh_token'],
                                                                 response_types=['code'], token_endpoint_auth_method='none'))
    if status >= 300 or not isinstance(client.get('client_id'), str): raise RuntimeError('登入服務不接受 Zook 的登記，無法登入。')
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    flows = app.__dict__.setdefault('oauth_flows', {})
    for old in [k for k, v in flows.items() if time.time() - v['at'] > OAUTH_FLOW_MINUTES * 60]: flows.pop(old, None)
    flows[state] = dict(connector=record['id'], url=record['url'], add=bool(add), replace=(record.get('oauth') or {}).get('secretId'), verifier=verifier, meta=meta, resource=meta['resource'], client=client['client_id'], secret=client.get('client_secret') or '', redirect=redirect, at=time.time())
    query = dict(response_type='code', client_id=client['client_id'], redirect_uri=redirect, state=state, code_challenge=challenge, code_challenge_method='S256', resource=meta['resource'])
    if meta['scope']: query['scope'] = meta['scope']
    return meta['authorize'] + ('&' if '?' in meta['authorize'] else '?') + urllib.parse.urlencode(query)


def _oauth_keep(token, previous=None):
    """What is stored: the tokens and when the access token runs out."""
    if not isinstance(token.get('access_token'), str) or not token['access_token']: raise RuntimeError('登入服務沒有回傳授權。')
    try: life = int(token.get('expires_in')) if token.get('expires_in') is not None else 3600
    except (TypeError, ValueError): life = 3600
    life = max(1, life)
    return dict(access=token['access_token'], refresh=token.get('refresh_token') or (previous or {}).get('refresh') or '', expiresAt=time.time() + life, life=life)


def oauth_finish(app, state, code):
    """The browser came back: trade the code for tokens and keep them in the Keychain."""
    flow = app.__dict__.get('oauth_flows', {}).pop(state, None) if isinstance(state, str) else None
    if not flow or time.time() - flow['at'] > OAUTH_FLOW_MINUTES * 60 or not isinstance(code, str) or not code: raise ValueError('這個登入連結已經失效，請回到 Zook 再按一次登入。')
    form = dict(grant_type='authorization_code', code=code, redirect_uri=flow['redirect'], client_id=flow['client'], code_verifier=flow['verifier'])
    if flow['meta']['resource']: form['resource'] = flow['meta']['resource']
    if flow['secret']: form['client_secret'] = flow['secret']
    status, _, token = _oauth_request(flow['meta']['token'], form=form, local=flow['meta'].get('local', False))
    if status >= 300: raise RuntimeError('登入沒有完成，請再試一次。')
    kept = dict(_oauth_keep(token), secret=flow['secret'])
    store = app.store
    if flow.get('kind') == 'google': return google_finish(store, flow, kept)
    changed = '這個連接器在登入期間被改過，請再登入一次。'
    with store.lock:
        record = next((c for c in store.data['connectors'] if c['id'] == flow['connector']), None)
        if not record or record.get('url') != flow['url']: raise ValueError(changed)
    old = None
    blob_id = ID(); blob_set(blob_id, kept)  # always a new Keychain item, so another address's sign-in is never written over
    with store.lock:
        record = next((c for c in store.data['connectors'] if c['id'] == flow['connector']), None)
        fits = bool(record) and record.get('url') == flow['url']
        if fits:
            now = record.get('oauth'); others = record.setdefault('otherAccounts', [])
            new = dict(secretId=blob_id, clientId=flow['client'], tokenEndpoint=flow['meta']['token'], resource=flow['resource'], url=flow['url'], local=flow['meta'].get('local', False), signedInAt=NOW())
            target = None if flow.get('add') else next((x for x in [now] + others if x and x.get('secretId') == flow.get('replace')), None)
            if target:  # signing in again: the same account, wherever it now sits in the list
                old = target['secretId']; name = target.get('name') or '帳號 1'; target.clear(); target.update(new, name=name)
            elif now: new['name'] = '帳號 %d' % (len(others) + 2); others.append(new)  # another account; the default stays as it is
            else: new['name'] = '帳號 1'; record['oauth'] = new
            if not others: record.pop('otherAccounts', None)
            connector_touch(record['id'], signed_in=True); store.save()
    if not fits: blob_delete(blob_id); raise ValueError(changed)
    if old: blob_delete(old)


def oauth_access(store, record):
    """A usable access token for this connector, refreshed when it is about to run out. '' when the user must sign in again."""
    info = record.get('oauth') or {}
    if info.get('url') != record.get('url'): return ''  # the token was issued for another address
    resource = keys_in(info.get('resource') or record.get('url'), connector_values(record))
    if KEY_MARK.search(resource): return ''  # its key is not on this Mac: the mark is never sent in its place
    return oauth_token(info, resource, lambda: _oauth_lost(store, record['id'], info.get('secretId')))


def oauth_token(info, resource, lost):
    """The access token kept for this sign-in, refreshed when needed. Calls lost() and returns '' when the user must sign in again."""
    if not info.get('secretId') or info.get('needsLogin'): return ''
    with _oauth_lock:
        ident = info['secretId']; held = _oauth_held.get(ident)
        if ident in _blob_gone: return ''
        if held and not _oauth_save(ident, held): return ''
        kept = held or blob_get(ident)
        if not kept: return '' if blob_unread(ident) else lost()  # not read now: only this time without it, nothing is marked
        if kept['expiresAt'] - time.time() > min(1200, kept.get('life', 3600) / 2): return kept['access']  # a reply can run for 15 minutes
        if not kept.get('refresh'): return kept['access'] if kept['expiresAt'] - time.time() > min(30, kept.get('life', 3600) / 4) else lost()
        form = dict(grant_type='refresh_token', refresh_token=kept['refresh'], client_id=info['clientId'])
        if resource: form['resource'] = resource
        if kept.get('secret'): form['client_secret'] = kept['secret']
        still = kept['access'] if kept['expiresAt'] - time.time() > min(30, kept.get('life', 3600) / 4) else ''
        try: status, _, token = _oauth_request(info['tokenEndpoint'], form=form, local=bool(info.get('local')))
        except RuntimeError: return still  # offline: try again next time
        if status >= 300:  # only a clear refusal means signing in again; a busy or broken service is tried again later
            return lost() if status in (400, 401) and token.get('error') in ('invalid_grant', 'invalid_client', 'unauthorized_client', 'invalid_token') else still
        try: fresh = dict(_oauth_keep(token, kept), secret=kept.get('secret') or '')
        except RuntimeError: return still  # an answer without a token is a fault on their side, not a refusal
        return fresh['access'] if _oauth_save(ident, fresh) else ''


_blob_gone, _held_wait = set(), [0.0]  # the ids deleted in this run, even if the Keychain did not do it yet; and until when a write that hung is not tried again
_oauth_held = {}  # renewed tokens the Keychain has not taken yet, only in memory: the ones it has may no longer be accepted


def _oauth_save(ident, fresh):
    """Write renewed tokens back. While the Keychain cannot be read or written they are held, and tried again at the next use.
    False when it was signed out meanwhile: nothing is written back."""
    there = blob_get(ident)
    if ident in _blob_gone or there is None and not blob_unread(ident): _oauth_held.pop(ident, None); return False
    _oauth_held[ident] = fresh
    if there is not None and not secret_hung() and time.monotonic() >= _held_wait[0]:
        began = time.monotonic()
        try: blob_set(ident, fresh); _oauth_held.pop(ident, None)
        except (RuntimeError, OSError):
            if time.monotonic() - began > 1: _held_wait[0] = time.monotonic() + KEYS_HUNG_SECONDS
    if ident in _blob_gone: blob_delete(ident); return False  # signed out while it was being written
    return True


def _mark_lost(accounts, secret_id):
    """Mark the one sign-in that was refused, wherever it now sits in the list. True when something changed."""
    pick = next((x for x in accounts if x and x.get('secretId') == secret_id), None)
    if not pick or pick.get('needsLogin'): return False
    pick['needsLogin'] = True; return True


def _oauth_lost(store, connector_id, secret_id):
    with store.lock:
        record = next((c for c in store.data['connectors'] if c['id'] == connector_id), None) or {}
        if _mark_lost([record.get('oauth')] + list(record.get('otherAccounts') or []), secret_id): connector_touch(connector_id); store.save()  # it can no longer be used as tested
    return ''


def _accounts_of(active, others):
    return [dict(id=x['secretId'], name=x.get('name') or x.get('email') or '帳號', active=x is active, needsLogin=bool(x.get('needsLogin'))) for x in ([active] if active else []) + list(others or [])]


def oauth_accounts(record):
    """The sign-ins a connector has: the one in use first."""
    return _accounts_of(record.get('oauth'), record.get('otherAccounts'))


def _switch(holder, key, others_key, account_id):
    """Make another saved sign-in the one in use. Returns False when there is no such account."""
    others = holder.get(others_key) or []
    pick = next((x for x in others if x.get('secretId') == account_id), None)
    if not pick: return (holder.get(key) or {}).get('secretId') == account_id
    others.remove(pick)
    if holder.get(key): others.insert(0, holder[key])
    holder[key] = pick; holder[others_key] = others
    if not others: holder.pop(others_key, None)
    return True


def _remove(holder, key, others_key, account_id):
    """Take one sign-in out (the one in use when no id is given). Returns its Keychain id; another account takes over when there is one."""
    active, others = holder.get(key), holder.get(others_key) or []
    if account_id and not (active and active.get('secretId') == account_id):
        pick = next((x for x in others if x.get('secretId') == account_id), None)
        if pick: others.remove(pick)
    else:
        pick = holder.pop(key, None)
        if others: holder[key] = others.pop(0)
    if others: holder[others_key] = others
    else: holder.pop(others_key, None)
    return (pick or {}).get('secretId')


def oauth_switch(store, connector_id, account_id, name=None):
    """Choose which account a connector uses, or rename one."""
    with store.lock:
        record = next((c for c in store.data['connectors'] if c['id'] == connector_id), None)
        if not record: raise LookupError('找不到這個連接器。')
        if name is not None:
            if not isinstance(name, str) or not name.strip() or len(name) > 40: raise ValueError('請輸入 1–40 字的帳號名稱。')
            pick = next((x for x in ([record.get('oauth')] if record.get('oauth') else []) + (record.get('otherAccounts') or []) if x.get('secretId') == account_id), None)
            if not pick: raise LookupError('找不到這個帳號。')
            pick['name'] = name.strip()
        elif not _switch(record, 'oauth', 'otherAccounts', account_id): raise LookupError('找不到這個帳號。')
        connector_touch(record['id']); store.save()


def oauth_logout(store, connector_id, account_id=None, everything=False):
    """Sign one account out of a connector (the one in use by default), or all of them."""
    gone = []
    with store.lock:
        record = next((c for c in store.data['connectors'] if c['id'] == connector_id), None)
        while record and (record.get('oauth') or record.get('otherAccounts')):
            removed = _remove(record, 'oauth', 'otherAccounts', account_id); gone.append(removed)
            if not everything or not removed: break
        if record: connector_touch(record['id'])
        store.save()
    for blob_id in gone:
        if blob_id: blob_delete(blob_id)


def connector_blob_ids(record):
    """Every Keychain item holding a sign-in for this connector."""
    return [x['secretId'] for x in ([record.get('oauth')] if record.get('oauth') else []) + list(record.get('otherAccounts') or []) if x.get('secretId')]


def oauth_page(message):
    return ('<!doctype html><meta charset="utf-8"><title>Zook</title><body style="font:16px -apple-system,sans-serif;display:grid;place-items:center;height:90vh;color:#333">'
            '<p>%s</p></body>' % html.escape(message)).encode()


# ---- Google account (Gmail, Calendar, Drive, Sheets) with the user's own Google Cloud client.
GOOGLE_ID = 'builtin:google'
GOOGLE_READ = ('https://www.googleapis.com/auth/gmail.readonly', 'https://www.googleapis.com/auth/calendar.readonly', 'https://www.googleapis.com/auth/drive.readonly')  # drive.readonly also lets sheets_read read a Sheet
GOOGLE_WRITE = ('https://www.googleapis.com/auth/gmail.send', 'https://www.googleapis.com/auth/calendar.events', 'https://www.googleapis.com/auth/drive.file',
                'https://www.googleapis.com/auth/gmail.compose', 'https://www.googleapis.com/auth/spreadsheets')  # drafts and Sheets (#409): an account signed in before must sign in again


def _google_endpoints():
    test = os.environ.get('ZOOK_GOOGLE_API', '')  # tests point this at a stand-in on this Mac
    at = urllib.parse.urlparse(test)
    if at.scheme == 'http' and at.hostname == '127.0.0.1' and not at.username and not at.password: return test + '/authorize', test + '/token', test + '/gmail/v1/users/me/profile'
    return 'https://accounts.google.com/o/oauth2/v2/auth', 'https://oauth2.googleapis.com/token', 'https://gmail.googleapis.com/gmail/v1/users/me/profile'


def google_begin(app, client_id, client_secret, write, add=False):
    """Start signing in to Google. Returns the page to open in the browser. Adding an account reuses the client already saved."""
    if secret_hung(): raise ValueError(KEYS_LATER)  # said before the browser opens
    if add:
        with app.store.lock: saved = dict(app.store.data['settings'].get('google') or {})
        kept = blob_get(saved.get('secretId')) or {}
        if not kept and blob_unread(saved.get('secretId')): raise ValueError(KEYS_LATER)
        if not saved.get('clientId') or not kept.get('secret'): raise ValueError('請先登入第一個 Google 帳號。')
        client_id, client_secret, write = saved['clientId'], kept['secret'], bool(saved.get('write'))
    if not isinstance(client_id, str) or not re.fullmatch(r'[A-Za-z0-9._-]{10,200}', client_id.strip()): raise ValueError('用戶端編號格式不對，請從 Google Cloud 複製完整的一串。')
    if not isinstance(client_secret, str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{8,200}', client_secret.strip()): raise ValueError('用戶端密鑰格式不對，請從 Google Cloud 複製完整的一串。')
    authorize, token, _ = _google_endpoints()
    redirect = 'http://127.0.0.1:%d/oauth/callback' % app.server_address[1]
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    flows = app.__dict__.setdefault('oauth_flows', {})
    flows[state] = dict(kind='google', connector='', url='', verifier=verifier, meta=dict(token=token, resource='', local=_same_place(token, None)), client=client_id.strip(), secret=client_secret.strip(), redirect=redirect, write=bool(write), add=bool(add), replace=((app.store.data['settings'].get('google') or {}).get('secretId')), at=time.time())
    query = dict(response_type='code', client_id=client_id.strip(), redirect_uri=redirect, state=state, code_challenge=challenge, code_challenge_method='S256',
                 scope=' '.join(GOOGLE_READ + (GOOGLE_WRITE if write else ())), access_type='offline', prompt='consent select_account' if add else 'consent')
    return authorize + '?' + urllib.parse.urlencode(query)


def google_finish(store, flow, kept):
    if not kept.get('refresh'): raise RuntimeError('Google 沒有給長期授權，請再登入一次並同意所有項目。')
    try: _, _, profile = _oauth_request(_google_endpoints()[2], headers={'Authorization': 'Bearer ' + kept['access']}, local=flow['meta']['local'])
    except RuntimeError: profile = {}
    email = str(profile.get('emailAddress') or '')[:200]
    blob_id = ID(); blob_set(blob_id, kept); gone = []
    new = dict(secretId=blob_id, clientId=flow['client'], tokenEndpoint=flow['meta']['token'], local=flow['meta']['local'], write=flow['write'], email=email, name=email or 'Google 帳號', signedInAt=NOW())
    with store.lock:
        st = store.data['settings']; now = st.get('google'); others = st.setdefault('googleOthers', [])
        listed = [x for x in [now] + others if x]
        # The same address is the same account, whichever button started the sign-in. Otherwise signing in again refreshes the account it was started for.
        target = next((x for x in listed if email and x.get('email') == email), None) or (None if flow.get('add') else next((x for x in listed if x.get('secretId') == flow.get('replace')), None))
        if target: gone.append(target.get('secretId')); target.clear(); target.update(new)
        elif now: others.append(new)  # another account; the default stays as it is
        else: st['google'] = new
        if not others: st.pop('googleOthers', None)
        st['sharedMcp'] = list(dict.fromkeys((st.get('sharedMcp') or []) + [GOOGLE_ID])); store.save()
    for old in gone:
        if old: blob_delete(old)


def google_access(store):
    with store.lock: info = dict(store.data['settings'].get('google') or {})
    def lost():  # only the account that was refused, even if another one has become the default meanwhile
        with store.lock:
            st = store.data['settings']
            if _mark_lost([st.get('google')] + list(st.get('googleOthers') or []), info.get('secretId')): store.save()
        return ''
    return oauth_token(info, '', lost)


def google_accounts(store):
    with store.lock: st = store.data['settings']; return _accounts_of(st.get('google'), st.get('googleOthers'))


def google_switch(store, account_id):
    with store.lock:
        if not _switch(store.data['settings'], 'google', 'googleOthers', account_id): raise LookupError('找不到這個帳號。')
        store.save()


def google_logout(store, account_id=None):
    """Sign one Google account out (the one in use by default). The connector is switched off when none is left."""
    with store.lock:
        st = store.data['settings']; gone = _remove(st, 'google', 'googleOthers', account_id)
        if not st.get('google'): st['sharedMcp'] = [x for x in st.get('sharedMcp') or [] if x != GOOGLE_ID]
        store.save()
    if gone: blob_delete(gone)


def oauth_needs_login(store, connector_id):
    """True only after the sign-in was really refused, not while its service is merely unreachable."""
    with store.lock:
        record = next((c for c in store.data['connectors'] if c['id'] == connector_id), None) or {}
        info = record.get('oauth') or {}
        return bool(info.get('needsLogin')) or bool(info) and info.get('url') != record.get('url')


def google_needs_login(store):
    with store.lock: return bool((store.data['settings'].get('google') or {}).get('needsLogin'))


def google_unread(store):
    with store.lock: return blob_unread((store.data['settings'].get('google') or {}).get('secretId'))
