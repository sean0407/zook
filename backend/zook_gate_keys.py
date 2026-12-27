# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load): keys that are reached without a path that says so: a key file named by its bare
name in the folder the command runs in, one inside a folder that is searched or printed whole, one in another version (git show
HEAD:file), and the places written in a program's own code."""

# ---- places written in code
LITERAL = re.compile(r'''(?<![\w\\])(?:[rbfuRBFU]{1,2})?("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')''')
HOMES_IN_CODE = re.compile(r'''^(?:~|\$HOME|\$\{HOME\}|[$#]?\{[^{}]*\}|%s|/Users/[^/]+)(?=/)''')
PLACE_LIKE = re.compile(r'''(?i)\.(?:ssh|aws|gnupg|docker|kube|netrc|git-credentials|npmrc|pypirc|grok|codex|gemini|claude|antigravity|cursor)\b|\.config|Keychains|\.env|id_(?:rsa|dsa|ecdsa|ed25519)|\.(?:pem|p12|pfx|key|keychain)\b|credentials|auth\.json|creds\.json|client_secret|service[-_]account''')
CODE_WRITES = re.compile(r'''\bwrite|\bappend|\bcopy|\bmove|\brename|\bsymlink|\bputs\b|\bprint\b[^\n]*>>|>>|,\s*["'](?:[wax]\+?b?t?|[wa]\w*)["']|mode\s*=\s*["'][wax]|createWriteStream|\btruncate|\breplaceItem''')


def _code_places(code):
    """The keys, and the files run by themselves that it may write, named in a program's text: in a quoted word, or in words joined one
    after another (os.path.join(home, '.config', 'gh')). Only words that look like such a place are looked at."""
    if not isinstance(code, str) or _TEXT[0]: return []
    words, run, last = [], [], None
    for m in LITERAL.finditer(code):
        word = m.group(1)[1:-1].replace('\\/', '/')
        gap = code[last - 1:m.start(1) + 1] if last else ''
        run = run + [word] if last and len(gap) < 12 and re.fullmatch(r'''["']\s*[,/+.)(]*\s*[rbfuRBFU]?["']''', gap) else [word]
        last = m.end(1); words.append(word)
        if 1 < len(run) <= 8: words.append(''.join(run) if not set(gap) & set(',/') else '/'.join([run[0].rstrip('/')] + [x.strip('/') for x in run[1:]]))  # 'a' + 'b', or 'a', 'b'
    keys, starts = [], []
    writes = bool(CODE_WRITES.search(code))
    for w in dict.fromkeys(words):
        if not w or len(w) > 300 or ' ' in w.strip() and not re.match(r'[~/$]', w) or '://' in w: continue
        place = HOMES_IN_CODE.sub('~', w)
        if '$' in place: continue  # a formula, or a part only known when it runs
        if re.match(r'/(?:\.\w|Library/Launch)', place): place = '~' + place  # home + '/.zshrc'
        forms = [place] + (['~/' + place] if re.match(r'\.\w|Library/', place) else [])
        if PLACE_LIKE.search(place) and not re.fullmatch(r'[.*]+\w+', place.replace('.env', '')) and not set(place) & set('*?^|()\\') and any(map(_secret_path, forms)): keys.append(place)
        elif writes and any(_startup_file(f) for f in forms if '/' in f or f.lower() in STARTUP_NAMES): starts.append(place)
    def whole(found):  # one place written in parts is one: not its parts, nor what a mode or an encoding after it was joined to
        bare = {k: k.strip('~/') for k in found}
        return [k for k in bare if not any(o != bare[k] and (bare[k].startswith(o) or o.endswith(bare[k])) for o in bare.values())]
    keys, starts = whole(keys), whole(starts)
    return ([_hit('secret', '讀取 ' + _some_names(keys, '個位置'))] if keys else []) + ([_hit('system', '寫入 ' + _some_names(starts, '個位置'))] if starts else [])


def _some_names(paths, counted):
    """As many names as one card holds with room, and how many there are in all: a long list is never a refusal."""
    held = [p for i, p in enumerate(paths) if not i or i < 3 and sum(map(len, paths[:i + 1])) < 130]
    return _names(held) + ('等 %d %s' % (len(paths), counted) if len(held) < len(paths) else '')


