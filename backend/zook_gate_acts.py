# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load): what single programs do that is a boundary: git and gh, curl and wget, copying
to another computer, publishing and uploading, a command line handed to a program as text (trap, git rebase --exec …), and a file
emptied by the very command that reads it."""

VARIED = '（目的地要執行時才知道）'
NO_SITE = '（目的地看不出來）'


# ---- git and gh
GIT_RUNS = re.compile(r'(?i)^(?:core\.(?:sshcommand|editor|pager|hookspath|fsmonitor|askpass|gitproxy)|sequence\.editor|diff\.external|pager\..+|credential(?:\..+)?\.helper|gpg(?:\..+)?\.program|'
                      r'(?:diff|merge|filter)\..+\.(?:textconv|command|driver|clean|smudge|process|cmd)|(?:difftool|mergetool)\..+\.cmd)$')  # settings git runs as a program


def _git_setting(text):
    """git -c KEY=VALUE: a setting git runs (an alias, an editor, a hook folder) that is not a plain viewer: what it does is not known here."""
    key, _, value = text.partition('=')
    if key.lower().startswith('alias.') or GIT_RUNS.match(key) and os.path.basename((value.split() or [''])[0]) not in PLAIN_VIEWERS | {'', 'null', 'false', 'osxkeychain', 'store', 'cache'} or GIT_RUNS.match(key) and set(value) & set(';|&$`!'):
        return [_hit('unclear', '（git 的設定 %s 會執行其他指令）' % _word(key))]
    return []


def _git(args, depth=0):
    i, found = 0, []
    while i < len(args):
        a = args[i]
        if not a.startswith('-'): break
        if a == '-c' and i + 1 < len(args): found += _git_setting(args[i + 1])
        if a in GIT_VALUED: i += 2; continue
        if a in GIT_FLAGS or (a.split('=', 1)[0] in GIT_VALUED and '=' in a): i += 1; continue
        return found + [_hit('unclear', '（git 的選項 %s 看不懂）' % _word(a.split('=', 1)[0].lstrip('-')))]
    if i >= len(args): return found
    sub, rest = args[i], args[i + 1:]
    plain = [a for a in rest if not a.startswith('-')]
    if sub == 'push' or sub in ('lfs', 'subtree', 'svn') and plain[:1] in (['push'], ['dcommit']) or sub == 'send-pack':
        if sub == 'push' and not _TEXT[0]: return found + [_pushed(rest)]
        plain = plain[1:] if sub in ('lfs', 'svn') else [] if sub == 'subtree' else plain
        where = _host(plain[0]) if plain and ('://' in plain[0] or '@' in plain[0]) else _word(plain[0]) if plain else ''
        return found + [_hit('send', 'git push 到 %s' % (where or '預設的遠端'))]
    if sub == 'send-email': return found + [_hit('send', 'git send-email')]
    if sub == 'credential' or sub.startswith('credential-'): return found + [_hit('secret', 'git ' + _word(sub))]
    lost = _git_loses(sub, rest, plain, None if '-C' in args[:i] or any(a.startswith(('--git-dir', '--work-tree')) for a in args[:i]) else _here()) if sub == 'clean' or not _TEXT[0] else None
    if lost is not None: found.append(_hit('delete', lost))
    if sub == 'config' and len(plain) > 1:
        key, value = plain[-2:] if plain[0] in ('set',) else plain[:2]
        if key.lower().startswith('alias.'): found += command_boundaries(value[1:], depth + 1) if value.startswith('!') else _git(value.split(), depth + 1) if depth < 4 else []
    return found


def _is_version(name, alone, where):
    """git checkout NAME switches to it, though a file has that name too: a branch or tag here (then git switches or stops, and throws
    nothing away), or the only word where there is no git project. where: the folder git runs in, None when not known."""
    if where is None or re.search(r'\.\.|^[/~:.]', name): return False
    if name in ('HEAD', '@', '-'): return True
    top = os.path.realpath(where)
    while not os.path.exists(os.path.join(top, '.git')):
        if top == os.path.dirname(top): return alone
        top = os.path.dirname(top)
    at = os.path.join(top, '.git')
    try:
        if os.path.isfile(at):  # a worktree: its branches are in the main folder's
            with open(at, encoding='utf-8') as f: at = os.path.join(top, f.read(4096).split(':', 1)[1].strip())
            with open(os.path.join(at, 'commondir'), encoding='utf-8') as f: at = os.path.join(at, f.read(4096).strip())
        if any(os.path.isfile(os.path.join(at, r, name)) for r in ('refs/heads', 'refs/tags', 'refs/remotes')): return True
        with open(os.path.join(at, 'packed-refs'), encoding='utf-8', errors='replace') as f: return any(x.rstrip().endswith((' refs/heads/' + name, ' refs/tags/' + name, ' refs/remotes/' + name)) for x in f)
    except (OSError, IndexError): return False


def _git_loses(sub, rest, plain, where=None):
    """What a git command throws away that is not in any commit, or a branch or its history: said on the card; None when nothing is."""
    opts = _options(rest)
    if sub == 'checkout' and '--' not in rest and plain and _is_version(plain[0], len(plain) == 1, where): plain = plain[1:]
    short = lambda letter: any(re.fullmatch(r'-\w*%s\w*' % letter, a) for a in opts)
    has = lambda *names: any(a.split('=', 1)[0] in names for a in opts)
    files = _names(_placed([a for a in (rest[rest.index('--') + 1:] if '--' in rest else plain)
                           if sub != 'checkout' or '--' in rest or a in ('.', ':/') or os.path.lexists(_abs(a))]))  # git checkout HEAD FILE
    if sub == 'clean': return '（git clean）' if any(re.fullmatch(r'-\w*f\w*', a) or a == '--force' for a in rest) else None  # with -n too: an n may be -e's value or a file
    if sub == 'reset': return '（git reset --hard，還沒存進版本的修改會不見）' if has('--hard') else None
    if sub == 'restore': return '%s 還沒存進版本的修改' % files if not has('--staged') and not short('S') or has('--worktree') or short('W') else None
    if sub in ('checkout', 'switch') and (short('f') or has('--force', '--discard-changes')): return '（git %s 強制切換，還沒存進版本的修改會不見）' % sub
    if sub == 'checkout' and ('--' in rest and rest[-1] != '--' or not (short('b') or short('B') or has('--orphan')) and any(a in ('.', ':/') or os.path.isfile(_abs(a)) for a in plain)): return '%s 還沒存進版本的修改' % files
    if sub == 'rm': return files if not has('--cached', '--dry-run') and not short('n') else None
    if sub == 'stash' and plain[:1] in (['drop'], ['clear']): return '（git stash %s，暫存的修改）' % plain[0]
    if sub == 'branch' and (short('D') or (short('d') or has('--delete')) and (short('f') or has('--force'))): return 'git 分支 %s' % '、'.join(filter(None, map(_word, plain)))
    if sub == 'worktree' and plain[:1] == ['remove']: return 'git worktree %s' % _names(_placed(plain[1:]))
    if sub == 'reflog' and plain[:1] in (['expire'], ['delete']) or sub == 'gc' and any(re.fullmatch(r'--prune=(?:now|all)', a) for a in rest) or sub == 'prune' or sub == 'update-ref' and short('d'):
        return '（git %s，找回舊版本要用的紀錄）' % sub
    return None


GH_KEYS = (['ssh-key', 'add'], ['ssh-key', 'delete'], ['gpg-key', 'add'], ['gpg-key', 'delete'])
GH_MORE = {'add', 'rename', 'enable', 'disable', 'develop', 'unarchive', 'unlock', 'pin', 'unpin', 'revert', 'item-add', 'item-edit', 'item-create', 'item-delete', 'item-archive', 'field-create', 'field-delete', 'link', 'unlink', 'copy', 'mark-template', 'update-branch'}


def _gh(args):
    subs = _positional(args, GH_VALUED)
    if subs[:1] == ['auth'] and subs[1:2] and subs[1] in ('token', 'login', 'logout', 'refresh', 'setup-git'): return [_hit('secret', 'gh auth ' + subs[1])]
    repo = next((args[i + 1] for i, a in enumerate(args[:-1]) if a in ('-R', '--repo')), '') or next((a.split('=', 1)[1] for a in args if a.startswith('--repo=')), '')
    where = (' 到 ' + _word(repo)) if _word(repo) else ''
    if not _TEXT[0] and (subs[:2] in GH_KEYS or subs[:2] == ['repo', 'deploy-key'] and subs[2:3] in (['add'], ['delete'])):  # who may sign in to the account or the repository
        return [_hit('secret', '更改 GitHub 帳號或專案的登入金鑰（gh %s）%s' % (' '.join(subs[:3] if subs[0] == 'repo' else subs[:2]), where))] + ([_hit('send', 'gh %s%s' % (' '.join(subs[:2]), where))] if any(a in GH_ACTIONS for a in subs[1:4]) else [])
    if subs[:1] == ['api']:
        if any(a.split('=', 1)[0] in ('--field', '--raw-field', '--input') or re.match(r'-i*[fF]', a) for a in args) or any(re.fullmatch(r'(-i*X|--method)=?(POST|PUT|PATCH|DELETE)?', a, re.I) for a in args):
            return [_hit('send', 'gh api %s%s' % (_short(_word(subs[1]) if subs[1:2] else '', 50), _gh_deletes(args)))]
        return []
    if any(a in GH_ACTIONS for a in subs[1:4]) or subs[1:2] and subs[1] in GH_MORE and not _TEXT[0] and subs[0] not in ('search', 'alias', 'extension', 'browse'):
        if subs[1:2] == ['develop'] and any(a in ('-l', '--list') for a in args): return []
        return [_hit('send', 'gh %s%s%s' % (' '.join(_word(a) for a in subs[:2] if _word(a)), _gh_target(subs, args), where))]
    return []


# ---- sending out
LOOPBACK = {'localhost', '127.0.0.1', '0.0.0.0', '::1'}


def _line_sets():
    """{NAME: the texts this line puts in it, wherever it does}: read once for all names."""
    key = ('line sets', tuple(_LINES))
    if key not in _FOLDERS[0]:
        held = _FOLDERS[0][key] = {}
        for m in (m for x in _LINES for m in re.finditer(r"""(?<![\w$])([A-Za-z_]\w*)\+?=("[^"]*"|'[^']*'|[^\s;&|]*)|\bfor\s+(\w+)\s+in\b([^;\n]*)""", x)): held.setdefault(m.group(1) or m.group(3), []).append(m.group(2) or m.group(4) or '')
    return _FOLDERS[0][key]


