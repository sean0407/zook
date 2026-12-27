# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load): what an approval card names. Which files a command deletes when another command
lists them (find … | xargs rm), which computer it goes to (past the options that take a value), which way a copy goes, what is sent
along from a pipe or a file, and what runs on the other computer. Only words: nothing here decides what is asked, and what cannot be
told from the line is said to be so."""

UNSEEN = '另一個指令列出的檔案（看不出是哪些）'
OUTPUT = '前一個指令的輸出（內容不明）'
_REMOTE = ['']  # the other computer whose commands are being read (ssh host <<EOF): paths are its own, never looked up here


def _at():
    """(the frame of the line being read, which of its commands), or (None, -1)."""
    f = _AT[-1] if _AT else None
    return (f, f['at']) if f and 0 <= f['at'] < len(f['parts']) else (None, -1)


def _varied(word):
    """The word holds something known only when the line runs."""
    return bool(set(word) & set('$`')) or GLUED in word


def _few(items, most=3):
    """A few of them, and how many in all: never so long that the card is refused."""
    items = list(dict.fromkeys(items))
    return '、'.join(items[:most]) + (' 等 %d 個' % len(items) if len(items) > most else '')


def _fit(kind, said, before):
    """The closer words for one action; the ones before when they would be too long for a card (a card is never refused for its words)."""
    return _hit(kind, said if len(said) + 24 <= MAX_TITLE else before)


# ---- the files deleted, when another command lists them
FIND_AGES = {'-mtime': '天', '-mmin': '分鐘'}
FIND_LIMITS = {'-depth', '-d', '-xdev', '-mount', '-x', '-follow', '-noleaf', '-print', '-print0', '-a', '-and', '-true'}


def _find_words(args, name=''):
    """What find finds, in words: where from, and which files (its conditions before what it does with them: name, or a delete)."""
    starts = _search_roots('find', args)[0]
    i = next((k for k, a in enumerate(args) if a.startswith('-') and not re.fullmatch(r'-[HLPEXdsx]+|-O\d*|-f', a) or a in ('!', '(')), len(args))
    noun, said, hard, no = '檔案和資料夾', [], False, False
    while i < len(args) and not hard:
        a, value = args[i], args[i + 1] if i + 1 < len(args) else ''; i += 1
        if a == '-delete': break
        if a in ('-exec', '-execdir', '-ok', '-okdir'):  # one before the delete chooses what is deleted
            sub = args[i:]; sub = sub[:next((k for k, x in enumerate(sub) if x in (';', '+')), len(sub))]
            hard = not any(os.path.basename(x) in DELETE_COMMANDS | {name} for x in sub); break
        if a in FIND_LIMITS: continue
        if a in ('!', '-not'): no = not no; continue
        i += 1
        named = '（由變數決定）' if _varied(value) else ' ' + _short(value, 40)
        age = re.fullmatch(r'([+-]?)(\d+)', value)
        if a in ('-name', '-iname'): said.append(('名稱不是' if no else '名稱符合') + named)
        elif a in ('-path', '-ipath', '-wholename'): said.append(('路徑不是' if no else '路徑符合') + named)
        elif a == '-type' and value in ('f', 'd') and not no: noun = {'f': '檔案', 'd': '資料夾'}[value]
        elif a == '-empty' and not no: said.append('空的'); i -= 1
        elif a in FIND_AGES and age and not no: said.append({'+': '超過 %s %s沒改過', '-': '%s %s內改過', '': '剛好 %s %s前改過'}[age.group(1)] % (age.group(2), FIND_AGES[a]))
        elif a == '-size' and re.fullmatch(r'[+-]?\d+[ckMGTPwb]?', value) and not no: said.append({'+': '大於 ', '-': '小於 '}.get(value[0], '大小是 ') + value.lstrip('+-'))
        elif a == '-maxdepth': said.append('只到第 %s 層' % _short(value, 5))
        elif a != '-mindepth' or value not in ('0', '1'): hard = True
        no = False
    where = _names(_placed(starts)) or '目前資料夾'
    if hard: return 'find 在 %s 裡找到的部分檔案（條件較複雜，卡片寫不完）' % where
    return 'find 在 %s 裡找到的%s%s' % (where, noun if said else '全部' + noun, '：' + '、'.join(said) if said else '')


def _fd_runs(args):
    """(where fd's -x, -X, --exec or --exec-batch is among its words, also as -Hx, -xrm or --exec=rm; the command it runs)."""
    for i, a in enumerate(args):
        joined = re.match(r'(?:-[^-deEtSjcoCxX]*[xX]|--exec(?:-batch)?(?:=|$))(.*)$', a)
        if joined: return i, [joined.group(1)] * bool(joined.group(1)) + list(args[i + 1:])
    return len(args), []


def _fd_words(args):
    """What fd finds: where it looks (its first word is the pattern)."""
    args = args[:_fd_runs(args)[0]]
    where = _positional(args, {'-e', '--extension', '-t', '--type', '-E', '--exclude', '-d', '--max-depth', '-g', '-S', '--size'})[1:]
    return 'fd 在 %s 裡找到的檔案' % _names(_placed(where or ['.']))


PASSED_ON = FILTERS | {'grep', 'egrep', 'fgrep', 'rg', 'tee', 'gsed', 'gawk', 'xargs', 'tac', 'shuf'}


# What hands on some of the lines it is given, each as it was: the letters of its options that keep it so, and of those that take a value
KEEPS = {'grep': ('viEFGPwxazhsyU', 'em'), 'rg': ('viFPwxazsSN', 'em'), 'sort': ('runfdbMghVRzs', 'ktST'), 'uniq': ('udiz', 'fsw'), 'head': ('zq0123456789', 'n'), 'tail': ('zqr0123456789', 'n'), 'tee': ('ai', ''), 'tac': ('', ''), 'shuf': ('zr', 'n')}
KEEPS.update(dict.fromkeys(('egrep', 'fgrep', 'ggrep'), KEEPS['grep']), ripgrep=KEEPS['rg'])


def _kept(raw, words):
    """The names of the files a command reads its lines from, [] for its input, when it only leaves some of the lines out (grep -v x, sort,
    head -5); None when it may change them, put out others, or is not known here: then the names are not those listed before it."""
    name, args = os.path.basename(words[0]) if words else '', words[1:]
    if len(raw) > len(words) and any(os.path.basename(w) in ('xargs', 'parallel') for w in raw[:len(raw) - len(words)]):  # it is given the names as its own words
        return [] if name in GREPS and any(re.fullmatch(r'-[a-zA-Z]*l[a-zA-Z]*|--files-with-matches', a) for a in args) else None
    if name not in KEEPS: return None
    plain, valued = KEEPS[name]
    for a in _options(args):
        if re.match(r'-[^-]', a) and not re.fullmatch('-[%s]*(?:[%s].*)?' % (plain or '-', valued or '-'), a): return None
        if a.startswith('--') and a.split('=', 1)[0] not in ('--invert-match', '--ignore-case', '--extended-regexp', '--fixed-strings', '--regexp', '--unique', '--reverse', '--lines', '--append', '--line-buffered'): return None
    files = _positional(args, {'-' + c for c in valued} | {'--regexp', '--lines'})
    if name == 'tee': return []
    if name in GREPS and not any(re.match(r'-[^-]*e|--regexp', a) for a in _options(args)): files = files[1:]
    return files


def _file_words(words):
    """The words of a command that name a file there now."""
    return [w for w in words[1:] if not w.startswith('-') and not _varied(w) and os.path.isfile(_abs(str((_placed([w]) or [w])[0])))]


def _lister(parts, last, joined):
    """What lists the names handed on by the pipe that ends at parts[last], in words."""
    k, fewer = last, ''
    while k >= 0:
        raw, read, _ = _redirects(parts[k]); words = _start(raw); name = os.path.basename(words[0]) if words else ''
        args = words[1:]; plain = [a for a in args if not a.startswith('-')]; kept = _kept(raw, words)
        if joined(k) and kept == [] and not read and '<<<' not in parts[k]: fewer = '（再篩選過）'; k -= 1; continue
        if joined(k) and len(raw) > len(words) and any(os.path.basename(w) in ('xargs', 'parallel') for w in raw[:len(raw) - len(words)]): break
        if name == 'find':  # -printf, -exec basename {} …: what it prints is not what it finds
            if any(a in ('-printf', '-ls') or a in ('-exec', '-execdir', '-ok', '-okdir') and os.path.basename(''.join(args[i + 1:i + 2])) not in GREPS | {'test', '['} for i, a in enumerate(args)): break
            return _find_words(args) + fewer
        if name == 'ls': return ('ls 列出的 ' + _names(_placed(plain)) if plain else '目前資料夾裡 ls 列出的檔案') + fewer
        if name in ('cat', 'head', 'tail', 'sort', 'uniq') and _file_words(words): return '%s 裡列出的檔案' % _names(_placed(_file_words(words))) + fewer
        if name in ('echo', 'printf') and plain and not any(map(_varied, plain)) and not fewer and not any('%' in a or '\\' in a for a in plain): return _names(_placed([w for a in plain for w in a.split()]))
        if name == 'git' and _git_command(args) is not None: return 'git %s 列出的檔案' % _word(args[_git_command(args)]) + fewer
        if name in ('fd', 'fdfind') and not _fd_runs(args)[1]: return _fd_words(args) + fewer
        if name in GREPS and kept and len(kept) == 1 and _file_words(['', kept[0]]): return '%s 裡列出的檔案（再篩選過）' % _names(_placed(kept))
        if name in GREPS and any(re.fullmatch(r'-[a-zA-Z]*[lL][a-zA-Z]*|--files(?:-with(?:out)?-match(?:es)?)?', a) for a in _options(args)): return '%s 在 %s 裡找到的檔案' % (name, _names(_placed(_search_roots(name, args)[0])) or '目前資料夾') + fewer
        break
    return UNSEEN


def _name_marks(lead):
    """The marks that stand for a listed name after these words: {} for find -exec, fd -x and parallel, and what xargs -I says."""
    tools = [os.path.basename(w) for w in lead]
    if 'find' in tools and any(a in ('-exec', '-execdir', '-ok', '-okdir') for a in lead) or tools[:1] in (['fd'], ['fdfind']): return ['{}']
    tool = next((i for i, t in enumerate(tools) if t in ('xargs', 'parallel')), None)
    if tool is None: return []
    marks = [v for i in range(tool + 1, len(lead)) for v in [_short_value(lead, i, {'-L', '-n', '-P', '-R', '-S', '-s', '-E', '-d', '-a'}, 'IJ')] if v]
    return marks + (['{}'] if tools[tool] == 'parallel' or any(re.match(r'-i$|--replace', a) for a in lead[tool:]) else [])


def _outer_leads():
    """The words of each command that starts the shell line being read, up to that shell: find -exec (sh -c 'rm {}'), parallel ('rm {}')."""
    for f in _AT[:-1]:
        raw = _redirects(f['parts'][f['at']])[0] if 0 <= f['at'] < len(f['parts']) else []
        yield raw[:next((i for i, w in enumerate(raw) if os.path.basename(w) in SHELLS), len(raw))]


def _handed_names(name):
    """(what hands the program its file names, in words, '' when nothing does; the marks that stand for a name; whether GNU parallel starts
    it, whose ::: is a mark and no name)."""
    f, n = _at()
    if f is None: return '', [], False
    raw, read, _ = _redirects(f['parts'][n])
    at = next((i for i, w in enumerate(raw) if os.path.basename(_program(w)) == name), 0); lead = raw[:at]
    tools, marks = [os.path.basename(w) for w in lead], _name_marks(lead)
    if 'find' in tools and marks == ['{}'] and any(a in ('-exec', '-execdir', '-ok', '-okdir') for a in lead): return _find_words(raw[tools.index('find') + 1:], name), marks, False
    if tools[:1] in (['fd'], ['fdfind']): return _fd_words(raw[1:]), marks, False
    tool = next((i for i, t in enumerate(tools) if t in ('xargs', 'parallel')), None)
    if tool is None: return '', [], False
    parallel = tools[tool] == 'parallel'
    if parallel and any(re.fullmatch(r'::::?\+?', w) for w in raw): return '', marks, True
    files = _arg_files(raw[tool:]) or [r for r in read if not re.fullmatch(r'/dev/(?:fd/\d+|stdin)|-', r)]
    if files: return '%s 裡列出的檔案' % _names(_placed(files)), marks, parallel
    piped = lambda k: k > 0 and _piped_on(f, k - 1)
    return _lister(f['parts'], n - 1, piped) if piped(n) else UNSEEN, marks, parallel


def _printed_names():
    """What the one $( … ) of the line lists, in words (rm $(find …)); '' when there is not exactly one."""
    inner = [x for x in _inner(_LINES[-1]) if x] if _LINES else []
    if len(inner) != 1: return ''
    held = _PIPED[0], _JOINS[0]
    try: parts = _split(_without_inner(inner[0]))[0]; piped = _PIPED[0]
    finally: _PIPED[0], _JOINS[0] = held
    return _lister(parts, len(parts) - 1, lambda k: k in piped) if parts and len(piped) == len(parts) - 1 else ''


def _built_name(name, marks):
    """{}.bak in words: 〈原名〉.bak"""
    bits = re.split('|'.join(map(re.escape, marks)), name); shown = [_word(b) if b else '' for b in bits]
    return '〈原名〉'.join(shown) if all(w or not b for w, b in zip(shown, bits)) else '（看不出名稱）'


def _targets(name, names):
    """The files named for the card: those written on the line, and what hands on the others."""
    if _TEXT[0] or _REMOTE[0]: return _names(_placed(names))
    listed, marks, parallel = _handed_names(name); leads = list(_outer_leads()); outer = [m for lead in leads for m in _name_marks(lead)]
    if parallel or any(os.path.basename(w) == 'parallel' for lead in leads for w in lead): names = [x for x in names if not re.fullmatch(r'::::?\+?', x)]
    if '$ZOOKSUB' in names and names.count('$ZOOKSUB') == 1 and (printed := _printed_names()) and printed != UNSEEN:
        names.remove('$ZOOKSUB'); listed = '、'.join(filter(None, (listed, printed)))
    if any(m in x for x in names for m in outer): marks = marks + outer; listed = listed or UNSEEN  # sh -c 'rm {}': filled in by what starts it
    made = [x for x in names if any(m in x for m in marks)]  # ~/x/{}: a name put together from what is listed
    built = [x for x in made if x not in marks and (os.path.basename(x) not in marks or any(m in os.path.dirname(x) for m in marks))]  # {}.bak: another file than the one listed
    made_all, made = made, [x for x in made if x not in built]
    under = [os.path.dirname(x) for x in made if os.path.dirname(x) and not any(m in os.path.dirname(x) for m in marks)]
    if under and listed: listed = '%s 裡的檔案，名稱來自：%s' % (_names(_placed(under)), listed)
    if built: other = '用名稱組成的 %s（名稱來自：%s）' % (_few([_built_name(x, marks) for x in built]), listed or UNSEEN); listed = '、'.join(filter(None, (listed if made else '', other)))
    return '、'.join(filter(None, (_names(_placed([x for x in names if x not in made_all])), listed)))


def _deleted(name, args, plain):
    """rm, trash and the like: every file named, those after -- too (rm -- '-old name.txt')."""
    if not _TEXT[0]:
        opts = _options(args)
        plain = (_positional(opts, {'-n', '-s'}) if name in ('shred', 'gshred') else [a for a in opts if not a.startswith('-')]) + args[len(opts) + 1:]
    before = _names(_placed(plain)) or '（%s）' % name
    return _fit('delete', _targets(name, plain) or before, before)


def _trashed(name, sources):
    """mv … ~/.Trash: what is moved there."""
    before = '%s（移到垃圾桶）' % _names(_placed(sources))
    return _fit('delete', '%s（移到垃圾桶）' % _targets(name, sources), before)


# ---- the other computer
SSH_LETTERS = {'-' + c for c in 'BbcDEeFIiJLlmOoPpQRSWw'}
NC_LETTERS = {'-' + c for c in 'wpsixXGHIJbqegmoTKPMV'}
GOES_VALUED = {'ssh': SSH_LETTERS, 'scp': {'-' + c for c in 'cDFiJloPSX'}, 'sftp': {'-' + c for c in 'BbcDFiJloPRSsX'}, 'ssh-copy-id': {'-i', '-p', '-o', '-F', '-t'}, 'nc': NC_LETTERS, 'netcat': NC_LETTERS, 'ncat': NC_LETTERS | {'-c'},
               'telnet': {'-l', '-n', '-e', '-b', '-s', '-X', '-k', '-S'}, 'mosh': {'-p', '--ssh', '--predict', '--server', '--client', '--port'}, 'lftp': {'-u', '-p', '-e', '-c', '-f'}, 'ftp': {'-P', '-N', '-o', '-s', '-u', '-q', '-r', '-T'},
               'smbclient': {'-U', '-c', '-W', '-p', '-I', '-D', '-O', '-m', '-A', '-n'},
               'rsync': {'-e', '--rsh', '-f', '--filter', '--exclude', '--include', '--exclude-from', '--include-from', '--files-from', '-T', '--temp-dir', '--bwlimit', '--port', '--password-file', '--log-file', '--rsync-path', '--chmod', '--chown',
                         '-M', '-B', '--block-size', '--timeout', '--contimeout', '--max-size', '--min-size', '--partial-dir', '--backup-dir', '--suffix', '--out-format', '--info', '--debug', '--link-dest', '--compare-dest', '--copy-dest', '--max-delete', '--compress-level', '--iconv', '--sockopts', '--address', '--protocol', '--usermap', '--groupmap'}}


def _through(name, args):
    """（經過 …） when the connection goes through another computer or program: ssh -J, ProxyJump, ProxyCommand, nc -x."""
    if name == 'rsync':
        shell = next((v for i, a in enumerate(args) for v in [a[6:] if a.startswith('--rsh=') else ''.join(args[i + 1:i + 2]) if a == '--rsh' else _short_value(args, i, {'-f', '-T', '-M', '-B'}, 'e')] if v), '')
        return _through('ssh', shell.replace('"', ' ').replace("'", ' ').split()[1:]) if shell else ''
    valued, said = GOES_VALUED.get(name, set()), []
    for i in range(len(args)):
        hop = _short_value(args, i, valued - {'-J', '-x'}, 'x' if name in ('nc', 'ncat', 'netcat') else 'J' if name in ('ssh', 'scp', 'sftp') else '')
        said += [_host(h) or VARIED for h in hop.split(',')] if hop else []
        option = _short_value(args, i, valued - {'-o'}, 'o') if name in ('ssh', 'scp', 'sftp') else None
        m = re.match(r'(?i)\s*Proxy(Jump|Command)\s*[= ]\s*(.+)', option or '')
        if m and m.group(2).strip().lower() != 'none':
            by = re.search(r'(?<![\w.-])[\w-]+(?:\.[\w-]+)+(?![\w/])', m.group(2))
            said.append('、'.join(_host(h) or VARIED for h in m.group(2).split(',')) if m.group(1).lower() == 'jump' else by.group() if by else '另一個程式')
    return '（經過 %s）' % _few(said) if said else ''


def _computer(name, args):
    """(the computer a connecting command goes to, in words; the words after it)."""
    args = _filled(args)
    if name == 'socat':
        found = [m.group(1) for a in args for m in [re.match(r'(?i)(?:tcp|udp|ssl|openssl|sctp|proxy|socks)(?!\w*-?l(?:isten)?:)[\w-]*:\[?([^:,\]]+)', a)] if m]
        return ('、'.join(VARIED if _varied(h) else h for h in found) or '其他電腦'), []
    valued, i, host = GOES_VALUED.get(name, set()), 0, None
    while i < len(args):  # ssh reads its options on both sides of the host
        a = args[i]
        if a == '--' and host is None: i += 1; host = args[i] if i < len(args) else ''; i += 1; break
        if a.startswith('-') and a != '-': i += 2 if _takes_next(a, valued) else 1; continue
        if host is not None: break
        host = a; i += 1
        if name != 'ssh': break
    if name in ('nc', 'ncat', 'netcat') and any(re.fullmatch(r'-[a-zA-Z]*l[a-zA-Z]*|--listen', a) for a in args): return '其他電腦（等對方連進來）', []
    if host is None: return '其他電腦', []
    share = re.match(r'(?://|\\\\)([\w.-]+)', host)
    return VARIED if _varied(host) else share.group(1) if share else _host(host) or (host if re.fullmatch(r'\[?[0-9A-Fa-f:.]+\]?', host) else '其他電腦'), args[i:]


def _remote_does(text, depth=0):
    """What a command line run on the other computer does: what it deletes, as written there, or the names of its programs."""
    held = _PIPED[0], _JOINS[0]
    try: parts, clear = _split(_without_inner(text))
    finally: _PIPED[0], _JOINS[0] = held
    gone, runs = [], []
    for part in parts:
        words = _start(_redirects(part)[0])
        while words and words[0] in ('sudo', 'doas'):
            words = words[1:]
            while words and words[0].startswith('-'): words = words[2 if words[0] in ('-u', '-g', '-p', '-h', '-C') else 1:]
            words = _start(words)
        if not words: continue
        name, args = os.path.basename(words[0]), words[1:]
        script = next((args[i + 1] for i, a in enumerate(args[:-1]) if re.fullmatch(r'-[a-z]*c[a-z]*', a)), None) if name in SHELLS else None
        lost = _service_loses(name, args)
        if script is not None and depth < 3:
            more = _remote_does(script, depth + 1); gone += more[0]; runs += more[1]; clear = clear and more[2]
        elif name in DELETE_COMMANDS: gone.append('刪除 ' + (_few([mid(a, 60) for a in args if not a.startswith('-')]) or '檔案'))
        elif name == 'find' and ('-delete' in args or any(os.path.basename(a) in DELETE_COMMANDS for a in args)): gone.append('刪除 find 找到的檔案')
        elif lost: gone.append(lost)
        else: runs.append(_word(name) or '看不出名稱的程式')
    return gone, runs, clear and not _varied(' '.join(w for p in parts for w in p[:1]))


def _this_mac(where):
    """The address is this Mac's own (localhost, its own name), though what answers there may still lead elsewhere (ssh -p 2222 localhost)."""
    low, own = where.strip('[]').lower().rstrip('.'), os.uname().nodename.lower()
    return low in LOOPBACK or low.endswith('.localhost') or bool(re.fullmatch(r'127(?:\.\d+){1,3}', low)) or low in (own, own.split('.')[0], own.split('.')[0] + '.local')


def _on_it(text, where):
    """，在那台電腦… for the card: what a command line given to ssh does there."""
    gone, runs, clear = _remote_does(text)
    said = _few(gone, 2) + ('，' if gone and runs else '') + ('執行 ' + _few(runs) if runs else '')
    return '，在%s%s%s' % ('那裡' if _this_mac(where) else '那台電腦', said or '執行指令', '' if clear else '（有些內容看不出來）')


def _fed():
    """What the command being read is given on its input, in words; '' when nothing on the line gives it any."""
    f, n = _at()
    if f is None: return ''
    _, read, _ = _redirects(f['parts'][n])
    files = [r for r in read if not re.fullmatch(r'/dev/(?:null|stdin|fd/\d+)|-', r)]
    if files: return '檔案 %s' % _names(_placed(files))
    if any(w.startswith('<<') for w in f['parts'][n]): return '指令裡寫的文字'
    if not (n and _piped_on(f, n - 1)): return ''
    return _printed(f['parts'], n - 1, lambda k: k > 0 and _piped_on(f, k - 1))


def _printed(parts, k, joined):
    """What the pipe that ends at parts[k] puts out, in words: the files it reads or packs."""
    while k >= 0:
        raw, read, _ = _redirects(parts[k]); words = _start(raw); name = os.path.basename(words[0]) if words else ''
        if name in TARS: return '%s 打包的內容' % (_names(_placed([x for x in _search_roots(name, _packed(words[1:]))[0]])) or '檔案')
        if name in ('echo', 'printf') and not any(map(_varied, words[1:])): return '指令裡寫的文字'
        files = read or ([w for w in words[1:] if not w.startswith('-')] if name in ('cat', 'base64', 'gzip', 'zstd', 'xxd') else _file_words(words))
        if files: return '檔案 %s 的內容' % _names(_placed(files))
        if name not in PASSED_ON | {'base64', 'gzip', 'zstd', 'xz', 'bzip2', 'openssl', 'gpg', 'xxd'} or not joined(k): break
        k -= 1
    return OUTPUT


def _packed(args):
    """tar's words without its bundled first word (czf -): what is left are options and the names packed."""
    out, i = [], 0
    if args and not args[0].startswith('-'): args = ['-' + args[0]] + list(args[1:])
    while i < len(args):
        a = args[i]; i += 1
        if re.fullmatch(r'-[a-zA-Z]*f', a) or a == '--file': i += 1; continue
        if not re.fullmatch(r'-[a-zA-Z]+', a) or a[-1:] == 'C': out.append(a)
    return out


def _carried(values, whole):
    """What $( … ) puts into what is sent, in words: the file the one command inside reads, or that it is not known here."""
    if not any('$' in v or '`' in v or GLUED in v for v in values) or not any(_carries(v, whole) for v in values): return ''
    inner = [x for x in _inner(whole) if x]
    if len(inner) != 1: return '另一個指令的輸出（內容不明）'
    held = _PIPED[0], _JOINS[0]
    try: parts = _split(_without_inner(inner[0]))[0]; piped = _PIPED[0]
    finally: _PIPED[0], _JOINS[0] = held
    only = parts and _redirects(parts[0])
    if len(parts) == 1 and not only[0] and only[1]: return '檔案 %s 的內容' % _names(_placed(only[1]))  # $(< FILE)
    said = _printed(parts, len(parts) - 1, lambda k: k in piped) if parts and len(piped) == len(parts) - 1 else OUTPUT
    return '另一個指令的輸出（內容不明）' if said == OUTPUT else said


def _connected(name, args, plain):
    """ssh, nc and the like: the computer, what it goes through, what is run there and what is sent along."""
    before = '連到 %s' % (VARIED if '$' in (_filled(plain[:1]) or plain)[0] else _host((_filled(plain[:1]) or plain)[0]) or '其他電腦')
    if _TEXT[0]: return _hit('send', before)
    where, rest = _computer(name, args); fed = _fed(); there = ''
    if name == 'ssh' and rest: there = _on_it(' '.join(rest), where)
    f, n = _at()
    text = f is not None and any(w.startswith('<<') for w in f['parts'][n]) and not fed.startswith('檔案')  # a file given with < is what is sent
    given = _given_text(f, n) if name == 'ssh' and _runs_input(rest) else ''
    if given: there, fed = _on_it(given, where), ''
    elif name == 'ssh' and text and _runs_input(rest): there, fed = '，在%s執行指令裡寫的內容' % ('那裡' if _this_mac(where) else '那台電腦'), ''
    own = args[:len(args) - len(rest)] if rest else args
    return _fit('send', '連到 %s%s%s%s' % (where, _through(name, own), there, '，送出' + (' ' if fed[:1] in '~/「' else '') + fed if fed else ''), before if where == '其他電腦' else '連到 ' + where)


def _given_text(f, n):
    """The text written on the line that this command reads: after its <<<, or what echo or printf hands it; '' when it is not all there."""
    if f is None or _redirects(f['parts'][n])[1]: return ''  # < FILE: that is what it reads, not what is written on the line
    argv, words = f['parts'][n], []
    if '<<<' in argv: words = argv[argv.index('<<<') + 1:][:1]
    elif n and _piped_on(f, n - 1) and not any(w.startswith('<<') for w in argv):
        before = _start(_redirects(f['parts'][n - 1])[0])
        if before[:1] in (['echo'], ['printf']): words = [w for w in before[1:] if not re.fullmatch(r'-[neE]+', w)]
    return '' if any(map(_varied, words)) or any('%' in w for w in words) else ' '.join(words).replace('\\n', '\n').strip()


VARIED_NAME = '（帳號由變數決定）'


def _system_words(name, args, plain):
    """What a program that changes the Mac's settings is told to do: which disk, and what becomes of the schedules."""
    if name == 'crontab':
        whose, given = _letter_values(args, 'u', ''), []
        for i, a in enumerate(args):  # -u NAME, -uNAME and -lu NAME: the name is no option and no file
            if not (i and re.fullmatch(r'-[a-tv-z]*u', args[i - 1])): given.append(re.sub(r'^(-[a-tv-z]*)u.*', r'\1', a))
        flags = {c for a in given if re.fullmatch(r'-[a-z]+', a) for c in a[1:]}; files = [a for a in given if a and a[0] != '-']
        of = (' %s 的' % (VARIED_NAME if _varied(whose[-1]) else _short(whose[-1], 40) or '（看不出帳號）')) if whose else ''
        option = 'crontab ' + ('-u %s ' % (_word(whose[-1]) or '…') if whose else '')
        if 'r' in flags: return '刪除%s全部排程（%s-r）' % (of, option)
        if 'l' in flags: return '查看%s排程（%s-l）' % (of, option)
        if 'e' in flags: return '編輯%s排程（%s-e）' % (of, option) if whose else 'crontab'
        if args: return '換掉%s全部排程（%s%s）' % (of, option, _word(files[-1]) if files else '-')
    said = [_word(plain[0]) if plain else '']
    if name == 'diskutil':
        said += [w for w in map(_word, plain[1:2]) if plain[0].lower() in ('apfs', 'cs', 'corestorage', 'appleraid')]
        said += [w for w in plain[1:] if _word(w) and w not in said and re.match(r'(?:/dev/)?r?disk\d|/Volumes/', w)]
    return ' '.join([name] + said)


def _runs_input(rest):
    """What ssh runs there takes its input as commands: nothing named, or a shell (ssh host bash -s)."""
    words = _start(' '.join(rest).split())
    return not words or os.path.basename(words[0]) in SHELLS and all(re.fullmatch(r'-[a-z]*s[a-z]*|-l|-e|-x', w) for w in words[1:])


def _said_there(name, args, found):
    """A key named in a command ssh runs is the other computer's, not one on this Mac: the card says which computer."""
    if name != 'ssh' or _TEXT[0] or any(map(_varied, args)) or not any(k == 'secret' for k, _ in found): return found
    where, rest = _computer(name, args)
    if not rest: return found
    own = range(len(args) - len(rest))  # ssh's own options: read or run on this Mac (-i KEY, -o ProxyCommand='…')
    named = [v for i in own for v in [_short_value(args, i, {'-o'}, ''.join(c[1] for c in SSH_LETTERS - {'-o'}))] if v]
    named += [w for i in own for v in [_short_value(args, i, SSH_LETTERS - {'-o'}, 'o')] if v for w in re.split(r'[\s;&|()<>\'"=]+', v) if w]
    here = [x for v in named for x in [_secret_any(v, False)] if x]
    there = [w for w in re.split(r'[\s;&|()<>\'"]+', ' '.join(rest)) if w and ('/' in w or w.startswith('.')) and not _varied(w) and _secret_path(w)]
    said = '、'.join(filter(None, (_names(here), '%s 上的 %s' % (where, _few([mid(w, 60) for w in there])) if there else '')))
    return [_fit('secret', said, t[len(LABELS[k]) + 1:]) if k == 'secret' and said else (k, t) for k, t in found]


# ---- ssh host <<EOF: the lines of the text run on the other computer
def _far_name(path):
    """A path on the other computer, as it is written."""
    text = str(path or '').strip('"\'')
    if '$' in text.replace('$HOME/', '') or '`' in text or GLUED in text: return '指令裡變數指到的位置'
    here = _CWD[0].rstrip('/') + '/'
    return '「%s」' % mid(text[len(here):] if text.startswith(here) else text, 90)


def _far_host(command):
    """(the computer, the commands of the text, those beside the marker on its line, the word ending it) when the line's one
    here-document is given to ssh, which runs it there; None when that is not sure: a second here-document, no end found, or a text
    whose quotes are not closed inside it."""
    if '<<' not in command or 'ssh' not in command: return None
    marks = list(re.finditer(HEREDOC, command))
    if len(marks) != 1 or command.count('<<') != 1: return None
    end, start = next(g for g in marks[0].groups() if g), command.find('\n', marks[0].end()) + 1
    if not start: return None
    lines = command[start:].split('\n')
    last = next((k for k, x in enumerate(lines) if x == end or marks[0].group().startswith('<<-') and x.lstrip('\t') == end), None)
    if last is None: return None
    held = _PIPED[0], _JOINS[0]
    try:
        before = _split(_without_inner(command[:marks[0].start()]))[0]
        beside, whole = _split('ssh ' + _without_inner(command[marks[0].end():start - 1]))  # ssh host <<EOF && ls: run here
        inside, clear = _split(_without_inner('\n'.join(lines[:last])))
    finally: _PIPED[0], _JOINS[0] = held
    words = _start(_redirects(before[-1])[0]) if before else []
    if not clear or not whole or not inside or not words or os.path.basename(words[0]) != 'ssh': return None
    where, rest = _computer('ssh', words[1:])
    return (where, inside, beside[1:], end) if _runs_input(rest) else None


def _far_text(command, parts):
    """(the computer, which of the parts are the lines of the text ssh runs there); ('', none of them) when that is not sure."""
    found = _far_host(command)
    if not found: return '', range(0)
    where, inside, beside, end = found
    first = next((k + 1 for k, p in enumerate(parts) if any(w.startswith('<<') for w in p)), 0)
    if parts[first:first + len(beside)] != beside: return '', range(0)
    first += len(beside); last = first + len(inside)
    return (where, range(first, last)) if parts[first:last] == inside and parts[last:last + 1] == [[end]] else ('', range(0))


def _far(hits, where):
    """What a command read there does, with the computer it is done on."""
    there = '（在 %s 上，%s這台 Mac）' % (where, '可能就是' if _this_mac(where) else '不是')
    return [(k, t if k in ('unclear', 'split') or len(t + there) + 8 > MAX_TITLE else t + there) for k, t in hits]


# ---- which way a copy goes
def _is_away(a):
    return _remote(a) or bool(re.match(r'(?:rsync|scp|sftp)://', a))


def _copied(args, name, unsure):
    """scp, rsync, sftp in words: from where to where."""
    paths = _positional(args, GOES_VALUED.get(name, set())); via = _through(name, args)
    far = [a for a in paths if _is_away(a) or a in unsure]
    host = lambda a: VARIED if a in unsure else _host(a) or '其他電腦'
    if name in ('sftp', 'ftp'): return '到 %s%s' % (host(paths[0]) if paths else '其他電腦', via)
    if not far: return ''
    to, froms = paths[-1], paths[:-1]
    if not froms: return '到 %s%s' % (host(to), via)
    if to not in far: return '從 %s 下載到 %s（同名的檔案會被蓋掉）%s' % ('、'.join(dict.fromkeys(map(host, [a for a in froms if a in far]))), _names(_placed([to])), via)
    local, others = [a for a in froms if a not in far], [a for a in froms if a in far]
    return '%s%s到 %s%s' % ('檔案 %s ' % _names(_placed(local)) if local else '', '%s 上的檔案 ' % '、'.join(dict.fromkeys(map(host, others))) if others else '', host(to), via)


def _rsync_deletes(args, source=False):
    before = '（rsync 傳完後刪除原檔）' if source else '（rsync 刪除目的地多出來的檔案）'
    return _fit('delete', _rsync_gone(args, source) or before, before)


def _rsync_gone(args, source):
    """Whose files rsync --delete (or --remove-source-files) takes away: the folder it writes to (or reads), here or on another computer."""
    paths = [] if _TEXT[0] else _positional(_filled(args), GOES_VALUED['rsync'])
    if len(paths) < 2: return ''
    def said(a):
        if not _is_away(a): return _names(_placed([a]))
        place = _file_url(a) if '://' in a else a.split(':', 1)[1].lstrip(':')
        return '%s 上的 %s' % (_host(a) or '其他電腦', mid(place or '家目錄', 60))
    return '（rsync 傳完後刪除原檔：%s）' % '、'.join(map(said, paths[:-1])) if source else '（rsync 會刪掉 %s 裡、來源沒有的檔案）' % said(paths[-1])


# ---- what stands between, and what is sent
PROXIES = {'http_proxy', 'https_proxy', 'all_proxy'}


PROXY_UNSEEN = '（位置看不出來）'


def _proxy_named(value):
    """The computer a proxy's value names: never its name and password, nor the value itself when no computer can be read from it."""
    if isinstance(value, _Literal): return PROXY_UNSEEN  # '${P}' is not what P holds
    if _varied(value): return VARIED
    rest = re.sub(r'^[A-Za-z][\w+.-]*://', '', value); site = re.split(r'[/?#\\]', rest)[0]
    m = None if '@' in rest[len(site):] else re.fullmatch(r'(?:\[([0-9A-Fa-f:.]+)(?:%\w+)?\]|([\w.-]+))(?::\d*)?', site.rsplit('@', 1)[-1])
    return m and (m.group(1) or m.group(2)) or PROXY_UNSEEN


def _env_proxies():
    """The proxies set on the line being read, up to this command."""
    f, n = _at()
    if f is None or not _LINES or 'proxy' not in _LINES[-1].lower(): return []
    return [_as_written(w, m.group(2)) for p in f['parts'][:n + 1] for w in p for m in [ASSIGN.fullmatch(w)] if m and m.group(1).lower() in PROXIES and m.group(2)]


READS_IN = {'read', 'mapfile', 'readarray', 'printf', 'print', 'for', 'select', 'vared', 'getopts'}  # with a variable's own name after it: what it holds is known only when it runs
GOES_OUT = {'curl', 'wget', 'git', 'gh', 'node', 'nodejs', 'go', 'cargo', 'uv', 'uvx', 'npx', 'bunx', 'aws', 'gcloud', 'gsutil', 'xargs', 'parallel', 'source', '.'} | HTTP_CLIENTS | SHELLS | INTERPRETERS | set(UPLOADERS) | set(INSTALLERS) | set(NODE_INSTALLERS)


def _unseen_proxies(f):
    """The commands of a line being read that set a proxy to what a command prints or a file holds, by place; read once a line."""
    if 'proxies' in f: return f['proxies']
    f['proxies'] = out = {}
    def unseen(name):
        held = _known(name)
        return (held is None or any('$ZOOKSUB' in v or GLUED in v for v in held)) and any(w == name and p[0] in READS_IN or (m := ASSIGN.fullmatch(w)) and m.group(1) == name for x in _AT for p in x['parts'] for w in p)
    for n, p in enumerate(f['parts']) if 'proxy' in ' '.join(_LINES).lower() else ():
        rest = _start(p)
        for w in p if p[0] in READS_IN or rest and rest[0] in ('export', 'declare', 'typeset', 'readonly', 'local') else p[:len(p) - len(rest)]:  # not a word of what the command says
            m = ASSIGN.fullmatch(w)
            if m and m.group(1).lower() in PROXIES and ('$ZOOKSUB' in m.group(2) or GLUED in m.group(2) or '`' in m.group(2) or any(map(unseen, set(re.findall(r'\$\{?([A-Za-z_]\w*)', m.group(2))) - set(TRUSTED_ENV)))) \
                or w.lower() in PROXIES and p[0] in READS_IN: out[n] = True
    return out


WGET_TAKES = re.compile(r'-[a-zA-Z]*[aABDeiIloOPQRtTUwX]')  # the next word is its value, not an address


def _sites_named(name, args):
    """The sites a command goes to, as far as its words tell, for the card; what they do not tell is said."""
    words = _filled(args); site = lambda a: VARIED if set(_host(a)) & set('$`') or GLUED in a or not _host(a) and set(a) & set('$`') else _host(a) or NO_SITE
    if name == 'curl': return [site(v or '') for k, v in _curl_words(words) if k in ('', '--url')]
    if name == 'wget': words = [w for i, w in enumerate(words) if not (i and WGET_TAKES.fullmatch(words[i - 1]))]
    if name == 'wget' or name in HTTP_CLIENTS: return [site(w) for w in words if '://' in w or w[:1] != '-' and (set(w) & set('$`') or re.fullmatch(r'[\w-]+(\.[\w-]+)+(:\d+)?(/\S*)?', w))]
    return [site(u) for w in words for u in re.findall(r'[a-z][a-z+.-]*://[^\s\'"<>|;&()]+', w)]


CURL_PLAIN = CURL_PROXIES | {'', '--url', '--resolve', '--connect-to', '-s', '--silent', '-S', '--show-error', '-f', '--fail', '-o', '--output', '-O', '--remote-name', '-I', '--head', '-i', '--include', '-v', '--verbose', '-k', '--insecure', '-m', '--max-time',
                             '--connect-timeout', '-H', '--header', '-A', '--user-agent', '-G', '--get', '-X', '--request', '-u', '--user', '--retry', '-w', '--write-out', '-C', '--continue-at', '-r', '--range', '-4', '-6', '-J', '--remote-header-name', '--compressed', '--create-dirs'}
WGET_PLAIN, WGET_PLAIN_TAKES = {'-q', '--quiet', '-c', '--continue', '-nv', '--no-verbose', '-N', '-nc', '--no-check-certificate', '-S'}, {'-O', '-qO', '-P', '-T', '-t', '-U'}


def _only_there(name, args):
    """The addresses named are everywhere the command goes for sure: curl or wget typed itself, on its own, each option known to bring no
    other (-L, -K, --next, -i may), nothing filled in when it runs."""
    f, n = _at()
    if f is None or len(_AT) != 1 or re.search(r'\(\s*\)|\b(?:alias|function)\b', _LINES[0]) or _PIPE.search(f['joins'][n]) or _piped_on(f, n): return False
    words, read, _ = _redirects(f['parts'][n])
    while words and ASSIGN.fullmatch(words[0]): words = words[1:]
    if read or words[:1] not in ([name], ['/usr/bin/' + name]) or words[1:] != args or any(map(_varied, args)): return False
    if name == 'curl': return all(k in CURL_PLAIN and (k not in ('', '--url') or _host(v or '') and not set(v) & set('{}[]')) for k, v in _curl_words(args))
    if name != 'wget': return False
    skip = False
    for w in args:
        if skip: skip = False
        elif w in WGET_PLAIN_TAKES: skip = True
        elif w not in WGET_PLAIN and not ('://' in w and _host(w)): return False
    return True


def _through_unseen(name, args, found):
    """Asked: what is sent or fetched goes through a computer known only when the line runs (all_proxy="$(pbpaste)" curl …): set right before
    this command, whatever it is, or earlier on the line for one that goes out."""
    if not _AT or name in READS_IN | {'export', 'declare', 'typeset', 'readonly', 'local'} or any(k in ('send', 'split') for k, _ in found): return []  # setting it sends nothing yet
    own = [_unseen_proxies(f) for f in _AT]; out = name in GOES_OUT or name.startswith('python')
    if not any(f['at'] in x and (out or f is _AT[-1]) or out and x and min(x) < f['at'] for f, x in zip(_AT, own)): return []
    read = _curl_words(args) if name == 'curl' else []; turned = _proxied([w for w in read if w[0] in ('--resolve', '--connect-to')]).partition('（實際連到')
    given = [' %s、' % _proxy_named(x) for k, v in read if k in CURL_PROXIES for x in _filled([v or ''])[:1]]
    sites = _sites_named(name, args); more = '，可能還有看不出來的目的地' if set(sites) - {VARIED, NO_SITE} and not _only_there(name, args) else ''
    return [_hit('send', '到 %s（會經過%s要執行時才知道的代理主機）%s' % (_few(sorted(sites or [NO_SITE], key=lambda s: s not in (VARIED, NO_SITE))) + more, ''.join(given), ''.join(turned[1:])))]


def _proxied(words=()):
    """（經過 …） for curl and wget: a proxy given as an option or set on the line, and the computer --resolve or --connect-to turns to."""
    said, turned = [], []
    for key, value in words:
        if key in CURL_PROXIES: said.append(value or '')
        elif key == '--resolve': turned.append((value or '').split(':', 2)[-1])
        elif key == '--connect-to': turned.append(((value or '').split(':') + [''] * 4)[2])
    said += _env_proxies()
    if not said and not turned: return ''
    named = lambda v: next((VARIED if _varied(x) else _host(x) or x for x in _filled([v])), '')
    return ('（經過 %s）' % '、'.join(dict.fromkeys(_proxy_named(x) for v in said for x in _filled([v])[:1] or [''])) if said else '') + ('（實際連到 %s）' % _few(map(named, turned)) if any(turned) else '')


SENDER = {'-r', '-f', '-u', '--from', '-s', '--subject', '--header', '-S', '--h-Subject', '-au', '-ap', '--auth-user', '--server'}


def _mailed(name, args, plain):
    """mail and the like: to whom, the files attached, and where the text comes from."""
    if _TEXT[0]: return _hit('send', '寄信給 %s' % ('、'.join(a for a in plain if re.fullmatch(r'[^@\s]+@[\w.-]+', a)) or '收件人'))
    args = _filled(args); to, files = [], []
    for i, a in enumerate(args):
        before = args[i - 1] if i else ''
        value = a.split('=', 1)[1] if a.startswith(('--to=', '--attach=')) else a
        if before in ('-A', '--attach', '--attachment') or a.startswith('--attach=') or before == '-a' and (name in ('mutt', 'neomutt') or ':' not in a or os.path.isfile(_abs(a))): files.append(value.lstrip('@')); continue
        if before not in SENDER: to += [x for x in value.split(',') if re.fullmatch(r'[^@\s]+@[\w.-]+', x)]
    if name in ('mutt', 'neomutt') and '-a' in args: files += [a for a in args[args.index('-a') + 2:args.index('--') if '--' in args else args.index('-a') + 2] if not a.startswith('-')]
    who = '、'.join(dict.fromkeys(to)) or ('收件人' if not any(map(_varied, args)) else '（收件人要執行時才知道）'); fed = _fed()
    return _fit('send', '寄信給 %s%s%s' % (who, '，附上 ' + _names(_placed(files)) if files else '', '，內容是' + fed if fed and fed != '指令裡寫的文字' else ''), '寄信給 ' + who)


SENT = CURL_SEND | {'-H', '--header', '--url-query', '-b', '--cookie'}


def _posted(words, files, where, whole):
    """What curl sends: files named, what comes in on its input (-d @-, -T -), what $( … ) reads; and what it goes through."""
    before = '%s到 %s' % ('檔案 %s ' % _names(_placed(files)) if files else '', where)
    if _TEXT[0]: return _hit('send', before)
    given = [v or '' for k, v in words if k in SENT]
    fed = _fed() if any(v in ('-', '.') for k, v in words if k in ('-T', '--upload-file')) or any(re.search(r'(?:^|=|^[^=@]*)[@<]-(?:;|$)', v) for v in given) else ''
    also = '、'.join(dict.fromkeys(x for x in (fed, _carried(given, whole)) if x))
    return _fit('send', '%s%s到 %s%s' % ('檔案 %s ' % _names(_placed(files)) if files else '', ('和' if files else '') + also + ' ' if also else '', where, _proxied(words)), before)


# ---- git push, gh
PUSH_VALUED = {'-o', '--push-option', '--repo', '--receive-pack', '--exec'}


def _pushed(rest):
    """git push: which remote, which branches, and what is overwritten or deleted there."""
    rest = _filled(rest); plain = _positional(rest, PUSH_VALUED)
    given = next((v for i, a in enumerate(rest) for v in [a.split('=', 1)[1] if a.startswith('--repo=') else ''.join(rest[i + 1:i + 2]) if a == '--repo' else ''] if v), '')
    called = lambda to: VARIED if _varied(to) else (_host(to) if '://' in to or '@' in to else _word(to) or _host(to)) or '（目的地看不出來）'
    where = called(plain[0] if plain else given) if plain or given else '預設的遠端'
    if plain and given and plain[0] != given: where += '（另外指定的 %s 不會用到）' % called(given)  # git push --repo origin main: main is where it goes
    raw = [r for i, r in enumerate(plain[1:]) if r != 'tag' or i + 2 == len(plain)]  # git push origin tag v1
    said = lambda r: '要執行時才知道的分支' if _varied(r) else '所有同名的分支' if r.lstrip('+') == ':' else '目前的分支' if r.lstrip('+') in ('HEAD', '@') else re.sub('^refs/heads/', '', _word(r.lstrip('+').split(':')[-1])) or '看不出名稱的分支'
    named = lambda some: ('' if some[0][:1] in '要所目看' else ' ') + _few(some) if some else '的分支'
    short = {c for a in rest if re.fullmatch(r'-[a-zA-Z]+', a) for c in a[1:]}
    dropping, forced = 'd' in short or '--delete' in rest, 'f' in short or any(a.split('=', 1)[0] in ('--force', '--force-with-lease') for a in rest)
    gone = [r for r in raw if dropping or r[:1] == ':' and r != ':']
    over = [r for r in raw if r not in gone and (forced or r[:1] == '+')]
    sent = [r for r in raw if r not in gone + over]
    acts = [('推送', sent)] * bool(sent) + [('推送全部分支', None)] * ('--all' in rest or '--branches' in rest) + [('推送全部標籤', None)] * ('--tags' in rest)
    if '--mirror' in rest: acts.append(('整份覆蓋遠端（多出來的分支會被刪除）', None))
    if gone or dropping: acts.append(('刪除遠端', gone))
    if over or forced and not gone: acts.append(('強制覆蓋遠端', over))
    if '--prune' in rest: acts.append(('刪除遠端多出來的分支', None))
    line = lambda name: 'git push 到 %s，%s' % (where, '，'.join(verb if some is None else verb + name(list(map(said, some))) for verb, some in acts) or '沒有寫明分支')
    return _fit('send', line(named), line(lambda some: '的分支' if len(some) < 2 else ' %d 個分支' % len(some)))


def _gh_deletes(args):
    """（刪除） for gh api -X DELETE."""
    method = next((v for i in range(len(args)) for v in [args[i][9:] if args[i].startswith('--method=') else ''.join(args[i + 1:i + 2]) if args[i] == '--method' else _short_value(args, i, GH_VALUED - {'-X'}, 'X')] if v), '')
    return '（刪除）' if method.lstrip('=').upper() == 'DELETE' and not _TEXT[0] else ''


GH_EDIT_VALUED = {'--visibility', '--description', '-d', '--homepage', '-h', '--default-branch', '--add-topic', '--remove-topic', '--squash-merge-commit-message'}


def _gh_target(subs, args):
    """Which repository, release or the like gh deletes or changes for everyone."""
    if _TEXT[0] or subs[1:2] and subs[1] not in ('delete', 'archive', 'unarchive', 'rename', 'transfer') and subs[:2] != ['repo', 'edit']: return ''
    shown = next((v for i, a in enumerate(args) for v in [a.split('=', 1)[1] if a.startswith('--visibility=') else ''.join(args[i + 1:i + 2]) if a == '--visibility' else ''] if v), '')
    if subs[:2] == ['repo', 'edit']: subs = _positional(args, GH_VALUED | GH_EDIT_VALUED)  # --visibility private names no project
    named = next(filter(None, (VARIED if _varied(x) else _word(x) or _host(x) for x in _filled(subs[2:3]))), '')
    return (' ' + named if named else '（目前資料夾的專案）' if subs[0] == 'repo' else '') + ('，改成 %s' % _word(shown) if shown else '')