# ---- the files python -m and python3 FOLDER run
def _python_file(name, args, folders):
    """The local file python3 -m NAME (NAME.py, NAME/__main__.py) or python3 FOLDER (its __main__.py) runs, from the folders the line may
    be in; '' when it is none of the user's (a module of the standard library or an installed one)."""
    found = _letter_values(args, 'm', 'WXcQ')
    base = found[0].replace('.', '/') if found and re.fullmatch(r'[\w.]+', found[0]) else ''
    first = '' if found else next((a for i, a in enumerate(args) if not a.startswith('-') and not (i and args[i - 1] in ('-W', '-X'))), '')
    for f in folders or []:
        for one in ([base + '.py', base + '/__main__.py'] if base else [os.path.join(_expand(first), '__main__.py')] if first else []):
            if os.path.isfile(os.path.join(f, one)): return os.path.join(f, one)
    return ''


# ---- a key file named by its bare name
NOT_READ = NOT_OPENED | {'ls', 'stat', 'file', 'wc', 'du', 'cd', 'pushd', 'chdir', 'export', 'unset', 'shasum', 'md5', 'md5sum', 'sha256sum', 'cksum', 'defaults', 'plutil', 'which', 'type', 'command', 'kill', 'pkill',
                         'killall', 'pgrep', 'ps', 'npm', 'pnpm', 'yarn', 'pip', 'pip3', 'brew', 'say', 'osascript', 'alias', 'read', 'set', 'seq', 'sleep', 'curl', 'wget', 'gh', 'git', 'find', 'chmod', 'chown', '[[', 'trap', 'expr', 'let', 'zip', 'unzip', 'for', 'select'}


TAKES_PATTERN = re.compile(r'--?\w*(?:exclude|ignore|include|pattern|glob|filter|name)')  # rsync --exclude '*.pem': no file is named


def _wild_keys(name, word):
    """The key files a word with wildcards names (cat *.key, cat {a,server.key}); for a command that prints or copies files also those
    that are there now (cat serv*)."""
    if ('/' in word or word.startswith('.') or _folders() != [_CWD[0]]) and _secret_any(word): return []  # named already
    out = []
    for w in _braces(word)[:20]:
        folder, base = os.path.split(w)
        if not set(w) & set('*?['): out += [w] if CREDENTIAL_NAMES.match(base) and not SAMPLE_KEY.search(base) else []; continue
        if not folder and CREDENTIAL_NAMES.match(base): out.append(w); continue
        if name not in PRINTERS | {'cp', 'ditto', 'rsync'} or set(folder) & set('*?[$`') or not set(base) & set('*?['): continue
        for at in _folders() or []:
            try: names = sorted(os.listdir(os.path.join(at, _expand(folder)) if folder else at))
            except OSError: continue
            out += [_found(os.path.normpath(os.path.join(at, _expand(folder), n))) for n in names if CREDENTIAL_NAMES.match(n) and not SAMPLE_KEY.search(n) and _component_match(n, base, _dots())]
    return [p for i, p in enumerate(dict.fromkeys(out)) if not i or sum(len(_abs(x)) for x in out[:i + 1]) < 130]  # a card with room


def _bare_keys(name, args):
    """The words of a command that reads, copies or encodes files that name a key file in the folder it runs in (cat server.key)."""
    if _TEXT[0] or name in NOT_READ or name in DELETE_COMMANDS or name in ('make', 'just', 'docker', 'kubectl'): return []
    out = []
    for i, a in enumerate(args):
        w = a.split('=', 1)[1] if a.startswith('--') and '=' in a else a
        if set(w) & set('*?[{') and not set(w) & set(' $`\n') and not a.startswith('-') and '://' not in w and name != 'case' and not (i and TAKES_PATTERN.match(args[i - 1])) and _own(a): out += _wild_keys(name, w)
        if a.startswith('-') and w is a or set(w) & set('/$*?[{ ') or i and args[i - 1] in ('-m', '--message', '-e', '--regexp', '-t', '--title', '--arg', '--argjson', '-n'): continue
        if not w.lower().startswith('.env') and CREDENTIAL_NAMES.match(w.lstrip('@')) and _own(a): out.append(w.lstrip('@'))
    return list(dict.fromkeys(out))


def _versions(args):
    """git show HEAD:.env, git cat-file -p main:app/.env, stash@{0}:.env: the path after the version."""
    at = _git_command(args)
    if _TEXT[0] or at is None or args[at] not in ('show', 'cat-file', 'diff', 'archive', 'restore', 'checkout', 'grep', 'ls-tree', 'difftool', 'blame', 'log'): return []
    return [m.group(1) for a in args[at + 1:] for m in [re.match(r'(?!/|\.|~)[\w@{}~^./+-]*:(?!/)(.+)$', a)] if m and '://' not in a]


