# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace: paths that lead to keys or to what runs by itself, however they are written
(#436, #439, #441). Each only adds to what is asked; nothing here lets anything through."""
import fnmatch

FIRM = '/system/volumes/data/'  # macOS shows the same files under /System/Volumes/Data/Users/… as under /Users/…
# Run by itself when a terminal opens, the Mac starts or git runs: writing one is 改系統設定, never 總是同意 (#436)
STARTUP_NAMES = {'.zshrc', '.zshenv', '.zprofile', '.zlogin', '.zlogout', '.bashrc', '.bash_profile', '.bash_login', '.bash_logout', '.profile',
                 '.kshrc', '.cshrc', '.tcshrc', '.login', '.gitconfig'}
STARTUP_PARTS = re.compile(r'(?i)/(?:\.config/(?:fish|git)|Library/Launch(?:Agents|Daemons)|\.git/hooks)(?:/|$)|/\.git/config$')
_MAIN = [False]  # reading as main did, without the forms below
BARE_LISTS = ('ls', 'tree')  # with no folder named: lists the one it runs in (#441)


def _firm(path):
    """The path, and the same path without /System/Volumes/Data in front (#441)."""
    return [path, path[len(FIRM) - 1:]] if path.lower().startswith(FIRM) else [path]


def _startup_file(path):
    """A file a shell, launchd or git runs by itself: as named, and what it really is (after links)."""
    full = os.path.normpath(_abs(path))
    for p in _firm(full) + _firm(os.path.realpath(full)):
        if os.path.basename(p).lower() in STARTUP_NAMES or STARTUP_PARTS.search(p): return True
    return False


def _component_match(name, pattern, dots):
    """One part of a path against one part of a wildcard, as the shell matches it: a leading dot only by a dot, unless dots."""
    if name.startswith('.') and not pattern.startswith('.') and not dots: return False
    return fnmatch.fnmatchcase(name.lower(), pattern.lower())


def _secret_glob(path):
    """A wildcard (* ? [ ]) that may name a folder of keys, a sign-in file, or something in them: ~/.s?h, /Users/*/.ssh, ~/.ss*/id_*
    (#439). Read from the words alone, whatever is on this Mac."""
    if not isinstance(path, str) or not set(path) & set('*?['): return False
    dots = any(re.search(r'(?i)dot_?glob|glob_?dots', line) for line in _LINES)  # dotglob, GLOB_DOTS: * takes .ssh too
    places = SECRET_DIRS + CREDENTIALS + _accounts_folder()
    for p in _firm(os.path.normpath(_abs(re.sub(r'\[(?:\[:\w+:\]|[^]/])+\]', '?', path)))):  # [sh], [[:lower:]]: one character, any
        parts = p.split('/')
        for place in {x for d in places for x in (d, os.path.realpath(d))}:
            need = place.rstrip('/').split('/')
            if len(parts) >= len(need) and all(_component_match(n, w, dots) for n, w in zip(need, parts)): return True
    return False


def _firm_forms(path):
    """The path without /System/Volumes/Data in front, as named and as it really is (after links); [] when it has none."""
    full = os.path.normpath(_abs(path))
    return list(dict.fromkeys(_firm(full)[1:] + _firm(os.path.realpath(full))[1:]))


def _secret_firm(path):
    """A key or sign-in named under /System/Volumes/Data (#441)."""
    return any(_under(p, SECRET_DIRS + CREDENTIALS + _accounts_folder()) for p in _firm_forms(path))


def _holds_any(path):
    """_holds_secrets, and the same under /System/Volumes/Data (#441). Only where holding keys is asked, never where it lets through."""
    return _holds_secrets(path) or any(map(_holds_secrets, _firm_forms(path)))


def _secret_new(path):
    """A key named by a wildcard or under /System/Volumes/Data: what main did not see (#439, #441)."""
    return not _MAIN[0] and (_secret_glob(path) or _secret_firm(path))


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