def _may_hold(name):
    """What this line may put in NAME, also where it is not sure to; None when it does in a way not read here (an array, read, eval, $'…')."""
    if _is_array(name) or _sources() or any(re.search(SETS_AGAIN % ((re.escape(name),) * 3), x) for x in _LINES): return None
    held = _known(name); held = _line_sets().get(name, []) if held is None else held
    return None if any("$'" in v for v in held) else [v for v in held if '$(' not in v and '`' not in v]


MOST_NAMES = 20  # variables followed for one address: more is refused, not followed


def _pattern_said(urls):
    """Why a curl that sends to one of these is refused: {} or [] in it may be many addresses (-g can be undone by a later option). ''
    when there is none: a plain ${NAME} is no pattern, but what this line puts in it may be."""
    todo, seen, said = [(u, r'\$\{(\w+)\}') for u in urls], set(), ''
    while todo:
        text, names = todo.pop(); new = set(re.findall(names, text)) - seen; seen |= new
        held = [_may_hold(n) for n in new] if len(seen) <= MOST_NAMES else [None]
        todo += [(v, r'\$\{?(\w+)') for vs in held for v in vs or ()]
        text = re.sub(r'\$\{\w+\}', '', text)
        if set(re.sub(r'\$\{\w[^{}]*\}', '', text)) & set('{}[]'): return '這個 curl 的網址是一個樣式（例如 {a,b} 或 [1-3]），會展開成好幾個目的地'
        if None in held or set(text) & set('{}[]'): said = '這個 curl 的網址用了 ${…} 變數，看不出會傳到哪裡'
        if len(seen) > MOST_NAMES: break
    return said