# ---- a key file inside what is searched or printed whole
NOT_WALKED = {'.git', 'node_modules', '.venv', 'venv', 'site-packages', '__pycache__', '.next', '.tox', 'Pods', 'vendor', '.Trash'}
SAMPLE_KEY = re.compile(r'(?i)\.(?:example|sample|template|dist|defaults?|test)$|\.pub$')
WALKED_MOST = 20000
PRINTERS = {'cat', 'head', 'tail', 'less', 'more', 'bat', 'strings', 'base64', 'xxd', 'hexdump', 'od', 'nl', 'tac', 'awk', 'gawk', 'sed', 'gsed', 'jq'}
NO_PATTERN = '\ue3ff'  # stands for the empty pattern of grep '' FILE, which is in every line (_split)
GREPS = {'grep', 'egrep', 'fgrep', 'ggrep', 'rg', 'ripgrep', 'ugrep', 'ag', 'ack', 'pt'}


def _keys_under(folder):
    """The key files in a folder and below it (never what a program installed there: node_modules, .venv), once a reading."""
    key = ('keys', folder)
    if key in _FOLDERS[0]: return list(_FOLDERS[0][key])
    out, seen = [], 0
    for top, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if d not in NOT_WALKED)
        seen += len(dirs) + len(files)
        out += [_found(os.path.join(top, f)) for f in sorted(files) if CREDENTIAL_NAMES.match(f) and not SAMPLE_KEY.search(f)]
        if seen > WALKED_MOST or len(out) > 200: break
    _FOLDERS[0][key] = out
    return list(out)


MOST_STEPS = 2e8  # what the searches tried in one reading may take: a few seconds


def _slow(pattern, lines):
    """Trying the pattern on these lines may take too long: a repeated group, or too many steps for its repeats and choices, counted
    over all the searches of a reading. Then it is asked without trying."""
    if re.search(r'(?<!\\)\)[*+{]', pattern): return True
    repeats, choices = len(re.findall(r'(?<!\\)[*+{]', pattern)), len(re.findall(r'(?<!\\)[|?]', pattern))
    if repeats > 8 or choices > 24: return True
    _FOLDERS[0]['steps'] = _FOLDERS[0].get('steps', 0) + sum((len(x) + 1) ** (repeats + 1) for x in lines) / math.factorial(repeats + 1) * 2 ** choices
    return _FOLDERS[0]['steps'] > MOST_STEPS


def _says(path, patterns, fixed, any_case, basic, inverted, many=False):
    """The search's pattern is in the key file, so what it prints holds a line of it; also when the pattern cannot be read here, or may
    run over several lines (many)."""
    if inverted or not patterns or NO_PATTERN in patterns: return True
    try:
        with open(path, 'rb') as f: lines = f.read(1 << 20).decode('utf-8', 'replace').split('\n')
    except OSError: return True
    for p in patterns:
        if set(p) & set('`\n') or many and set(p) & set('\\[.(') or '$ZOOKSUB' in p or GLUED in p or re.search(r'\$[A-Za-z_{]', p): return True
        if basic: p = re.sub(r'\\([|(){}+?])|([|(){}+?])', lambda m: m.group(1) or '\\' + m.group(2), p)
        p = re.sub(r'\[:(\w+):\]', lambda m: {'alpha': 'a-zA-Z', 'digit': '0-9', 'alnum': 'a-zA-Z0-9', 'space': r'\s', 'upper': 'A-Z', 'lower': 'a-z'}.get(m.group(1), r'\S'), p)
        if not fixed and _slow(p, lines): return True
        try: found = re.compile(re.escape(p) if fixed else p, re.I if any_case else 0).search
        except (re.error, RecursionError, OverflowError): return True
        if any(map(found, lines)): return True
    return False


def _glob_takes(name, globs):
    return any(fnmatch.fnmatchcase(name, os.path.basename(x.rstrip('/')) or x) for g in globs for x in _braces(g))


def _braces(text, depth=0):
    m = re.search(r'\{([^{}]*)\}', text)
    return [y for v in m.group(1).split(',') for y in _braces(text[:m.start()] + v + text[m.end():], depth + 1)] if m and depth < 4 else [text]


