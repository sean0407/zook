# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace: a Bot's own scratch folder and moving files into it (queue #261)."""
import os, re, stat

# ---- the Bot's own scratch folder (queue #261): its files are deleted by Zook's zook_clean_scratch tool (scratch.py), never by a
# shell rm without asking. Zook makes one folder for each Bot (<data>/workspaces/<Bot>/.zook-scratch) and gives this hook its path
# and device:inode (ZOOK_SCRATCH, ZOOK_SCRATCH_ID). What is in it is deleted by that tool without asking, so moving a file into a
# scratch folder is asked as a delete: nothing of the user's gets there without the user's yes.
SCRATCH_PART = re.compile(r'(?i)(?:^|/)\.zook-scratch(?:/|$)')


def _in_scratch(path):
    """A path that is named as, or really is (after links), in a Bot's scratch folder; the folder itself counts."""
    if SCRATCH_PART.search(path): return True
    real = _found(os.path.realpath(path))
    folder = os.environ.get('ZOOK_SCRATCH', '')
    return bool(SCRATCH_PART.search(real)) or bool(folder) and _under(real, [folder])


def _own_scratch(path):
    """Already right in this Bot's own scratch folder, the very one Zook made (its device:inode): moving it about there deletes
    nothing of the user's."""
    ident = os.environ.get('ZOOK_SCRATCH_ID', '')
    try: info = os.stat(os.path.dirname(path.rstrip('/')) or '/')
    except OSError: return False
    return bool(ident) and stat.S_ISDIR(info.st_mode) and '%d:%d' % (info.st_dev, info.st_ino) == ident


def _line_folders(whole):
    """Every folder a command of this line may run in: where it starts and each cd / pushd target, whatever their order (one may fail
    or be skipped); None when one cannot be known (a variable, cd -, popd, a relative cd that CDPATH may lead elsewhere, env -C,
    git -C)."""
    if re.search(r'(?:^|[\s;&|(])(?:-C|--chdir)\b', whole) and re.search(r'\b(?:env|git)\b', whole): return None
    if re.search(r'\bgit\b', whole) and re.search(r'(?:^|\s)--(?:git-dir|work-tree)\b', whole): return None
    folders = [_CWD[0]]
    for part in _split(_without_inner(whole))[0]:
        words = _strip(list(_redirects(part)[0]))  # builtin cd, command cd, then cd …
        if not words: continue
        if words[0] == 'popd': return None
        if words[0] in ('cd', 'pushd', 'chdir'):
            rest = [w for w in words[1:] if not re.fullmatch(r'-[LPe@]+', w)]
            if any(map(_not_filled, rest)): return None
            where = _cd_word(whole, rest[0]) if rest else '~'  # D="/work"; cd "$D" (#416)
            if where == '-' or set(where) & set('$`*?[]{}\\'): return None
            where = _expand(where)
            if not os.path.isabs(where): return None
            folders.append(where)
        elif len(words) == 1 and not set(words[0]) & set('$`*?[]{}\\') and os.path.isabs(_expand(words[0])) and os.path.isdir(_expand(words[0])):
            folders.append(_expand(words[0]))  # zsh's AUTO_CD: a folder alone is a cd
    return folders


def _into_scratch(dest, folders):
    """A move's destination is, or may be, in a scratch folder: a variable, a wildcard, {a,b}, or a relative path where the folder the
    line runs in cannot be known may lead there."""
    if not dest or set(dest) & set('$`*?[]{}\\'): return True
    p = _expand(dest)
    if os.path.isabs(p): return _in_scratch(p)
    return folders is None or any(_in_scratch(os.path.join(f, p)) for f in folders)


def _move_args(args):
    """(sources, destination) of mv; sources is None when they cannot be told apart (only mv -t folder, from xargs or find)."""
    ops, target, i, done = [], None, 0, False
    while i < len(args):
        a = args[i]
        if done or a == '-' or not a.startswith('-'): ops.append(a)
        elif a == '--': done = True
        elif a.startswith('--'):
            key, has, value = a.partition('=')
            if key in ('--target-directory', '--suffix') and not has: value = args[i + 1] if i + 1 < len(args) else ''; i += 1
            if key == '--target-directory': target = value
        else:
            for j, ch in enumerate(a[1:]):
                if ch in 'tS':
                    value = a[j + 2:]
                    if not value: value = args[i + 1] if i + 1 < len(args) else ''; i += 1
                    if ch == 't': target = value
                    break
        i += 1
    if target is not None: return (ops or None), target
    return (ops[:-1] or None), (ops[-1] if ops else '')