def _proxy_unread(words):
    """Why a curl that sends through one of these is refused: its proxy is written as a pattern or a ${NAME:-…}; [::1] is an address."""
    given = [re.sub(r'\[[0-9A-Fa-f.]*:[0-9A-Fa-f.]*:[0-9A-Fa-f:.]*(?:%\w+)?\](?=:\d|/|$)', '', v or '') for k, v in words if k in CURL_PROXIES and k not in ('-x', '--proxy')]
    return '這個 curl 的代理主機用了樣式或 ${…} 變數，看不出會經過哪裡' if given and _pattern_said(given) else ''


def _many_said(urls, files):
    return '一個 curl 指令裡有多次傳送（%d 個目的地、%d 個檔案）' % (len(urls), len(files))


def _curl_sends(words):
    return any(k in CURL_SEND or k in ('-X', '--request') and (v or '').upper() not in ('GET', 'HEAD', '') for k, v in words) or any(k == '--url-query' and re.match(r'[^=@]*@', v or '') or k in ('-H', '--header') and (v or '')[:1] == '@' for k, v in words)


UNSURE = '這個 curl 的網址或代理寫法太複雜，看不準會經過哪裡、傳到哪裡'


def _bare_names(text):
    """The variables written out of "…" somewhere in the text; one in '…', or in a "…" that may begin in a comment, is counted too."""
    def kept(m): return m.group() if m.group()[0] == "'" or '\n' in m.group() and '#' in text else ' '
    return set(re.findall(r'\$\{?(\w+)', re.sub(r''''[^']*'|"(?:[^"\\]|\\.)*"|\\.''', kept, text, flags=re.S)))