def _search_keys(name, args, folders, more=()):
    """The key files a recursive search prints lines of: under these folders, let through by its own globs, with the pattern in them."""
    opts = _options(args); flags = {c for a in opts if re.fullmatch(r'-[A-Za-z.]+', a) for c in a[1:]}
    rg = name in ('rg', 'ripgrep'); own = name in ('rg', 'ripgrep', 'ag', 'ack', 'pt')
    if flags & {'l', 'L', 'c', 'q'} - ({'L'} if own else set()) or any(a.split('=', 1)[0] in ('--files', '--files-with-matches', '--files-without-match', '--count', '--quiet', '--silent', '--count-matches') for a in opts): return []
    valued = RG_VALUED if rg else UGREP_VALUED if name == 'ugrep' else GREP_ONLY_VALUED
    spaced = lambda *keys: [v for i, a in enumerate(opts) for v in [args[i + 1] if a in keys and i + 1 < len(args) else a.split('=', 1)[1] if '=' in a and a.split('=', 1)[0] in keys else None] if v is not None]
    globs = spaced('--include', '-g', '--glob', '--iglob'); kinds = spaced('-t', '--type')
    if own and kinds and not set(kinds) & {'json', 'all'}: return []
    take = [g for g in globs if not g.startswith('!')]; leave = [g[1:] for g in globs if g.startswith('!')] + spaced('--exclude', '--exclude-dir')
    patterns = spaced('-e', '--regexp') + [v for i in range(len(opts)) for v in [_short_value(args, i, valued - {'-e'}, 'e')] if v and args[i] != '-e'] or _positional(args, valued)[:1]
    patterns = list(more) or patterns
    hidden = not own or any(a in ('--hidden', '-.', '--no-ignore-dot') for a in opts) or sum(a.count('u') for a in opts if re.fullmatch(r'-[a-zA-Z]*u[a-zA-Z]*', a)) >= (2 if rg else 1)
    all_files = not rg or any(a.startswith('--no-ignore') for a in opts) or 'u' in flags
    out = []
    for folder in folders:
        if not os.path.isdir(folder): continue
        ignored = [] if all_files else _ignored(folder)
        for k in _keys_under(folder):
            steps = os.path.relpath(k, folder).split(os.sep); base = steps[-1]
            if not hidden and any(s.startswith('.') for s in steps) or take and not _glob_takes(base, take) or any(_glob_takes(s, leave) for s in steps) or any(_glob_takes(s, ignored) for s in steps): continue
            if _says(k, patterns, 'F' in flags or name == 'fgrep', 'i' in flags or 'S' in flags, name in ('grep', 'ggrep') and 'E' not in flags and 'P' not in flags, 'v' in flags or '--invert-match' in opts, many=bool(flags & {'U', 'z'} or any(a.startswith(('--multiline', '--null-data')) for a in opts))): out.append(k)
    return list(dict.fromkeys(out))


def _apart(args, valued):
    """grep's -rf FILE as -r -f FILE, and -rfFILE and -ne '' too: the word after them is a pattern or a file of patterns, no folder."""
    out, letters = [], {v[1] for v in valued if len(v) == 2}
    for i, a in enumerate(args):
        if a == '--': return out + args[i:]
        k = next((k for k, c in enumerate(a) if k and c in letters), 0) if re.match(r'-[A-Za-z]', a) else 0
        out += [w for w in ([a[:k]] if k > 1 else []) + ['-' + a[k]] + [a[k + 1:]] if w] if k and a[k] in 'ef' else [a]
    return out


def _every_line_keys(name, args):
    """The key files grep '' FILE or grep -f PATTERNS FILE prints: main's rules are asked without these patterns, so this only adds."""
    if _TEXT[0]: return []
    valued = RG_VALUED if name in ('rg', 'ripgrep') else UGREP_VALUED if name == 'ugrep' else GREP_ONLY_VALUED; args = _apart(args, valued); opts = _options(args)
    files = [v for i in range(len(opts)) for v in [_short_value(args, i, valued - {'-f'}, 'f')] if v] + [a.split('=', 1)[1] if '=' in a else ''.join(args[i + 1:i + 2]) for i, a in enumerate(opts) if a.split('=', 1)[0] == '--file']
    if NO_PATTERN not in args and not files: return []
    held = []
    for f in files:
        try: data = _script_bytes(_abs((_resolved(f) or [f])[0]))
        except FileNotFoundError:
            if not _writes(f): continue  # the search fails
            data = None
        except OSError: data = None
        held += [x or NO_PATTERN for x in data.decode('utf-8', 'replace').rstrip('\n').split('\n')] if data is not None else [NO_PATTERN]
    if NO_PATTERN in args or len(held) > 200: held = [NO_PATTERN]
    if not held: return []
    rooted = _once(_rooted(_search_roots(name, args)[0])[0])
    flags = {c for a in opts if re.fullmatch(r'-[A-Za-z]+', a) for c in a[1:]}
    if flags & {'l', 'L', 'c', 'q'} - ({'L'} if name not in ('grep', 'egrep', 'fgrep', 'ggrep', 'ugrep') else set()): return []
    return [r for r in rooted if os.path.isfile(r) and CREDENTIAL_NAMES.match(os.path.basename(r)) and not SAMPLE_KEY.search(r)] or (_search_keys(name, args, rooted, held) if _search_roots(name, args)[1] else [])


