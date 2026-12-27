# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (it uses _split, _strip, _secret_path … from there): where a command of a line runs
after its cd, pushd and chdir, what its variables hold, and the files xargs and parallel read their arguments from (queue #293)."""


_AS_BEFORE = [False]  # read as before #344: eval and source taken as setting nothing (what was found then is still checked)


def _as_before(path):
    """Where the path leads as read before #344, for the checks that look at every place a path may be: a place found then is
    never lost because eval or source now make the rest unknown."""
    was, _AS_BEFORE[0] = _AS_BEFORE[0], True
    try: return _resolved(path)
    finally: _AS_BEFORE[0] = was


def _sources():
    """A command of the line being read runs eval, source or . : it may set any variable (queue #344). Once a reading (#490)."""
    if _AS_BEFORE[0]: return False
    key = ('sources', tuple(_LINES))
    if key not in _FOLDERS[0]: _FOLDERS[0][key] = _read_sources()
    return _FOLDERS[0][key]


def _read_sources():
    return any(_strip(_redirects(part)[0])[:1] in (['eval'], ['source'], ['.']) for line in _LINES for part in _split(_without_inner(line))[0])


# ---- queue #416: a folder the line itself keeps in a variable (D="/work"; cd "$D"): followed as if it were written in the cd, only when sure
MAY_SET = {'eval', 'source', 'unset', 'read', 'mapfile', 'readarray', 'getopts', 'select', 'let', 'vared', 'trap', 'alias', 'emulate', 'autoload', 'zmodload', 'setopt', 'unsetopt',
           'shopt', 'local', 'nameref', 'sysread', 'zparseopts', 'zformat', 'zstyle', 'fc', 'history', 'bind', 'enable', 'disable', 'hash', 'sched',
           'export', 'readonly', 'declare', 'typeset', 'integer', 'float'}  # may set a variable, or run text, without naming it plainly
GROUPED = {'if', 'then', 'else', 'elif', 'while', 'until', 'do', 'for', 'foreach', 'case', 'function', 'repeat', 'coproc', '{'}  # what follows may not run, or runs elsewhere
SHELL_OWN = {'_', 'PWD', 'OLDPWD', 'HOME', 'TMPDIR', 'PATH', 'path', 'CDPATH', 'cdpath', 'IFS', 'REPLY', 'reply', 'RANDOM', 'SRANDOM', 'SECONDS', 'LINENO', 'UID', 'EUID', 'GID', 'EGID', 'PPID', 'SHLVL',
             'BASHPID', 'BASH_ARGV0', 'EPOCHSECONDS', 'EPOCHREALTIME', 'DIRSTACK', 'dirstack', 'FUNCNAME', 'GROUPS', 'OPTARG', 'OPTIND', 'MATCH', 'match', 'MBEGIN', 'MEND', 'BASH_REMATCH', 'MAPFILE',
             'COPROC', 'status', 'pipestatus', 'PIPESTATUS', 'argv', 'ARGC', 'HISTCMD', 'COLUMNS', 'LINES', 'USERNAME', 'ZOOKSUB'}  # the shell gives these a value of its own
# The two forms followed, read on the line as it is written, quotes and all; every other way of writing it is asked as before.
SET_ALONE = re.compile(r"""(?<![^\s;])([A-Za-z_]\w*)=(?:((?:~|\$HOME|\$\{HOME\})(?![^/\s;]))?([\w./+%@,-]*)|"(\$HOME(?=[/"])|\$\{HOME\}(?=[/"]))?([\w./+%@, -]*)"|'([\w./+%@, -]*)')(?=[ \t]*(?:;|\n|$))""")  # one plain path, or all of it in one pair of quotes
CD_ALONE = re.compile(r'\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})((?:/[\w./+%@, -]*)?)')  # cd $D, ${D}, $D/sub
PIECE = re.compile(r"""[^$'"]+|'(?:[^'$]|\$(?![A-Za-z_{']))*'|"(?:[^"$]|\$(?![A-Za-z_{"]))*"|(?<![^\s=;&|(<>])"(?:[^"$]|\$(?!"))*"(?![^\s;&|)<>])|\$(?:[A-Za-z_]\w*|\{[A-Za-z_]\w*\})(?:/[\w./+%@,-]*)?(?![^\s;&|)<>])|\$(?![A-Za-z_{'"])""")
# a $D is a word of its own or in one pair of quotes that is: "$D"h, $D'h' and "$"D are read as $Dh and $D once their quotes are gone; $D(:h) is another folder
MAX_FOLDER = 4096  # letters
NAMED = re.compile(r'(\$\{|\$)?(?<![\w])([A-Za-z_]\w*)(\})?')


def _named(text):
    """{name: [how often it is only read ($D, ${D}), how often named otherwise, where it is first read, where it is first named otherwise]}, in one pass."""
    out = {}
    for m in NAMED.finditer(text):
        read = m.group(1) == '$' or m.group(1) == '${' and bool(m.group(3))
        n = out.setdefault(m.group(2), [0, 0, len(text), len(text)]); n[not read] += 1; n[3 - read] = min(n[3 - read], m.start())
    return out


def _cdpath(line):
    """CDPATH, set here or named on the line, may lead a cd elsewhere: nothing on it is followed (#416, #461)."""
    return 'CDPATH' in os.environ or 'cdpath' in line.lower()


def _set_once(line):
    """{name: (its value, whether every use of it is in quotes)} of each variable the line plainly sets once to one path, before any use, in a
    command that is sure to run. {} for a line around or inside it, after eval or source, and when anything on it may set a variable unseen."""
    if _AS_BEFORE[0] or not _LINES or line != _LINES[0] or '=' not in line or "$'" in line or _sources() or _cdpath(line): return {}
    key = ('set once', line)
    if key not in _FOLDERS[0]:
        held = _PIPED[0], _JOINS[0]
        try: _FOLDERS[0][key] = _read_set_once(line)
        finally: _PIPED[0], _JOINS[0] = held
    return _FOLDERS[0][key]


def _read_set_once(line):
    fed = []; own, _, unsure = shell_lines(line, fed=fed)
    text = _without_inner(own)  # what runs inside $( … ) sets nothing out here
    if fed or unsure or GLUED in text or set(text) & set('\\`') or '((' in text or re.search(r'\$\{(?!\w+\})', own): return {}
    at = 0
    while at < len(text):
        piece = PIECE.match(text, at)
        if not piece: return {}
        at = piece.end()
    parts, clear = _split(text); joins = _JOINS[0]
    words = [w for p in parts for w in p]
    if not clear or MAY_SET.intersection(words): return {}
    for p in parts:
        raw = _redirects(p)[0]
        for head in (_strip(raw), _start(raw)):
            name, args = (head or [''])[0], head[1:]
            if name == '.' or '$' in name or GLUED in name: return {}
            if name == 'set' and not all(re.fullmatch(r'[-+][euxo]+|pipefail|errexit|nounset', a) for a in args) or name in ('printf', 'print') and any(a.startswith('-') and 'v' in a for a in args): return {}
    every, here, joined = _named(line), _named(text), _named(' '.join(words))  # joined: A"B"= is AB=
    if any(every.get(n, (0, 0))[1] for n in ('HOME', 'TMPDIR', 'IFS', 'CDPATH', 'cdpath')): return {}
    if own != line:  # named in a here-document's text or a comment, which other readings take as commands too: not followed
        shell = _named(own); every = {n: c for n, c in every.items() if n in shell and c[:2] == shell[n][:2]}
    quoted = _quote_map(text); written, bare, sure = {}, set(), {}
    for m in SET_ALONE.finditer(text):
        if not quoted[m.start()]: written[m.group(1)] = (HOME if m.group(2) or m.group(4) else '') + (m.group(3) or m.group(5) or m.group(6) or '')
    for m in NAMED.finditer(text):
        if m.group(1) and not quoted[m.start()]: bare.add(m.group(2))
    for n, p in enumerate(parts):
        if set(joins[n]) & set('()') or GROUPED.intersection(p): break  # from here on, not sure to run in this very shell
        name, has, _ = p[-1].partition('=')
        if not has or len(p) != 1 or name not in written or name in SHELL_OWN: continue
        if set(joins[n] + joins[n + 1]) - {';'}: continue  # a statement of its own: no x && D=…, D=… &, D=… | …
        if every.get(name, (0, 0))[1] != 1 or joined[name][1] != 1 or here[name][2] < here[name][3]: continue  # set or named again, or used before
        value = written[name]
        if value and value == value.strip() and value[0] != '@' and len(value) <= MAX_FOLDER: sure[name] = (value, name not in bare)  # _expand takes an @ (curl's) and spaces off
    return sure


def _cd_word(line, word):
    """A cd's folder with the variables this line sets for sure put in (#416); the word as it is written when one is not sure."""
    m = None if isinstance(word, _Literal) else CD_ALONE.fullmatch(word)
    value, quoted = m and _set_once(line).get(m.group(1) or m.group(2)) or ('', False)
    if not value or not quoted and re.search(r'\s', value) or word != word.strip(): return word  # split into words when not in quotes
    return value + m.group(3)


_FOLDERS = [{}]  # #490: _folders of the lines being read, once a reading (a line read at depth 0 empties it: each reading looks again)


def _real(folder):  # also each path read (#239 read a long one several times: realpath only once a reading)
    """os.path.realpath of a folder checked against (a folder of keys …): once a reading while a line is read (#490: asked for each of
    its commands), looked up again for each new reading and outside one."""
    if not _LINES: return os.path.realpath(folder)
    key = ('real', folder)
    if key not in _FOLDERS[0]: _FOLDERS[0][key] = os.path.realpath(folder)
    return _FOLDERS[0][key]


_GUESS = [False]
FILES_NAMED = PRINTERS | DELETE_COMMANDS | set(TARS) | {'cp', 'ditto', 'rsync', 'mv', 'ln', 'install', 'tee', 'touch', 'mkdir', 'truncate', 'chmod', 'chown', 'chgrp', 'chflags', 'xattr', 'patch', 'dd', 'unzip', 'zip', 'gzip', 'gunzip', 'bzip2', 'xz', 'sort', 'split', 'sponge', 'perl', 'sqlite3'}  # their words are files read or written


def _guesses(argv):
    """After a cd that is not known for the quotes in it, a command that is given no file to read or write (git status, npm test) is asked
    only when a folder it may have led to holds a key: its words are no file names."""
    words, read, written = _redirects(argv); words = _start(words); name = os.path.basename(words[0]) if words else ''
    return not (read or written or name in FILES_NAMED or name in ('curl', 'wget') and any(re.match(r'-[a-zA-Z]*[oO]|--output', w) for w in words[1:]))


def _only_quotes():
    """The line's folders are not known only for the quotes in a cd."""
    if _folders() is not None: return False
    was, _GUESS[0] = _GUESS[0], True
    try: return _folders() is not None
    finally: _GUESS[0] = was


def _folders():
    """Every folder a command of the line being read may run in, after each cd, pushd or chdir of it (in any order: one may fail);
    None when one cannot be known (a variable, cd -, popd, env -C, a name CDPATH may lead to keys, eval of what is not plain text).
    Read once for each line within one reading: asked for each command, it read the whole line each time (#490, quadratic)."""
    key = (tuple(_LINES), _GUESS[0], _CWD[0], _AS_BEFORE[0], os.environ.get('CDPATH'), HOME)
    if key not in _FOLDERS[0]: _FOLDERS[0][key] = _read_folders()
    found = _FOLDERS[0][key]
    return None if found is None else list(found)


def _read_folders():
    odd, found, stack, lines = False, [_CWD[0]], 0, list(_LINES)  # stack: pushd's of this line not yet undone; a popd goes back to a folder of this line only then
    for line in lines:
        for part in _split(_without_inner(line))[0]:
            raw = _redirects(part)[0]
            if re.search(r'(?:^|\s)(?:\S*/)?env(?:\s+(?:-\S*|\S*=\S*))*?\s+(?:-[^-\s]*C|--chdir)', ' '.join(raw)): return None  # env -C: elsewhere
            words = _strip(list(raw))
            if words[:1] == ['eval'] and _AS_BEFORE[0]: continue  # as before #344: eval's text not followed
            if words[:1] == ['eval']:  # eval 'cd ~': its text is a line of its own; what a variable or $( … ) gives it is not known
                text = ' '.join(words[1:])
                if set(text) & set('$`\\') or GLUED in text or len(lines) > 20: return None
                lines.append(text); continue
            if words[:1] == ['popd'] and (words[1:] not in ([], ['-q']) or not stack) or words[:1] == ['pushd'] and len(words) == 1: return None
            stack += {'pushd': 1, 'popd': -1}.get(words[0] if words else '', 0)
            if words[:1] in (['cd'], ['pushd'], ['chdir']):
                rest = [w for w in words[1:] if not re.fullmatch(r'-[LPeq@]+|--', w)]
                odd = odd or any(map(_not_filled, rest))
                if odd and not _GUESS[0]: return None
                where = _expand(_cd_word(line, rest[0])) if rest else HOME
                if len(rest) > 1 or where[:1] in ('-', '+', '', '~') or set(where) & set('$`*?[]{}\\'): return None  # ~-: the folder before
                more = [x for f in found for x in (os.path.normpath(os.path.join(f, where)), _real(os.path.join(f, where)))]  # cd -P: links first
                if not re.match(r'\.\.?(/|$)|/', where):  # a plain name: CDPATH may lead to a folder of that name elsewhere
                    if any(re.search(r'\bCDPATH\s*\+?=', x) for x in _LINES): return None  # set on this very line: where it leads is not known here
                    if any('/%s/' % os.path.normpath(where).strip('/') in s.rstrip('/') + '/' for d in SECRET_DIRS + CREDENTIALS + _accounts_folder() for s in (d, _real(d))): return None
                    more += [os.path.normpath(os.path.join(f, _expand(c) or '.', where)) for c in os.environ.get('CDPATH', '').split(':') for f in found]
                found = list(dict.fromkeys(found + (list(map(_Guessed, more + [os.path.join(f, rest[0]) for f in found if rest])) if odd else more)))
                if len(found) > 40: return None  # too many to follow: not known
            elif len(words) == 1 and not set(words[0]) & set('$`*?[]{}\\') and os.path.isabs(_expand(words[0])) and os.path.isdir(_expand(words[0])):
                found.append(_expand(words[0]))  # zsh's AUTO_CD: a folder alone is a cd
    return list(dict.fromkeys(found))


def _in_quotes(text, at):
    """Whether the place is inside '…' or "…" (no backslash or $'…' in the line: _values asks that first)."""
    quote = ''
    for c in text[:at]: quote = ('' if quote == c else quote) if quote else c if c in '\'"' else ''
    return bool(quote)


def _writes(f):
    """The file may be written by another command of the line (> f, cp … f, sed -i …), or is named inside $( … ): read it now is not enough."""
    for line in _LINES:
        if any(f in x for x in _inner(line) if x): return True
        for part in _split(_without_inner(line))[0]:
            words, _, written = _redirects(part); words = _strip(words)
            if f in written or words and os.path.basename(words[0]) in ('cp', 'mv', 'tee', 'install', 'ln', 'rsync', 'ditto', 'dd', 'sort', 'sed', 'gsed', 'perl', 'truncate', 'curl', 'wget', 'unzip', 'patch') + (TARS if any(re.fullmatch(r'-?[a-zA-Z]*x[a-zA-Z]*|--extract', w) for w in words[1:]) else ()) and any(f in w for w in words[1:]): return True
    return False


def _no_heredocs(text):
    """The line without what its here-documents hold: lines of text for a program, never commands or settings of the line."""
    out, i = '', 0
    for m in re.finditer(HEREDOC, text):  # each here-document: its text runs from the next line to the line holding only its marker
        nl = text.find('\n', m.end())
        if m.start() < i or nl < 0: continue
        end = re.search(r'\n\s*%s(?=\n|$)' % re.escape(next(g for g in m.groups() if g)), text[nl:])
        if not end: return out + text[i:nl]  # never ended: all the rest is its text
        out += text[i:nl] + '\n'; i = nl + end.end()
    return out + text[i:]


def _values(name):
    """_read_values, once for each name and line within one reading (each use of a variable read the whole line again)."""
    key = ('values', name, tuple(_LINES), _AS_BEFORE[0], _AS_ONE[0], _MARKED[0])
    if name == 'PWD' or not _LINES: return _read_values(name)
    if key not in _FOLDERS[0]: _FOLDERS[0][key] = _read_values(name)
    found = _FOLDERS[0][key]
    return None if found is None else list(found)


def _read_values(name):
    """What a variable of the line being read may hold: set on it on its own (NAME=value, export NAME=value) or a for loop's words;
    None when not known (set from outside, by read, by $( … ), or only for one command; any of them after eval or source)."""
    if _sources(): return None  # eval 'F=…', source FILE: may set it again before it is read (queue #344)
    if name == 'PWD': return None if any(re.search(r'\bPWD\+?=', x) for x in _LINES) else _folders()  # set by hand: not where it runs
    found = []
    for raw in _LINES:
        line = _no_heredocs(raw)
        if line != raw and (set(raw) & set('\\`#') or "$'" in raw or any(_in_quotes(raw, m.start()) for m in re.finditer(HEREDOC, raw))): return None  # a <<word in quotes is text
        use = min([m.start() for m in re.finditer(r'\$\{?%s\b' % re.escape(name), line)] or [len(line)])
        for m in re.finditer(r'(?<![\w-])(?:(?:export|local|declare|readonly|typeset)\s+)?%s\+?=|\bfor\s+%s\s+in\b' % (re.escape(name), re.escape(name)), line):
            ahead = re.sub(r'\$\(\s*mktemp[^()]*\)', '', line[:m.start()])  # only set for sure, before it is read: not in if, ||, ( … ), a function
            if m.start() > use or re.search(r'[|&(){}`]|\b(?:if|then|else|elif|while|until|do|case|function)\b', ahead): return None
        temp = re.findall(r'(?:^|[\s;&|(])%s=["\']?\$\(\s*mktemp(?:\s+-[dqu]+|\s+-t\s+[\w.-]+)*\s*\)' % re.escape(name), line)  # a new temporary file
        found += [os.path.join(os.environ.get('TMPDIR') or '/tmp', 'zook-mktemp')] if temp else []
        if sum(w == name + '=$ZOOKSUB' for part in _split(_without_inner(line))[0] for w in part) > len(temp): return None  # set from another $( … ) too
        for part in _split(_without_inner(line))[0]:
            lead = part[1:] if part[0] in ('export', 'local', 'declare', 'readonly', 'typeset') else part
            if all(re.fullmatch(r'\w+\+?=.*', w) for w in lead): found += [w.split('=', 1)[1] for w in lead if w.startswith(name + '=') and not (temp and w == name + '=$ZOOKSUB')]
            if any(w.startswith(name + '+=') for w in part) or part[0] in ('read', 'mapfile', 'readarray', 'getopts', 'select', 'printf') and name in part[1:]: return None
            if part[:3] == ['for', name, 'in']: found += part[3:]
    return found or None


def _resolved(path, depth=0):
    """The path, and where it is from each folder a cd of this line may have led to (a relative path), with what a wildcard matches
    there and what a variable set on the line holds; None when one cannot be known."""
    p = _expand(path)
    brace = re.search(r'\{([^{}]*)\}', p)
    if brace and re.search(r',|\.\.', brace.group(1)):  # {a,b}: each of them; {1..9}: not followed
        if '..' in brace.group(1) or depth > 2: return None
        out = [_resolved(p[:brace.start()] + v + p[brace.end():], depth + 1) for v in brace.group(1).split(',')]
        return None if None in out else [path] + [x for f in out for x in f[1:] or f]
    if GLUED in p or re.search(r'\$\{(?!\w+\})|\$\w+\[', p): return None  # finished by what $( … ) prints; ${F:-…}, ${#F}, $F[1]: not followed
    names = re.findall(r'\$\{?(\w+)', p)
    if names or '`' in p:
        held = [_values(n) for n in names]
        if '`' in p or None in held or depth > 2: return None
        out = []
        for n, values in zip(names, held):
            for v in values:  # unquoted, a value with spaces is several words: each is checked too
                for one in [v] + (v.split() if re.search(r'\s', v) else []): out += _resolved(re.sub(r'\$\{?%s\}?' % n, lambda m: one, p), depth + 1) or [None]
        return None if None in out else [path] + out
    folders = [] if not p or os.path.isabs(p) else None if p.startswith('~') else _folders()  # ~-, ~+: the folder before, or now
    found = None if folders is None else [path] + [_in_folder(f, p) for f in folders]
    return found and found + [m for x in found[1:] or [p] if set(x) & set('*?[') for y in glob.glob(_expand(x)) for m in ([y] if type(_found(y)) is str else [_found(y), y])]


def _secret_any(path, unsure=True):
    """Where a key or sign-in is named, after the cds of this line; '' when none is. unsure: a path in a folder that cannot be known
    (cd "$VAR") counts too, as $PWD/…"""
    found = _resolved(path)
    if found is None:  # a key found as before #344 (eval or source now make it unknown) is still named as then: echo $F, a long path
        before = _as_before(path)
        found = before if not unsure or before and any(map(_secret_path, before)) else None
    if found is None:  # a variable is shown by its name only: never the rest of the word, which may be anything
        named = re.search(r'\$\{?\w+\}?', path); named = '$ZOOKSUB' if GLUED in path or '`' in path else named.group() if named else ''
        if _secret_path(path) or not unsure: return path if _secret_path(path) else ''
        if named and isinstance(path, (_Single, _Tilde)): return path
        if named and (GLUED in path or path.strip('"')[:1] in '$`' or not _only_quotes()): return named
        return (_Unplaced if _only_quotes() else str)('$PWD/' + (path if named else _expand(path)))
    return next((x for x in found if _secret_main(x)), '') or next((x for x in found if _secret_path(x)), '')  # what main named first (#439: never a short ~/.s?h/a* for a long file)


def _read_file(path):
    """A file a command reads (-f FILE, xargs -a FILE): a key or sign-in, or a variable or {a,b} that may be one."""
    return _secret_any(path)


def _listed(files, prog, words=(), bases=None):
    """xargs -a FILE, parallel :::: FILE: the file, and the paths in it handed to the command (read now: a short plain file only, never
    one that is a key, a link or a pipe); the file itself when what is in it cannot be read. echo and printf open nothing."""
    out = [x for x in map(_secret_any, files) if x]
    marks = [v for i, w in enumerate(words) for v in [w.split('=', 1)[1] if w.startswith(('--delimiter=', '--colsep=')) else ''.join(words[i + 1:i + 2]) if w in ('--delimiter', '--colsep') else _short_value(words, i, set(), 'dC')] if v is not None]
    out += ['（%s 列出的檔案）' % f for f in files if _writes(f)]  # written first on the line: what is in it now is not what is read
    for f in [] if any(map(_main_any, files)) or any(map(_writes, files)) or prog in ('echo', 'printf') else files:  # read on as main did (#439)
        where = [x for x in _resolved(f) or [] if os.path.isfile(_abs(x))]
        for one in where or [None]:  # every folder the line may run in: the list there
            try:
                fd = os.open(_abs(one), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK) if one else -1
                with os.fdopen(fd, 'rb') as h: raw = h.read(65537) if stat.S_ISREG(os.fstat(h.fileno()).st_mode) else None
                text = raw.decode('utf-8', 'replace') if raw is not None and len(raw) <= 65536 else None  # longer: not all of it is seen
                if any(w.startswith('--colsep') for w in words): raise ValueError('a pattern')  # parallel --colsep: not followed here
                null = any(w in ('-0', '--null', '--from0') or re.fullmatch(r'-[^-]*0\w*', w) for w in words)
                parts = set(text.split('\0') if null else [p for m in marks for p in text.split(m.encode().decode('unicode_escape') if len(m) <= 2 else m)] if marks else text.splitlines() + text.split() + (shlex.split(text) if set(text) & set('\'"\\') else []))  # as the tool splits it; xargs takes quotes and \\ away
                if prog in TARS and any(x.startswith('-') for x in parts): parts = None  # tar -T: a line may be an option (-C ~): not followed here
                parts = parts if bases is None else parts | {os.path.join(b, x.lstrip('/')) for b in bases for x in parts}  # rsync --files-from: under each source
            except (OSError, ValueError, IndexError, TypeError, AttributeError, re.error): parts = None
            out += ['（%s 列出的檔案）' % f] if parts is None else [x for x in map(_secret_any, parts) if x]
    return out


def _rooted(starts):
    """(the folders a search starts from, after the cds of its line; whether one cannot be known: a variable, or an unknown cd)."""
    found = [_resolved(s) for s in starts]
    return [_abs(x) for f in found for x in f or []], None in found  # not normalized: a/link/.. is where the link leads


def _short_value(args, i, valued, letters):
    """The value of the first of these short options in args[i] (-fFILE, -if FILE), or None: another option's value ends the search."""
    for k, ch in enumerate(args[i][1:] if re.match(r'-[^-]', args[i]) else '', 2):
        if ch in letters: return args[i][k:] or (args[i + 1] if i + 1 < len(args) else '')
        if '-' + ch in valued: return None


def _takes_next(a, valued):
    """The option takes the next word as its value: itself, or the first letter taking a value is its last (-tn 1, not -aFILE)."""
    first = next((k for k, ch in enumerate(a[1:], 2) if '-' + ch in valued), 0) if re.fullmatch(r'-[A-Za-z0-9]+', a) else 0
    return a in valued or bool(first) and not a[first:]


def _arg_files(words):
    """The files xargs (-a, --arg-file) and GNU parallel (-a, --arg-file, :::: and ::::+) read their arguments from."""
    out, tool, listing, done = [], '', False, False
    for i, w in enumerate(words):
        if os.path.basename(w) in ('xargs', 'parallel') and not tool and (_strip(words[:i]) or ['sudo'])[0] in ('sudo', 'doas'):  # in the place of the command
            tool = os.path.basename(w); continue
        if not tool: continue
        if not done and os.path.basename(w) in ('xargs', 'parallel') and not _takes_next(words[i - 1], WRAPPER_VALUED[tool]):  # xargs … parallel …: its own lists too
            tool, listing = os.path.basename(w), False; continue
        done = done or not w.startswith('-') and not _takes_next(words[i - 1], WRAPPER_VALUED[tool]) and not listing and not w.startswith(':::')
        if w in ('::::', '::::+'): listing = True
        elif w.startswith(':::'): listing = False
        elif listing: out.append(w)
        elif done: continue  # the command's own words
        elif w in ('-a', '--arg-file') or w.startswith('--arg-file='): out += [w.split('=', 1)[1]] if '=' in w else words[i + 1:i + 2]
        elif _short_value(words, i, WRAPPER_VALUED[tool], 'a') is not None: out.append(_short_value(words, i, WRAPPER_VALUED[tool], 'a'))
    return out


# ---- queue #344: what a shell -c or eval script holds once the outer shell has filled it in, and file names handed on through a pipe
TRUSTED_ENV = ('HOME', 'TMPDIR', 'USER', 'LOGNAME')  # set by macOS for the user, not by the Bot on this line
REQUOTE = set('\'"\\`$;&|<>(){}#\n')  # in a value put into a script, what may close its quotes or start another command


def _quoted_parts(text):
    """The text inside each '…' and "…" of a script, as it is written."""
    out, quote, start, j = [], '', 0, 0
    while j < len(text):
        c = text[j]
        if quote == '"' and c == '\\': j += 1
        elif quote and c == quote: out.append(text[start:j]); quote = ''
        elif not quote and c == '\\': j += 1
        elif not quote and c in '\'"': quote, start = c, j + 1
        j += 1
    return out + ([text[start:]] if quote else [])


def _requoted(script):
    """A shell -c or eval script the shell running it may read otherwise than it is read here: the outer shell may have put in what
    $( … ) or `…` prints, a variable set on this line to quotes, ; or | (or set where its value is not known, or after eval or source),
    or a variable not known here inside quotes that keep ; | <( … ) or $( … ) from running (a ' in it ends the quotes)."""
    if GLUED in script or '$ZOOKSUB' in script: return True
    names = set(re.findall(r'\$\{?([A-Za-z_]\w*)', script))
    if not names and '$' not in script: return False
    if _sources(): return True
    for n in names:
        held = _values(n)
        if held is not None and any(set(v) & REQUOTE for v in held): return True
        if held is None and any(re.search(r'(?<![\w$])%s(?!\w)' % n, re.sub(r'\$\{?%s(?!\w)' % n, '', x.replace(script, ' '))) for x in _LINES): return True  # set on the line (not by the script itself), value not known
    for part in _quoted_parts(script):
        if re.search(r'[;&|<>()`\n]', part) and any(n not in TRUSTED_ENV and _values(n) is None for n in re.findall(r'\$\{?(\w+|[@*#?!-])', part)): return True
    return False


LISTERS = {'find', 'gfind', 'ls', 'gls', 'fd', 'fdfind', 'tree', 'rg', 'ripgrep', 'ag', 'ack', 'ugrep', 'pt', 'grep', 'egrep', 'fgrep', 'ggrep'}
EVERYWHERE = {'locate', 'glocate', 'mlocate', 'plocate', 'mdfind'}  # names from the whole disk
NOT_OPENED = {'echo', 'printf', 'basename', 'dirname', 'true', 'false', ':', 'test', '[', 'mkdir', 'touch', 'realpath', 'readlink'}


def _reaches(argv):
    """The command lists or searches file names in a folder that is, or holds, keys or a sign-in (the home folder), or in one that
    cannot be known."""
    words = _strip(_redirects(argv)[0])
    name = os.path.basename(words[0]) if words else ''
    if name in EVERYWHERE: return True
    if name not in LISTERS: return False
    starts = (_positional(words[1:], set()) or ['.']) if name in ('ls', 'gls') else _search_roots('find' if name == 'gfind' else name, words[1:])[0]
    rooted, unknown = _rooted(starts)
    return unknown or any(_secret_path(s) or _holds_any(s) for s in rooted + starts)


def _all_inner(text, depth=0):
    """Every command line inside $( … ), <( … ), >( … ) and `…` of the text, those inside them too."""
    found = [x for x in _inner(text) if x]
    return found + [y for x in found for y in (_all_inner(x, depth + 1) if depth < 4 else [x])]


def _piped_names(parts, n, piped, words, read, stripped, command):
    """File names a command opens that another command of the line lists (queue #344): … | xargs cat, xargs cat < <(find ~),
    find ~ | cpio -o, zip -@. Asked when what lists them reaches the home folder's keys, or the list file names one."""
    before = [os.path.basename(w) for w in words[:len(words) - len(stripped)]]
    prog = os.path.basename(stripped[0]) if stripped else ''
    opens = ('xargs' in before or 'parallel' in before) and prog and prog not in NOT_OPENED | DELETE_COMMANDS
    opens = opens or prog == 'cpio' and any(re.fullmatch(r'-[a-zA-Z]*o[a-zA-Z]*|--create', a) for a in stripped[1:]) or prog == 'zip' and '-@' in stripped
    if not opens: return []
    feeders, k = [], n
    while k in piped and k > 0: k -= 1; feeders.append(parts[k])  # every command before it in the pipe
    files = [r for r in read if not re.fullmatch(r'/dev/fd/\d+|/dev/stdin|-', r)]
    if files:  # xargs cat < list.txt: the names in the list, as xargs -a list.txt (not what a pipe before it writes)
        listed = _listed(files, prog, words)
        return [_hit('secret', '讀取 ' + _names(listed))] if listed else []
    if read or any(w.startswith('<<') for w in parts[n]):  # < <( … ), <<< "$( … )": a command inside the line hands the names on
        feeders += [p for x in _all_inner(command) for p in _split(_without_inner(x))[0]]
    return [_hit('secret', '讀取 （另一個指令列出的檔案，範圍包含家目錄）')] if any(map(_reaches, feeders)) else []


_read_secret_path = _secret_path  # zook_gate.py's own


def _secret_path(path):
    """Whether the path is a key's or sign-in's (zook_gate.py's _secret_path), once a reading for each path and folder while a line is
    read (#490: a long word of a line asked for each of its variables), looked up again for each new reading and outside one."""
    if not _LINES or not isinstance(path, str): return _read_secret_path(path)
    key = ('secret', path, _CWD[0], os.environ.get('ZOOK_DATA_DIR', ''), _MAIN[0], bool(set(path) & set('*?[')) and _dots())  # a script's GLOBIGNORE (#494)
    if key not in _FOLDERS[0]: _FOLDERS[0][key] = _read_secret_path(path)
    return _FOLDERS[0][key]