def _curl_unsure(args, whole):
    """Why a curl with a ${NAME} in its address, or with one of the newer proxy options, is refused as it was before those were read: only a
    form that is plain and sure is asked about. A proxy's value that looks like an option was read as that option: refused, sent or not."""
    raw, filled = _curl_words(args), _curl_words(_filled(args)); kinds = CURL_PROXIES - {'-x', '--proxy'}
    through = [v or '' for k, v in raw if k in kinds]
    if any((v or '')[:1] == '-' for k, v in raw + filled if k in kinds): return UNSURE
    named = through + [v for k, v in raw if k in ('', '--url') and '${' in v]
    if not named or not (_curl_sends(raw) or _curl_sends(filled)): return ''
    by_env = len(_env_proxies())
    outer = '\n'.join(_LINES[:-1]).replace(_LINES[-1], ' ') if _LINES[1:] else ''  # what another shell sets may not reach this one
    if any(re.search(r'(?<![\w$])%s\+?=' % n, outer) for v in named for n in set(re.findall(r'\$\{?(\w+)', v))): return UNSURE
    if any((v or '')[:1] == '-' for k, v in raw + filled if k in CURL_PROXIES) or by_env and '(' in _LINES[-1]: return UNSURE
    if len(re.findall(r'(?i)_proxy\b', '\n'.join(_LINES))) != by_env: return UNSURE  # set, exported or taken away somewhere else: outside this shell, say
    if any(isinstance(v, _Literal) or set(re.sub(r'\$\{?\w+\}?', '', v)) & set('$`') or GLUED in v for v in named): return UNSURE
    if any('$ZOOKSUB' in v or not _varied(x) and _proxy_named(x) == PROXY_UNSEEN for v in through for x in _filled([v]) or ['']): return UNSURE
    alone = not by_env and not any(k in CURL_PROXIES for k, _ in raw)
    if (len(named) > len(through) or any(a in kinds for a in _filled(args))) and any(not _varied(x) and (_proxy_named(x) == PROXY_UNSEEN or _proxy_named(x).lower() != _host(x).lower()) for k, v in filled if k in ('', '--url') for x in [v or '']): return UNSURE  # intranet/upload: which computer is not sure
    bare, resplit = _bare_names(whole), bool(re.search(r'\bIFS\b', '\n'.join(_LINES)))
    for a in args:  # what is not in quotes may be several words
        names = [n for n in re.findall(r'\$\{?(\w+)', a) if n in bare]
        if not names or isinstance(a, _Literal): continue
        held = [_known(n) for n in names]
        if resplit or any(re.search(r'[\s*?\[\]]', v) for vs in held for v in vs or ()): return UNSURE
        if None in held and not (alone and re.fullmatch(r'\$\{\w+\}', a)): return UNSURE
    return ''


def _curl(args, whole):
    """What a curl command sends, and where to; one that only fetches, but puts what a command printed or a variable not known here into
    its address or a header, sends that too."""
    words = _curl_words(args)
    keys = {k for k, _ in words}
    sends = _curl_sends(words)
    urls, files = [v for k, v in words if k in ('', '--url')], _curl_files(words)
    if sends and keys & {'-K', '--config'}: return [('split', '這個 curl 指令從設定檔讀取要傳的內容和目的地，看不出會傳幾次、傳到哪裡')]
    if sends and (why := _pattern_said(urls) or _proxy_unread(words)): return [('split', why)]
    if sends and (len(urls) > 1 or len(files) > 1 or '--next' in keys or '-:' in keys):  # several sends in one call: each must be shown on its own
        return [('split', _many_said(urls, files))]
    where = next((w for w in map(_host, urls) if w and '$' not in w), VARIED if any('$' in u or GLUED in u for u in urls) else NO_SITE if urls else '')
    through = '' if _TEXT[0] else _proxied(words)
    if sends:
        kind, said = _posted(words, files, where or '網路', whole)
        return [(kind, said if through in said else said + through)]  # never left out for being long: a card too long is refused
    if urls and all(_host(u) in LOOPBACK for u in urls) and not keys & (CURL_PROXIES | {'--resolve', '--connect-to'}): return []
    marks = _file_marks('curl')
    told = CURL_PROXIES | {'-U', '--proxy-user', '--proxy-header', '', '--url', '--url-query', '-H', '--header', '-A', '--user-agent', '-e', '--referer', '-b', '--cookie', '-u', '--user', '--oauth2-bearer', '-Q', '--quote'}
    carried = [v for k, v in words if k in told and v and (_carries(v, whole) or any(m in v and (m != v or k not in ('', '--url')) for m in marks))]
    return [_hit('send', '%s%s（網址或標頭帶入指令讀出的內容）' % (_sites(urls) if len(urls) > 1 and _PLAIN[0] and not _TEXT[0] else '到 ' + (where or '網路'), through))] if carried else []


