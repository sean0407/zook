# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace: paths that lead to keys or to what runs by itself, however they are written
(#436, #439, #441). Each only adds to what is asked; nothing here lets anything through."""
import fnmatch

FIRM = '/system/volumes/data/'  # macOS shows the same files under /System/Volumes/Data/Users/… as under /Users/…
# Run by itself when a terminal opens, the Mac starts or git runs: writing one is 改系統設定, never 總是同意 (#436)
STARTUP_NAMES = {'.zshrc', '.zshenv', '.zprofile', '.zlogin', '.zlogout', '.bashrc', '.bash_profile', '.bash_login', '.bash_logout', '.profile',
                 '.kshrc', '.cshrc', '.tcshrc', '.login', '.gitconfig', '.envrc', '.bash_aliases', '.vimrc', '.tmux.conf',  # #494: direnv, vim, tmux
                 'usercustomize.py', 'sitecustomize.py'}  # every python3 runs them when it starts, and the .pth files below
STARTUP_PARTS = re.compile(r'(?i)/(?:\.config/(?:fish|git)|Library/Launch(?:Agents|Daemons)|\.git/hooks|\.husky)(?:/|$)|/\.git/config$|'
                           r'/(?:Library/Python/[^/]+/lib/python|\.local/lib/python[^/]*)/site-packages(?:/|$)|/site-packages/[^/]+\.pth$')
_MAIN = [False]  # reading as main did, without the forms below
BARE_LISTS = ('ls', 'tree')  # with no folder named: lists the one it runs in (#441)


def _firm(path):
    """The path, and the same path without /System/Volumes/Data in front (#441)."""
    return [path, path[len(FIRM) - 1:]] if path.lower().startswith(FIRM) else [path]


def _startup_file(path):
    """A file a shell, launchd or git runs by itself: as named, and what it really is (after links)."""
    full = os.path.normpath(_abs(path))
    for p in _firm(full) + _firm(_real(full)):
        if os.path.basename(p).lower() in STARTUP_NAMES or STARTUP_PARTS.search(p): return True
    return False


def _component_match(name, pattern, dots):
    """One part of a path against one part of a wildcard, as the shell matches it: a leading dot only by a dot, unless dots."""
    if name.startswith('.') and not pattern.startswith('.') and not dots: return False
    return fnmatch.fnmatchcase(name.lower(), pattern.lower())


def _dots():
    """* takes .ssh too in the lines being read: dotglob, GLOB_DOTS, GLOBIGNORE (#494)."""
    return any(re.search(r'(?i)dot_?glob|glob_?dots|globignore', line) for line in _LINES)


def _secret_glob(path):
    """A wildcard (* ? [ ]) that may name a folder of keys, a sign-in file, or something in them: ~/.s?h, /Users/*/.ssh, ~/.ss*/id_*
    (#439). Read from the words alone, whatever is on this Mac."""
    if not isinstance(path, str) or not set(path) & set('*?['): return False
    dots = _dots()
    places = SECRET_DIRS + CREDENTIALS + _accounts_folder()
    for p in _firm(os.path.normpath(_abs(_one_character(path)))):  # [sh], [[:lower:]]: one character, any
        parts = p.split('/')
        for place in {x for d in places for x in (d, os.path.realpath(d))}:
            need = place.rstrip('/').split('/')
            if len(parts) >= len(need) and all(_component_match(n, w, dots) for n, w in zip(need, parts)): return True
    return False


BRACKET = re.compile(r'\[(?:\[:\w+:\]|[^]/])+\]')


def _one_character(path):
    """Each [ … ] as ?, exactly as BRACKET over the whole path, in linear time (#494): a match never crosses a / and ends at a ], so
    what follows a part's last ] is left as it is (read whole, a long unclosed [ took seconds)."""
    out = []
    for part in path.split('/'):
        end = part.rfind(']') + 1
        out.append(BRACKET.sub('?', part[:end]) + part[end:])
    return '/'.join(out)


def _firm_forms(path):
    """The path without /System/Volumes/Data in front, as named and as it really is (after links); [] when it has none."""
    full = os.path.normpath(_abs(path))
    return list(dict.fromkeys(_firm(full)[1:] + _firm(_real(full))[1:]))


def _secret_firm(path):
    """A key or sign-in named under /System/Volumes/Data (#441)."""
    return any(_under(p, SECRET_DIRS + CREDENTIALS + _accounts_folder()) for p in _firm_forms(path))


def _holds_any(path):
    """_holds_secrets, and the same under /System/Volumes/Data (#441). Only where holding keys is asked, never where it lets through."""
    return _holds_secrets(path) or any(map(_holds_secrets, _firm_forms(path))) or _holds_browser(path)


def _secret_new(path):
    """A key named by a wildcard or under /System/Volumes/Data: what main did not see (#439, #441)."""
    return not _MAIN[0] and (_secret_glob(path) or _secret_firm(path) or _browser_key(path))


def _glob_places(paths, pat, as_is):
    """Where a Glob's pattern looks, from its folder; one with a $ is put in as_is too (_unfilled)."""
    base, out = paths[0] if paths else _CWD[0], []
    for x in dict.fromkeys([pat] + ([_file_url(pat), urllib.parse.unquote(re.sub(r'(?i)^file://[^/]*', '', pat))] if pat.lower().startswith('file://') else [])):  # ? is a wildcard, not a query
        out.append(x if os.path.isabs(_expand(x)) else os.path.join(base, x))
        if set(out[-1]) & set('$`') and '://' not in x: as_is[out[-1]] = _Found(os.path.join(as_is.get(base, base), os.path.expanduser(x) if x[:1] == '~' else x))
    return out


def _secret_main(path):
    """zook_gate's _secret_path as on main, so what main showed first is still shown (and measured) first."""
    was, _MAIN[0] = _MAIN[0], True
    try: return _read_secret_path(path)
    finally: _MAIN[0] = was


def _main_any(path):
    """_secret_any as on main: whether main found a key there (and so did not read on)."""
    was, _MAIN[0] = _MAIN[0], True
    try: return _secret_any(path)
    finally: _MAIN[0] = was


_redirects_main = _redirects


def _redirects(argv):
    """zook_gate's _redirects, and zsh's >! and >>! (read as > then !): the word after the ! is written too. Main's reading is kept
    whole (the word stays a word as well): this only adds."""
    words, read, written = _redirects_main(argv)
    written += [argv[i + 2] for i, w in enumerate(argv[:-2]) if set(w) <= set('<>&|') and '>' in w and argv[i + 1] == '!']
    return words, read, written


STARTUP_HOMES = ('', '.config/fish', '.config/git', 'Library/LaunchAgents')  # where a shell or launchd finds what it runs by itself


def _url_name(url):
    """The file name wget saves an address as (index.html for a bare site): '' when the address cannot be read."""
    try: return os.path.basename(urllib.parse.urlsplit(url if '://' in url else 'http://' + url).path)
    except ValueError: return ''


CLONE_VALUED = {'-b', '--branch', '-o', '--origin', '-u', '--upload-pack', '-c', '--config', '--depth', '--reference', '--reference-if-able',
                '--separate-git-dir', '--template', '-j', '--jobs', '--filter', '--shallow-since', '--shallow-exclude', '--server-option',
                '--bundle-uri', '--ref-format', '--revision'}


def _git_command(args):
    """Where git's own command is among its words (git -C dir -c k=v clone …), or None."""
    i = 0
    while i < len(args):
        if args[i] in ('-C', '-c', '--git-dir', '--work-tree', '--namespace', '--exec-path', '--config-env'): i += 2; continue
        if args[i].startswith('-'): i += 1; continue
        return i
    return None


WGET_VALUED = set('eoaiBtOTwQPlARDXIU')  # wget's short options that take a value: the rest of the word, or the next word (getopt)


def _wget_words(args):
    """({letter: [values]}, addresses) of a wget command read as getopt does: -oOUT.log is -o OUT.log, -nc and -nv are one option."""
    values, addresses, i = {}, [], 0
    while i < len(args):
        a = args[i]; i += 1
        if a == '--': addresses += args[i:]; break
        if a.startswith('--') or a == '-': continue
        if not a.startswith('-'): addresses.append(a); continue
        if a.startswith('-n'): continue  # -nc, -nv, -nd, -nH, -np
        for k, ch in enumerate(a[1:], 2):
            if ch in WGET_VALUED:
                value = a[k:]
                if not value and i < len(args): value = args[i]; i += 1
                values.setdefault(ch, []).append(value)
                break
    return values, addresses


def _unzip_lists(args):
    """unzip only lists, tests or prints (-l, -t, -v, -Z, -p, -c, -z): its option letters, never what -P (password) or -d takes."""
    skip = False
    for a in args:
        if skip: skip = False; continue
        if not a.startswith('-') or a.startswith('--'): continue
        for k, ch in enumerate(a[1:], 2):
            if ch in 'Pd': skip = k == len(a); break  # the value: the rest of the word, or the next one
            if ch in 'ltvZpcz': return True
    return False


def _write_targets(name, args, plain, targets):
    """(files, folders) a command writes that main did not read as writing (#494): awk -i inplace, sponge, git clone, wget's file and
    -P folder, patch's folder (its files come from the diff), and the folder tar or unzip unpacks into (already in targets)."""
    spaced = lambda key: [args[i + 1] for i, a in enumerate(args[:-1]) if a == key] + [a.split('=', 1)[1] for a in args if a.startswith(key + '=')]
    listing = name == 'unzip' and _unzip_lists(args)  # unzip -l, -t, -p: nothing unpacked
    files, folders = [], list(targets) if name in TARS or name == 'unzip' and not listing else []
    if name in TARS and any(a in ('--extract', '--get') or re.fullmatch(r'-?[a-zA-Z]*x[a-zA-Z]*', a) for a in args[:1] + [a for a in args if a[:1] == '-']):
        folders += spaced('--directory')  # tar x --directory ~ (main read only --directory=); packing or listing writes nothing there
    if name in ('awk', 'gawk') and any(re.fullmatch(r'inplace(?:\.awk)?', v) for v in spaced('--include') + spaced('-i') + [a[2:] for a in args if a.startswith('-i')]):
        words, i, script = [], 0, False
        while i < len(args):
            a = args[i]; i += 1
            if a in ('-i', '--include', '-v', '--assign', '-f', '--file', '-F', '--field-separator', '-E', '--exec', '-e', '--source'):
                script |= a in ('-f', '--file', '-E', '--exec', '-e', '--source'); i += 1
            elif a.startswith('-'): script |= a.startswith(('-f', '--file=', '-E', '--exec=', '-e', '--source='))  # the program given (-e, --source)
            else: words.append(a)
        files += words if script else words[1:]  # the files after the program (-f FILE: no program word), not the program
    if name == 'sponge': files += plain
    at = _git_command(args) if name == 'git' else None
    if at is not None and args[at] == 'clone':  # the command itself, not a word after it (git log --grep clone)
        base = os.path.join('', *[_expand(v) for i in range(at) for v in [_short_value(args[:at], i, set(), 'C')] if v])  # git -C a -C b: in a/b
        rest, i = [], at + 1
        while i < len(args):
            a = args[i]; i += 1
            if a in CLONE_VALUED: i += 1
            elif not a.startswith('-'): rest.append(a)
        named = lambda a: re.sub(r'\.git$', '', re.split(r'[/:]', a.rstrip('/'))[-1])
        names = rest[-1:] if len(rest) == 2 else rest + [named(a) for a in rest]  # source and folder: only the folder; else every word may be
        files += [os.path.join(base, n) for n in dict.fromkeys(names) if n]
    if name == 'wget' and '--spider' not in args:  # --spider only looks
        values, addresses = _wget_words(args)
        where = values.get('P', []) + spaced('--directory-prefix')
        if not values.get('O') and not any(a.startswith('--output-document') for a in args):  # -O FILE: only that file is written (main reads it)
            folders += where
            files += [os.path.join(w, n) for a in addresses for n in [_url_name(a)] if n for w in where or ['.']]
    if name == 'patch' and args not in (['--version'], ['-v'], ['--help']):  # those alone only print
        folders += [v for i in range(len(args)) for v in [_short_value(args, i, set(), 'd')] if v] + spaced('--directory') or ['.']
    return files, folders


def _startup_folder(path):
    """Unpacking or patching here may write a file run by itself: a home folder or one above it, ~/.config, ~/Library, or such a
    folder itself."""
    full = os.path.normpath(_abs(path))
    for p in {x.rstrip('/').lower() or '/' for x in _firm(full) + _firm(os.path.realpath(full))}:
        if _startup_file(p): return True
        for place in {y for h in HOMES for x in STARTUP_HOMES for y in (os.path.join(h, x), os.path.realpath(os.path.join(h, x)))}:
            place = place.rstrip('/').lower()
            if place == p or place.startswith(p.rstrip('/') + '/'): return True
    return False


def _more_hits(files, folders, found):
    """The lines for what only #494 reads as written, each kind added only when the card has none yet: what main found stays as it
    was (a new file never takes the place of main's line)."""
    files, folders = _after_cd(files), _after_cd(folders)
    if not files and not folders: return []
    inside = [os.path.join(f, '_') for f in folders]  # what is written in a folder, not the folder (a Bot's own workspace is its work)
    have, out = {k for k, _ in found}, []
    guard = _once([t for t, x in zip(files + folders, files + inside) if _guard_path(x)])
    if 'guard' not in have and guard: out.append(_hit('guard', '修改 ' + _names(guard)))
    risky = _once([t for t, x in zip(files + folders, files + inside) if _system_path(x)] + [f for f in folders if _startup_folder(f)])
    held = {_same(f) for f in folders} & {_same(t) for t in risky}  # only a folder holds what else is listed
    risky = [t for t in risky if not any(_same(t) != f and _under(t, [f]) for f in held)] or risky  # a folder, not also each file in it
    if 'system' not in have and risky: out.append(_hit('system', '寫入 ' + _names(risky)))
    return out


def _same(path):
    return _real(os.path.normpath(_abs(path)))


def _once(paths):
    """Each place once, however it is written (~/.zshrc and ./.zshrc from ~ are one)."""
    return list({_same(p): p for p in reversed(paths)}.values())[::-1]


def _more_secret(files, folders, found):
    """A key's place written only #494 reads (wget -P ~/.ssh, cd ~ && wget …/.netrc): only where the place is certain, and only when the
    card holds no key line at all, so both readings of a card (#234) count the same lines."""
    if any(k == 'secret' for k, _ in found): return []
    files, folders = _after_cd(files), _after_cd(folders)
    sure = lambda p: '$' not in p and os.path.isabs(_expand(p))
    keys = _once([t for t in files if sure(t) and _secret_path(t)] + [f for f in folders if sure(f) and _secret_path(os.path.join(f, '_'))])
    return [_hit('secret', '寫入 ' + _names(keys))] if keys else []


def _after_cd(paths):
    """Where each relative path is after the line's cds: the folder the line starts in only when no cd leads elsewhere (cd proj &&
    tar xf a.tar unpacks in proj, not also here)."""
    if not paths: return []
    key = ('after', tuple(paths), _CWD[0], tuple(_LINES))
    if _LINES and key in _FOLDERS[0]: return list(_FOLDERS[0][key])
    out, simple = [], _one_cd()
    for t in paths:
        found = _resolved(t) or _as_before(t) or [t]
        start = os.path.normpath(os.path.join(_CWD[0], _expand(t)))
        later = [x for x in found if os.path.normpath(_abs(x)) != start] if simple else []
        out += later or found
    if _LINES: _FOLDERS[0][key] = list(out)
    return out


CD_WORDS = re.compile(r'(?:^|[\s;&|(`])(?:cd|pushd|popd|chdir)(?=$|[\s;&|)`])')


def _one_cd():
    """The line is only `cd X && …` with no other cd anywhere (nor ; || ( or a newline): what follows runs in X or not at all."""
    if not _LINES: return False
    inner = _LINES[-1]
    if not re.match(r'''\s*cd\s+(?:"[^"$`\\]+"|'[^']+'|[^\s;&|()`$<>"']+)\s*&&''', inner) or re.search(r';|\|\||\n|\(|`|(?<![&|<>])&(?![&>])', inner): return False  # 2>&1, &> are no background
    return all(len(CD_WORDS.findall(line)) == 1 for line in _LINES)