def _ignored(folder):
    try:
        with open(os.path.join(folder, '.gitignore'), encoding='utf-8', errors='replace') as f: return [x.strip().strip('/') for x in f.read(65536).splitlines() if x.strip() and x[0] not in '#!']
    except OSError: return []


def _found_keys(args, folders, sub):
    """The key files find hands to a command that prints what is in them (find . -type f -exec cat {} +, … | xargs grep KEY)."""
    words = _start(sub); name = os.path.basename(words[0]) if words else ''
    if name not in PRINTERS | GREPS or name in ('sed', 'gsed') and any(re.match(r'-\w*i|--in-place', a) for a in words[1:]): return []
    takes, leaves, most, skip = [], [], 99, False
    for i, a in enumerate(args[:-1]):
        if a in ('-name', '-iname', '-path', '-wholename'):
            (leaves if i and args[i - 1] in ('!', '-not', '\\!') or '-prune' in args[i:i + 5] else takes).append(args[i + 1])
        if a == '-maxdepth' and args[i + 1].isdigit(): most = int(args[i + 1])
    if '-type' in args and args[args.index('-type') + 1:][:1] == ['d']: return []
    out = []
    for folder in folders:
        for k in _keys_under(folder) if os.path.isdir(folder) else []:
            steps = os.path.relpath(k, folder).split(os.sep)
            hit = lambda globs: any(fnmatch.fnmatchcase(s, g.replace('*/', '').strip('/').replace('/*', '')) for g in globs for s in steps)
            if len(steps) > most or takes and not hit(takes) or hit(leaves): continue
            if name in GREPS:
                flags = {c for a in words[1:] if re.fullmatch(r'-[A-Za-z]+', a) for c in a[1:]}
                if flags & set('lLcq') or not _says(k, _positional(words[1:], GREP_ONLY_VALUED)[:1], 'F' in flags, 'i' in flags, 'E' not in flags, 'v' in flags, many=bool(flags & {'U', 'z'} or any(a.startswith(('--multiline', '--null-data')) for a in words))): continue
            out.append(k)
    return list(dict.fromkeys(out))


def _keys_hit(keys):
    return [_hit('secret', '讀取 ' + _some_names(keys, '個金鑰檔'))] if keys and not _TEXT[0] else []


def _piped_keys(parts, n, piped, words, stripped):
    """find … | xargs cat: the key files among what find lists."""
    if n not in piped or _redirects(parts[n])[1] or not any(os.path.basename(w) == 'xargs' for w in words[:len(words) - len(stripped)]): return []
    k = n
    while k in piped: k -= 1
    first = _start(_redirects(parts[k])[0])
    if first[:1] != ['find'] or any(os.path.basename((_start(_redirects(p)[0]) or [''])[0]) in GREPS for p in parts[k + 1:n]): return []
    return _keys_hit(_found_keys(first[1:], _rooted(_search_roots('find', first[1:])[0])[0], stripped))


NEUTRAL = ('a.json', 'index.js', 'main.py', 'a.txt', 'README.md', 'config.yml', '.gitignore')  # a glob that takes one of these is about other files


def _tool_keys(data, paths, listing):
    """A CLI's own search tool: the key files its glob asks for by name, or in the folder searched with the pattern in them, when it
    prints lines (not only names)."""
    globs = [g for key in ('glob', 'include_pattern', 'include', 'includes') for v in [data.get(key)] for g in (v if isinstance(v, list) else [v]) if isinstance(g, str) and g]
    globs = [y for g in globs for y in ([g] if '{' in g else g.split(','))]
    pattern = data.get('pattern', data.get('query'))
    said = pattern if isinstance(pattern, str) and pattern else ''
    named = [g for g in globs if not g.startswith('!') and not any(_glob_takes(s, [g]) for s in NEUTRAL)]
    if listing or data.get('type') and data.get('type') != 'json': return []
    take = [g for g in globs if not g.startswith('!')]; leave = [g[1:] for g in globs if g.startswith('!')]
    out = []
    for folder in paths:
        for k in _keys_under(folder) if os.path.isdir(folder) else []:
            base = os.path.basename(k)
            if take and not _glob_takes(base, take) or _glob_takes(base, leave): continue
            if named and _glob_takes(base, named) or _says(k, [said] if said else [], False, data.get('-i') is True or data.get('case_insensitive') is True, False, False, bool(data.get('multiline'))): out.append(k)
    return list(dict.fromkeys(out))