def _wget(args, whole):
    values, addresses = _wget_words(args); marks = _file_marks('wget')
    if any(a.startswith(WGET_SEND) for a in args): return [_hit('send', '可能送出資料或檔案內容，' + _sites(args) if _PLAIN[0] and not _TEXT[0] else '到 %s' % (VARIED if '$' in _url_hosts(args) else _url_hosts(args) or (VARIED if any(map(_varied, addresses)) else '網路')))]
    told = addresses + values.get('U', []) + [a for i, a in enumerate(args) if re.match(r'--(?:header|user-agent|referer|user|password|http-user|http-password)\b', a) or i and args[i - 1] in ('--header', '--user-agent', '--referer', '--user', '--password')]
    if all(_host(u) in LOOPBACK for u in addresses) or not any(_carries(v, whole) or any(m in v and m != v for m in marks) for v in told): return []
    return [_hit('send', _sites(addresses) + '（網址或標頭帶入指令讀出的內容）')]


def _copies_out(args, name):
    """scp, rsync, sftp to another computer: its name may come from a variable of the line, or one not known here (then it is asked)."""
    plain = [a for a in args if not a.startswith('-')]
    away = lambda a: _remote(a) or re.match(r'(?:rsync|scp|sftp)://', a)
    unsure = [a for a in plain if not _TEXT[0] and (set(_expand(a)) & set('$`') or GLUED in a) and (a is plain[-1] and re.match(r'\$|`|\S*' + GLUED, _expand(a)) or ':' in a)]
    if name not in ('sftp', 'ftp') and not any(map(away, plain)) and not unsure: return []
    local = [a for a in plain if not away(a) and a not in unsure] if name in ('scp', 'rsync') else []
    where = '、'.join(dict.fromkeys(_host(a) for a in plain if away(a) or name in ('sftp', 'ftp') and a not in unsure))
    said = '%s到 %s' % (('檔案 %s ' % _names(_placed(local))) if local else '', where or (VARIED if unsure else '其他電腦'))
    return [_hit('send', said) if _TEXT[0] else _fit('send', _copied(args, name, unsure) or said, said)]


APPLE_SEND = re.compile(r'''(?is)application\s*\(?\s*["'](?:Mail|Messages|Microsoft Outlook|Outlook|郵件|訊息|Slack|Telegram|WhatsApp|LINE|Spark|Airmail)["'].*?\bsend\b''')


def _uploads(name, args, whole):
    """Programs whose work is to publish, upload or send: only the subcommands that do (UPLOADERS)."""
    if name.startswith('python') and args[:1] == ['-m'] and args[1:2] and args[1] in ('twine', 'awscli', 'httpie', 'flit', 'smtplib'): name, args = {'awscli': 'aws', 'httpie': 'http'}.get(args[1], args[1]), args[2:]
    plain = _positional(args, UPLOAD_VALUED)
    said = ' '.join(plain)
    if any(a in ('--help', '-h', '--version', '--dry-run', '--dryrun') for a in args) or name == 'vercel' and '-v' in args: return []
    found = UPLOADERS[name].match(said) if name in UPLOADERS else None
    if name in ('docker', 'podman') and '--push' in args or found and _uploads_away(name, plain):
        return [_hit('send', ' '.join([name] + [w for w in map(_word, _shown(args, UPLOADERS[name], found)[:2] if found else plain[:2]) if w]))]
    if name == 'aws' and plain[:1] == ['s3'] and plain[1:2] in (['cp'], ['sync'], ['mv']) and plain[-1].startswith(('s3:', '$')): return [_hit('send', '到 %s' % (_host(plain[-1]) or 'aws s3'))]
    if name in HTTP_CLIENTS and '--offline' not in args and (any(re.fullmatch(r'(?i)post|put|patch|delete', a) for a in plain[:2]) or any(re.match(r'[\w.\[\]-]+(?::?=(?!=)|@)', a) for a in plain[1:])):
        return [_hit('send', _sites([a for a in plain if not re.match(r'[\w.-]+:?[=@]', a)], '網路'))]
    if name in HTTP_CLIENTS and '--offline' not in args:  # only fetches, with what was read in the address or a header
        marks = _file_marks(name); told = [a for a in args if _carries(a, whole) or any(m in a and m != a for m in marks)]
        away = [a for a in plain if not re.fullmatch(r'(?i)get|head|options', a) and not re.match(r':\d*(?:/|$)', a) and _host(a) not in LOOPBACK]  # http :3000/x is this Mac
        if told and away: return [_hit('send', _sites(away) + '（網址或標頭帶入指令讀出的內容）')]
    if name in ('lp', 'lpr'): return [_hit('send', '檔案 %s 到印表機' % (_names(_placed(plain[-1:])) or ''))]
    if name in ('shortcuts', 'automator') and (name == 'automator' or plain[:1] == ['run']): return [_hit('unclear', '（捷徑或自動化流程會做什麼，這裡看不到）')]
    return []


def _uploads_away(name, plain):
    """rclone, gsutil and the like copy both ways: only when what they write is not on this Mac."""
    if name not in ('rclone', 'gsutil', 'gcloud', 'azcopy', 's3cmd', 'mc', 'b2', 'skopeo'): return True
    if name == 'gcloud' and 'storage' not in plain[:1] or name in ('skopeo', 'b2') or plain[1:2] == ['bisync']: return True
    to = plain[-1] if name != 'rclone' or len(plain) > 2 else ''
    return '://' in to or '$' in to or bool(re.match(r'[\w-]+:', to)) or name == 'mc'


# ---- a command line handed on as text, and what is read again as commands
def _handed(name, args, words, stripped, whole, depth):
    """The boundaries in a command another program is given to run: trap 'x' EXIT, git submodule foreach, fd -x, watch 'x', tmux …"""
    line, argv, tail = [], [], lambda i: args[i:]
    if name == 'trap':
        given = [a for a in args if a not in ('--', '-', '-p', '-l')]
        line = given[:1] if len(given) > 1 else []
    elif name in ('fd', 'fdfind'):
        argv = _fd_runs(args)[1]
    elif name in ('tmux', 'screen') or name in ('hyperfine', 'concurrently'):
        line = [a for a in args if re.search(r'\s', a) and not a.startswith('-')] or ([' '.join(a for a in args[1:] if a not in ('Enter', 'C-m'))] if name == 'tmux' else [])
    elif name == 'git':
        at = _git_command(args)
        sub, rest = (args[at], args[at + 1:]) if at is not None else ('', [])
        if sub == 'submodule' and 'foreach' in rest: line = [' '.join(a for a in rest[rest.index('foreach') + 1:] if a not in ('--recursive', '--quiet', '-q'))]
        if sub == 'bisect' and rest[:1] == ['run']: argv = rest[1:]
        if sub in ('rebase', 'filter-branch'):
            line = [rest[i + 1] for i, a in enumerate(rest[:-1]) if a in ('-x', '--exec') or a.endswith('-filter')] + [a.split('=', 1)[1] for a in rest if a.startswith('--exec=')] + [a[2:] for a in rest if re.match(r'-x.', a)]
    elif len(words) > len(stripped) and re.search(r'\s', stripped[0]) and '/' not in stripped[0].split()[0]: line = [' '.join(stripped)]  # watch 'x', npx -c 'x', flock f -c 'x'
    found = [h for x in line if x.strip() for h in command_boundaries(x, depth + 1)]
    if argv and depth < 5: found += _both(argv, lambda w: _argv_boundaries(w, whole, depth + 1))
    code = ' '.join(args)
    if name in ('awk', 'gawk', 'mawk', 'nawk') and re.search(r'\bsystem\s*\(|\|\s*(?:getline|&?\s*")', code) or name in ('vim', 'vi', 'nvim', 'ex') and any(re.match(r'\+?:?\s*(?:silent\s*)?!', a) for a in args) \
            or name == 'sqlite3' and re.search(r'(?:^|\s)\.(?:shell|system)\b', code):
        found.append(_hit('unclear', '（%s 會執行其他指令）' % name))
    if name in ('docker', 'podman') and 'run' in args and any(re.match(r'-v|--volume|--mount', a) for a in args):  # a folder of this Mac, changed from inside
        at = next((i for i, a in enumerate(args) if os.path.basename(a) in DELETE_COMMANDS | SHELLS and i > args.index('run') + 1), None)
        if at is not None: found += [h for h in _argv_boundaries(args[at:], whole, depth + 1) if h[0] in ('delete', 'unclear')]
    return found


# ---- a file emptied
def _prints_nothing(words, read=()):
    """The command prints nothing, or only an end of line: what it is written over is emptied. read: what its input comes from."""
    if not words or words[:2] == ['cat', '/dev/null']: return True  # cat FILE: its input is not read
    if read: return False
    if os.path.basename(words[0]) in (':', 'true') and len(words) == 1: return True
    return words[0] == 'echo' and not ''.join(w for w in words[1:] if w not in ('-n', '-e')).strip() or words[0] == 'printf' and _empty_printf(words[1:])


def _empty_printf(args):
    """printf "", printf '\\n', printf '%s\\n' "": nothing is written (_split leaves an empty word out). With xargs, %s is what it hands on."""
    if args and args[0].strip() in ('', '\\n') and len(args) == 1: return True
    f, n = _at(); argv = f['parts'][n] if f is not None else []
    handed = any(os.path.basename(w) in ('xargs', 'parallel') for w in _redirects(argv)[0])
    return not handed and not ('>>' in argv and '>' not in argv) and not re.sub(r'%s|\\n|\s', '', ''.join(args))


def _full(path):
    return next((x for x in _resolved(path) or [path] if _nonempty(x)), '')


def _pipe_reads(parts, n, piped):
    """What the commands of the pipeline the n-th one is in read, once for all of them."""
    held = _AT[-1]['reads']
    if n not in held:
        first, last, read = n, n, []
        while first in piped: first -= 1
        while last + 1 in piped: last += 1
        for part in parts[first:last + 1]:
            words, given, _ = _redirects(part); words = _start(words)
            if words and os.path.basename(words[0]) not in NOT_OPENED | {'touch', 'ls', 'find', 'stat', 'tee', 'cd'}: read += [w.split('=', 1)[-1] if w.startswith('--') else w for w in words[1:]]
            read += given
        held.update(dict.fromkeys(range(first, last + 1), {os.path.normpath(_expand(r)) for r in _filled([r for r in read if r])}))
    return held[n]


def _emptied_by(parts, n, piped, argv, stripped, name, args):
    """The files with something in them that this command leaves empty: written with > while the same pipeline reads them (sort a > a: the
    shell empties the file first), given nothing (cat /dev/null | tee f, sort -o f /dev/null), or moved to /dev/null."""
    over = [argv[i + 1] for i, w in enumerate(argv[:-1]) if w in ('>', '>|', '&>', '>&') and not re.fullmatch(r'\d+|-', argv[i + 1])]
    plain = [a for a in args if not a.startswith('-')]
    tee = name == 'tee' and not any(re.fullmatch(r'-\w*a\w*|--append', a) for a in args)
    if tee: over += plain
    out = []
    if over:
        same = _pipe_reads(parts, n, piped)
        out = [t for t in over if any(os.path.normpath(_expand(x)) in same for x in _filled([t]))]
        words, given, _ = _redirects(parts[n - 1])
        if tee and (n in piped and _prints_nothing(_start(words), given) or '/dev/null' in _redirects(argv)[1]): out = plain
    if name == 'sort' and '/dev/null' in plain: out += [v for i in range(len(args)) for v in [_short_value(args, i, set(), 'o')] if v]
    if name == 'dd' and 'if=/dev/null' in args: out += [a[3:] for a in args if a.startswith('of=')]
    if name == 'install' and plain[:1] == ['/dev/null']: out += plain[1:]
    hits = [t for t in dict.fromkeys(out) if _full(t)]
    gone = plain[:-1] if name == 'mv' and plain[-1:] == ['/dev/null'] else []
    return ([_hit('delete', '清空 %s 的內容' % _names(_placed(hits)))] if hits else []) + ([_hit('delete', _names(_placed(gone)))] if gone else [])


def _more_lines(parts, n, piped, command, depth, found):
    """What main does not look at, for the n-th simple command of a line: a file it empties, settings that choose what runs, a launcher's
    own files, a command handed on as text, key files among what find lists."""
    words = _redirects(parts[n])[0]; stripped = _start(words); name = os.path.basename(stripped[0]) if stripped else ''
    out = _emptied_by(parts, n, piped, parts[n], stripped, name, stripped[1:]) + _settings(words, stripped, depth) + _shadowed(stripped, depth) + _launch_files(words, stripped, found) + _env_listed(words, stripped)
    out += _handed(name, stripped[1:], words, stripped, command, depth) if stripped else []
    return out + ([] if any(k == 'secret' for k, _ in found + out) else _piped_keys(parts, n, piped, words, stripped))


def _more_acts(name, args, plain, whole, depth, found):
    """What the programs above do, for one simple command."""
    if _TEXT[0]: return []
    out = _uploads(name, args, whole) + _service_acts(name, args, plain, whole)
    if _for_all(name, args) and (run := _launched(name, args, True)): out += _both(run, lambda w: _argv_boundaries(w, whole, depth + 1))
    if name in ('zstd', 'unzstd', 'xz') and '--rm' in args or name in ('7z', '7za', '7zz') and '-sdel' in args: out.append(_hit('delete', '（%s 壓縮後刪除原檔）' % name))
    if name == 'osascript' and APPLE_SEND.search(' '.join(args) + (whole if '<<' in whole else '')): out.append(_hit('send', '（用 AppleScript 寄信或傳訊息）'))
    if name == 'osascript' and '<<' in whole and not any(k == 'delete' for k, _ in found) and re.search(r'\bdelete\b|\bmove\b.*\bto trash\b', whole, re.I): out.append(_hit('delete', '（用 AppleScript）'))
    return out + _through_unseen(name, args, found + out)


# ---- holding a command line to folders
def _line_filled(command, words):
    """These words of a line with what it sets put in, each still one word."""
    if not any('$' in w for w in words): return words
    held = _FOLDERS[0]; _LINES.append(command); _FOLDERS[0] = {}
    try: return _filled(words, False)
    finally: _LINES.pop(); _FOLDERS[0] = held


UPWARD = re.compile(r'(?:^|/)\.[^/]*[*?\[]|^=')  # .*: may be ..; zsh's =ls: where that program is


def _loop_items(command, parts, n, name):
    """What a for loop around the n-th command gives this variable, when each is plain text or a wildcard inside the folder and nothing
    else on the line may set it (for f in a b; do … > "$f.txt"; done); [] when that is not sure."""
    if name in SHELL_OWN or '<<' in command or any(w in MAY_SET or w == '.' for p in parts for w in p) or re.search(r'\bprintf\s+-v|\$\{%s(?!\})' % name, command): return []
    heads, out = 0, []
    for k, p in enumerate(parts):
        p = p[next((i for i, w in enumerate(p) if w not in ('do', 'then', 'else', '{', '!')), len(p)):]
        if p[:3] != ['for', name, 'in']: continue
        heads += 1; depth, end = 1, k
        while depth and end + 1 < len(parts):
            end += 1; first = next((w for w in parts[end] if w not in ('do', 'then', 'else', '{', '!')), '')
            depth += (first in ('for', 'while', 'until', 'select', 'repeat', 'foreach')) - (first == 'done')
        if depth or not k < n < end: continue
        if not p[3:] or any(w[:1] in ('', '/', '~', '=') or '..' in w or set(w) & set('$`\\{}<>') or UPWARD.search(w) for w in p[3:]): return []
        out += p[3:]
    return out if len(re.findall(r'(?<![\w$-])(?<!\$\{)%s(?!\w)' % name, command)) == heads else []


def _each_target(command, parts, n, words):
    """The files these words name, once for each item of the loops around them; $$ is a number. One not known stays as it is written."""
    out = [w if isinstance(w, _Literal) else w.replace('$$', '1') for w in words]
    for name in dict.fromkeys(x for w in out if not isinstance(w, _Literal) for x in re.findall(r'\$\{?([A-Za-z_]\w*)', w)):
        items = _loop_items(command, parts, n, name); used = re.compile(r'\$\{%s\}|\$%s(?![\w\[:])' % (name, name))
        if items and len(items) * len(out) <= 1000: out = [x for w in out for x in ([w] if isinstance(w, _Literal) else dict.fromkeys(used.sub(lambda m: i, w) for i in items))]
    return out


def _command_paths(command):
    """Every file or folder a command line names (its words that look like paths, and where it redirects), for holding it to folders.
    A command that cannot be read is outside, and so is a program given on the line itself (python3 -c, a here-document, a pipe)."""
    unread = ['（無法判讀的指令）']
    parts, clear = _split(_without_inner(command)); piped = _PIPED[0]
    if not clear or _inner(command): return unread
    found, plain = [], [n for n in ('HOME', 'TMPDIR') if os.environ.get(n) and not re.search(r'(?<![\w$])%s(?![\w])(?!\})' % n, re.sub(r'\$\{?%s' % n, '', command))]  # set or read in again on the line: not where it was
    def unseen(w): return not isinstance(w, _Literal) and ('`' in w or any(n not in plain for n in re.findall(r'\$\{?(\w+)', w)) or re.search(r'\$(?!\w|\{\w+\})', w))
    for n, argv in enumerate(parts):
        words, read, written = _redirects(argv); given = words
        targets = _each_target(command, parts, n, _line_filled(command, read + written))
        if any(map(unseen, targets)) or any(UPWARD.search(w) for w in targets if w not in read + written): return unread  # echo x > "$OUT": where it writes is not known here
        words = _start(words); name = os.path.basename(words[0]) if words else ''
        if words and ('$' in words[0] or name in SHELLS | {'eval'}): return unread
        if name in INTERPRETERS or name.startswith('python'):  # its program is on the line, or comes in on its input
            files = [a for a in words[1:] if not a.startswith('-')]
            if _inline_code(name, words[1:]) is not None or not files and (n in piped or read or '<<' in ''.join(argv)) or '-' in words[1:]: return unread
        least = _strip(given)  # main's reading: what it finds is always found
        if least and ('$' in least[0] or os.path.basename(least[0]) in SHELLS | {'eval'}): return unread
        lead = given[:len(given) - len(words)]
        started = given[1:] if any(b in LAUNCHERS or b in LAUNCH_SUBS for b in (os.path.basename(_program(w)) for w in lead)) else []  # lockf FILE /x/tool: the tool too
        for w in words[1:] + least[1:] + started + read + written + targets + [x.split('=', 1)[-1] for x in lead]:
            if w.lower().startswith('file://'): w = _file_url(w)
            if '://' in w: continue
            if name not in ('echo', 'printf') and re.search(r'\$(?!HOME\b|\{HOME\})[\w{]', w): return unread  # where a variable points is not known here
            glued = re.match(r'-[A-Za-z](?=[/~.$])|(?:of|if)=', w)  # -C/path, of=/path
            if glued: w = w[glued.end():]
            if w.startswith(('/', '~', '$HOME', '${HOME}', '..')) or '/' in w or w in ('.', '..'): found.append(_abs(w.split('=', 1)[-1] if w.startswith('--') else w))
        if name == 'cd' and len(words) == 1: found.append(HOME)
    return found
