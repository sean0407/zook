# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load): a command line taken apart the way the shell and the program take it apart,
so the same action written another way reads the same: what is run after settings and launchers, a program's options fixed to their
values, what a variable of the line puts into its words, and the folder each command of the line runs in."""

MARKS = re.compile(r'[<>]\(|<<<|<<|<>|>>\||>>&|>&\||>&|>\||>>|&>>|&>|<&|<|>|&&|\|\||\|&|&\||;;|[;&|()]')  # each mark of a run of them (;> is ; then >); a <( left here is a comment's
ASSIGN = re.compile(r'([A-Za-z_]\w*)(?:\[[^\]]*\])?\+?=(.*)', re.S)  # NAME=value, NAME+=value, NAME[0]=value
_JOINS = [[]]  # with _split's commands: the marks before each one (';', '&&', '|', '(' …)


def _marks(words):
    """_split's words with each run of marks taken apart: where a command ends, and where a redirection starts, written together."""
    return [t for w in words for t in (MARKS.findall(w) if len(w) > 1 and set(w) <= set(';&|()<>') else [w])]


def _known_programs():
    if not _KNOWN: _KNOWN.update(DELETE_COMMANDS, MAIL_COMMANDS, COPY_OUT, CONNECT, SYSTEM_COMMANDS, INSTALLERS, NODE_INSTALLERS, WRAPPERS, SHELLS, INTERPRETERS, UPLOADERS,
                                 LAUNCHERS, LAUNCH_SUBS, {'curl', 'wget', 'git', 'gh', 'security', 'find', 'defaults', 'mv', 'cp', 'ln', 'tee', 'dd', 'truncate', 'cat'})
    return _KNOWN


_KNOWN = set()


def _program(word):
    """The program's name as it is known here: macOS finds RM as rm; zsh runs =rm as rm, and zf_rm (zsh/files) does what rm does."""
    if set(word) & set('$`') or GLUED in word or word.islower() and word[:1] != '=' and 'zf_' not in word or not _own(word): return word
    folder, name = os.path.split(word[1:] if word[:1] == '=' and len(word) > 1 else word)
    low = name.lower()[3:] if name.lower().startswith('zf_') else name.lower()
    return low if not folder else os.path.join(folder, low) if low != name and low in _known_programs() else word


def _own(word):
    """The word is on the shell's own lines, not only in a here-document's text, where - starts a list's item and Security a sentence:
    there only the plain way to write a command is read as one, as before."""
    line = _LINES[-1] if _LINES else ''
    if not re.search(r'(?<!<)<<(?!<)', line): return True
    if _OWN[0] != line: _OWN[:] = [line, set(re.split(r'''[\s;&|()<>'"]+''', shell_lines(line)[0]))]
    return word in _OWN[1]


_OWN = ['', set()]


_TEXT = [False]  # the command being read is only a here-document's text, which no shell of the line runs


def _own_parts(command):
    """The commands on the shell's own lines, when the line holds a here-document's text no shell runs; None when it holds none, or that
    is not sure: then every command is read as the line's own."""
    if '<<' not in command: return None
    fed = []; own, _, unsure = shell_lines(command, fed=fed)
    if fed or unsure or own == command: return None
    held = _PIPED[0], _JOINS[0]
    try: return {tuple(p) for p in _split(_without_inner(own))[0]}
    finally: _PIPED[0], _JOINS[0] = held


def _is_text(part, own):
    """The command is not one of the shell's own (a # comment after one is not on those lines)."""
    if own is None or tuple(part) in own: return False
    return tuple(part[:next((i for i, w in enumerate(part) if w[:1] == '#'), len(part))]) not in own


def _strip(argv):
    """The command itself, after VAR=value, wrappers like env/nohup/xargs and their options, and launchers (npx, uv run, xcrun, trap …).
    sudo is kept: it is a boundary."""
    argv = list(argv)
    while argv:
        word = argv[0]
        if ASSIGN.fullmatch(word) and (len(argv) > 1 or not re.match(r'\w+\[', word)) or word == '-' and len(argv) > 1 and _own('-'): argv.pop(0); continue  # zsh: - command; a[0]=1 alone is asked, as before
        if word == 'coproc' and len(argv) > 2 and re.fullmatch(r'\w+', argv[1]) and argv[2] in ('{', '('): del argv[:2]; continue  # bash: coproc NAME { … }
        if word in SHELL_WORDS: argv.pop(0); continue
        if word == 'repeat' or word == 'function': del argv[:2]; continue  # zsh: repeat N command; function name { … }
        argv[0] = word = _program(word)
        name = os.path.basename(word)
        if name in WRAPPERS:
            argv.pop(0)
            while argv and (argv[0].startswith('-') or (name in ('timeout', 'gtimeout') and re.fullmatch(r'[\d.]+[smhd]?', argv[0]))):
                option = argv.pop(0)
                if name == 'env' and (option.split('=', 1)[0] == '--split-string' or re.fullmatch(r'-[^-]*S.*', option)): return ['$env -S']  # a command line in one word
                valued = WRAPPER_VALUED.get(name, ())
                if argv and _takes_next(option, valued): argv.pop(0)  # -tn 1: the first letter taking a value takes the rest, or the next word
            continue
        launched = _launched(name, argv[1:])
        if launched: argv = launched; continue
        break
    return argv


def _for_all(name, args):
    """npm, pnpm, yarn or bun told to install for every project (-g)."""
    return name in NODE_INSTALLERS and any(a in ('-g', '--global', '--location=global') for a in args)


def _launched(name, args, again=False):
    """What a program that only starts another one runs (LAUNCHERS): its words after that program's own options; None when it starts none."""
    if _TEXT[0] or _for_all(name, args) and not again: return None  # npm exec -g: an install (what it runs: _more_acts)
    key, i = name, 0
    if name in LAUNCH_SUBS:  # uv run, npm exec …: the subcommand first
        while i < len(args) and args[i].startswith('-'): i += 2 if args[i] in LAUNCH_SUBS[name] else 1
        key, i = '%s %s' % (name, args[i] if i < len(args) else ''), i + 1
    if key not in LAUNCHERS: return None
    valued, skip = LAUNCHERS[key]
    if skip == -2: return args[len(args) - args[::-1].index('--'):] if '--' in args else None  # zargs -- names -- command
    if skip < 0: return args[args.index('--') + 1:] if '--' in args else None  # mise exec node@20 -- command
    while i < len(args):
        a = args[i]
        if a in ('-m', '--module') and key == 'uv run': return ['python3', '-m'] + args[i + 1:]
        if a == '--': i += 1; continue
        if a.startswith('-') and a != '-': i += 2 if a in valued else 1; continue
        if not skip: break
        skip -= 1; i += 1
    rest = args[i:]
    if rest and key in PACKAGE_RUNNERS: rest = [re.sub(r'(?<=.)@[\w.^~*-]+$', '', rest[0])] + rest[1:]  # npx rimraf@5
    return ['python3'] + rest if rest and rest[0].endswith('.py') and key.endswith(' run') else rest


# ---- a program's own options
def _curl_words(args):
    """Each option curl is given, as (option, value or None), and each address as ('', address), in order: a short option's value may be
    the rest of its word (-d@file, -sFfile=@x) or the next word."""
    out, i = [], 0
    while i < len(args):
        a = args[i]; i += 1
        if a.startswith('--'):
            key, has, value = a.partition('=')
            if not has and (key in CURL_VALUED or key == '--url'): value = args[i] if i < len(args) else ''; i += 1
            out.append((key, value))
        elif a.startswith('-') and a != '-':
            for k, letter in enumerate(a[1:], 2):
                if letter not in CURL_LETTERS: out.append(('-' + letter, None)); continue
                value = a[k:]
                if not value: value = args[i] if i < len(args) else ''; i += 1
                out.append(('-' + letter, value)); break
        else: out.append(('', a))
    return out


def _curl_addresses(args):
    """Every address curl is given: what is not an option or an option's value, and --url's value. With or without https://."""
    return [v for k, v in _curl_words(args) if k in ('', '--url')]


def _curl_files(words):
    """The files curl's options send: -T FILE, -F name=@FILE or name=<FILE, -d @FILE, -H @FILE, --data-urlencode name@FILE."""
    files = []
    for key, value in words:
        last = (value or '').split('=', 1)[-1]
        if key in ('-T', '--upload-file'): files.append(value)
        elif key in ('-H', '--header') and (value or '').startswith('@'): files.append(value[1:])
        elif key in CURL_SEND and last.startswith('@') or key in ('-F', '--form') and last.startswith('<'): files.append(last[1:].split(';')[0])
        elif key in ('--data-urlencode', '--url-query') and re.match(r'[^=@]*@', value or ''): files.append(value.split('@', 1)[1])
    return [f for f in files if f and f not in ('-', '.')]  # - and .: what comes in on the input


CODE_LETTERS = {'perl': ('eE', 'MmIFDi'), 'ruby': ('e', 'rIFEKx'), 'php': ('rBRE', 'dfcz'), 'node': ('ep', 'r'), 'nodejs': ('ep', 'r')}  # code, and other values


def _letter_values(args, letters, valued):
    """The values of these short options wherever they stand among others (-Bc CODE, -c'CODE', -lne CODE)."""
    out, i = [], 0
    while i < len(args):
        a = args[i]; i += 1
        if not re.match(r'-[^-]', a): continue
        for k, letter in enumerate(a[1:], 2):
            if letter in letters or letter in valued:
                value = a[k:]
                if not value and letter != 'i' and (letter in letters or not ''.join(args[i:i + 1]).startswith('-')): value = args[i] if i < len(args) else ''; i += 1  # perl -i.bak, -F -e: only in the word itself
                if letter in letters: out.append(value)
                break
    return out


def _own_words(name, args):
    """An interpreter's own words: its options, up to the script, module or code it runs. What follows is given to that program
    (x.py -config a.json), and is no option of the interpreter's."""
    python = name.startswith('python'); letters, valued = ('cm', 'WXQ') if python else CODE_LETTERS.get(name, ('e', '')); i = 0
    while i < len(args):
        a = args[i]; i += 1
        if a[:1] != '-' or a == '-': break
        k = next((k for k, letter in enumerate(a[1:], 2) if letter in letters or letter in valued), 0) if a[:2] != '--' else 0
        if k and not a[k:] and a[k - 1] != 'i' and (a[k - 1] in letters or not ''.join(args[i:i + 1]).startswith('-')): i += 1
        if k and python and a[k - 1] in letters: break  # -c, -m: the last of python's own
    return args[:i]


def _inline_code(name, args):
    """The program an interpreter is given on the line itself, all of it, with the modules loaded for it (-ropen-uri, -MHTTP::Tiny);
    None when there is none."""
    if name in ('node', 'nodejs'): args = ['-e' if a in ('-pe', '-ep') else a for a in args]  # -p and -e, then the code
    letters, valued = ('c', 'WXmQ') if name.startswith('python') else CODE_LETTERS.get(name, ('e', ''))
    found = _letter_values(args, letters, valued) + [args[i + 1] for i, a in enumerate(args[:-1]) if a in ('--eval', '--print') or a in INLINE_FLAGS and a[1:] not in letters + valued]
    found += [a.split('=', 1)[1] for a in args if a.startswith(('--eval=', '--print='))] + (args[args.index('eval') + 1:] if name == 'deno' and 'eval' in args else [])
    return '\n'.join(found + [a for a in args if a.startswith(('-r', '-M')) and len(a) > 2]) if found else None


# ---- what a variable of the line puts into a word
def _is_array(name):
    """NAME=( … ) on the line: several words, not followed here."""
    return any(re.search(r'(?<![\w$])%s\+?=\(' % re.escape(name), x) for x in _LINES)


IN_QUOTES = '\ue100'  # stands for the $ of "$NAME" while a line is split


class _Quoted(str):
    """A word with a variable written in quotes: one word, whatever the variable holds."""


def _filled(args, split=True):
    """The words with each variable this line sets to one known value put in; a word that is only that variable, not in quotes, is
    several words when its value is (OPTS='-X POST'; curl $OPTS; split=False: one word, as zsh takes it). A variable not known, or an array, stays as it is written."""
    out = []
    for a in args:
        text, whole = a, split and not isinstance(a, _Quoted) and re.fullmatch(r'\$\w+|\$\{\w+\}', a)
        for _ in range(3):
            names = [n for n in re.findall(r'\$\{?([A-Za-z_]\w*)', text) if n not in TRUSTED_ENV]
            held = {n: set(_values(n) or ()) for n in names}
            if not names or any(len(v) != 1 for v in held.values()) or any(map(_is_array, names)): break
            text = re.sub(r'\$\{(\w+)\}|\$(\w+)', lambda m: next(iter(held.get(m.group(1) or m.group(2), {m.group()}))), text)
        out += text.split() if whole and ' ' in text and text != a else [text]
    return out


def _either(read, args, *more):
    """What the command does with its variables put in, read as bash splits them and, when nothing is found so, as zsh leaves them whole."""
    one, two = _filled(args), _filled(args, False)
    return read(one, *more) or (read(two, *more) if two != one else [])


SAFE_OUTPUT = {'date', 'uname', 'arch', 'sw_vers', 'seq', 'nproc', 'curl', 'wget', 'echo', 'printf'}  # what these print is no file of the user's
FILTERS = {'jq', 'grep', 'sed', 'cut', 'head', 'tail', 'tr', 'awk', 'sort', 'uniq', 'wc'}


def _plain_output(text):
    """What runs inside $( … ) prints nothing read from this Mac: the date, the kind of Mac, a page fetched and filtered."""
    parts = _split(_without_inner(text))[0]; piped = _PIPED[0]
    for n, part in enumerate(parts):
        words, read, _ = _redirects(part); words = _strip(words)
        name = os.path.basename(words[0]) if words else ''
        if name == 'git' and words[1:2] in (['rev-parse'], ['describe'], ['branch']) and len(parts) == 1: continue  # which version: no text of a file
        if name.startswith('python') and n in piped and not CODE_HINTS.search(code := _inline_code(name, words[1:]) or '`') and 'open' not in code: continue
        if not words or read or name not in (FILTERS if n in piped else SAFE_OUTPUT) or any('$' in w or os.path.isfile(_abs(w.lstrip('@'))) for w in words[1:]): return False
    return bool(parts)


def _carries(value, whole):
    """The value sent along holds what another command printed, or a variable this line fills from one, from a file (read), or from
    several words. A variable set elsewhere ($TOKEN, $ID) is not asked: it is how an address is usually written."""
    if _TEXT[0]: return False
    set_by = r'(?<![\w$])%s\+?=|\b(?:read|mapfile|readarray)\b[^;|&\n]*[\s]%s\b'
    names = [n for n in re.findall(r'\$\{?(\w+)', value) if n not in TRUSTED_ENV and n != 'ZOOKSUB' and re.search(set_by % (re.escape(n), re.escape(n)), whole)
             and not (re.fullmatch(r'\$\w+|\$\{\w+\}', value) and not re.search(r'(?<![\w$])%s\+?=' % re.escape(n), whole))]  # curl "$u" for each address read
    printed = '$ZOOKSUB' in value or GLUED in value or '`' in value
    unknown = [n for n in names if _values(n) is None or _is_array(n)]
    if not printed and not unknown: return False
    set_here = all(re.search(r'(?<![\w$])%s=["\']?\$\(' % re.escape(n), whole) for n in unknown)
    inner = _all_inner(whole)
    return not (set_here and inner and all(map(_plain_output, inner)))


# ---- the folder a command of the line runs in, for the card
_AT = []  # the commands being read, outermost line first: {parts, joins, at: which one, and how far the walk has come}


class _Unplaced(str):
    """A relative path in a folder known only when the line runs: said so on the card, never a place that may be wrong."""


def _frame(parts, joins, own=None):
    shell = [p for p in parts if not _is_text(p, own)]  # a cd in a here-document's text moves nothing
    defines = any('()' in j and not _is_text(p, own) for j, p in zip(joins, parts)) or any(p[0] == 'function' for p in shell)  # a cd in a function runs when it is called, if ever
    return {'parts': parts, 'joins': joins, 'at': -1, 'done': 0, 'counted': -1, 'where': None, 'since': None, 'stack': [], 'nest': 0, 'moved': False,
            'unsure': defines and _moves(shell), 'reads': {}, 'own': own}


def _moves(parts):
    return any(w in ('cd', 'pushd', 'chdir', 'popd') for part in parts for w in part[:5])


def _here():
    """The folder the command being read runs in, after the line's cds as the shell follows them ((cd a && b); c); None when not known."""
    where = _CWD[0]
    for f in _AT:
        if f['unsure']: return None
        if f['at'] < 0:  # inside $( … ), read before the line's own commands: which cd came before it is not known here
            if _moves(f['parts']): return None
            continue
        if f['counted'] < 0: f['where'] = f['since'] = where
        for k in range(f['done'], f['at'] + 1):
            for mark in MARKS.findall(f['joins'][k]) if k > f['counted'] and not _is_text(f['parts'][k], f['own']) else ():  # each command's marks counted once
                if mark == '(': f['stack'].append((f['where'], f['since'])); f['since'] = f['where']
                elif mark == ')' and f['stack']: f['where'], f['since'] = f['stack'].pop()
                elif mark in ('&', '&|'):  # what came since the last ; ran in a shell of its own
                    f['where'] = f['since'] = None if f['parts'][k - 1][0] in ('}', 'fi', 'done', 'esac') and _moves(f['parts'][:k]) else f['since']
                elif mark == ';': f['since'] = f['where']
            f['counted'] = max(k, f['counted'])
            if k < f['at']: f['where'] = _walk(f, k)
        f['done'] = f['at']
        where = f['where']
    return where


def _walk(f, k):
    """Where the commands after the k-th one of the line run."""
    raw = _redirects(f['parts'][k])[0]; where = f['where']
    if _is_text(f['parts'][k], f['own']): return where
    for w in raw[:1] + [w for w in raw[1:2] if w in SHELL_WORDS]:
        if w in ('if', 'while', 'until', 'for', 'case', 'select'): f['nest'] += 1
        elif w in ('fi', 'done', 'esac'):
            f['nest'] -= 1
            if f['moved']: where, f['moved'] = None, False  # a cd that may have been skipped
    words = _strip(raw)
    name = words[0] if words else ''
    if name == 'popd' or name == 'eval' and re.search(r'\b(?:cd|pushd|popd|chdir)\b', ' '.join(words)): return None
    if name not in ('cd', 'pushd', 'chdir'): return None if len(words) == 1 and os.path.isabs(_expand(name)) and os.path.isdir(_expand(name)) else where  # zsh's AUTO_CD
    after = f['joins'][k + 1] if k + 1 < len(f['parts']) else ''
    if after[:1] == '|' and after[:2] != '||': return where  # cd x | …: a shell of its own
    rest = _filled([w for w in words[1:] if not re.fullmatch(r'-[LPeq@]+|--', w)])
    to = _expand(rest[0]) if rest else HOME
    if len(rest) > 1 or to[:1] in ('-', '+', '', '~') or set(to) & set('$`*?[]{}\\') or GLUED in to: return None
    if not os.path.isabs(to):
        if where is None or os.environ.get('CDPATH') and not to.startswith('.'): return None
        to = os.path.join(where, to)
    to = os.path.normpath(to)
    skipped = f['joins'][k].strip('()')[:2] in ('&&', '||') and os.path.basename((_strip(f['parts'][k - 1]) or [''])[0]) not in ('cd', 'mkdir', 'pushd')
    stops = after[:2] == '&&' or after[:2] == '||' and f['parts'][k + 1][:1] in (['exit'], ['return'])
    if f['joins'][k].endswith('||') or after[:2] == '||' and not stops: return None  # run only when what is before it failed, or what is after it only when it did
    if not stops and (skipped or not os.path.isdir(to)): return None  # it may stay where it was
    f['moved'] = f['nest'] > 0
    return to


def _placed(paths):
    """The paths as the command being read finds them, after the line's cds: what the card names is what is changed."""
    out = []
    for p in paths:
        home = str(p).startswith('~') and any(re.search(r'(?<![\w$])HOME=', x) for x in _LINES)
        if not _AT or not p or '://' in p or set(p) & set('$`') or os.path.isabs(_expand(p)) and not home: out.append(p); continue
        where = None if home else _here()
        out.append(_Unplaced(p) if where is None else p if where == _CWD[0] else os.path.join(where, _expand(p)))
    return out


# ---- settings that decide what a name runs
_PATH_DIRS = [[]]  # the folders the line puts before the usual ones in PATH, as written
USUAL_BINS = SYSTEM_BINS + ('/opt/homebrew/bin', '/opt/homebrew/sbin', '/usr/local/bin', '/usr/local/sbin')
INSTALL_ASKED = re.compile(r'\s*(?:brew --prefix[\w @./-]*|npm (?:bin|prefix|config get prefix)[ -g]*|go env GOPATH|pyenv root|python3? -m site --user-base)\s*')


def _settings(words, stripped, depth):
    """What NAME=value, export and env set on the line, when it decides what a command runs: a folder put first in PATH is kept for the
    commands after it; one that cannot be known, or a start-up file, an editor or a pager that is not a plain one, is asked."""
    found = []
    lead = words[:len(words) - len(stripped)] if stripped[:1] not in (['export'], ['declare'], ['typeset'], ['local'], ['readonly']) else words
    for name, value in [m.groups() for m in map(ASSIGN.fullmatch, lead) if m]:
        if name == 'PATH':
            before = re.split(r'\$\{?PATH\b\}?', value)[0] if any(m.startswith('PATH=') for m in lead) else ''
            for folder in before.rstrip(':').split(':') if before.strip(':') else []:
                full = os.path.expandvars(_filled([folder], False)[0]); full = _expand(full) or '.'
                if full.rstrip('/') in USUAL_BINS: continue
                if '$ZOOKSUB' in value and all(INSTALL_ASKED.fullmatch(x) for x in _all_inner(_LINES[-1])): continue
                if set(full) & set('$`') or GLUED in full: found.append(_hit('unclear', '（PATH 改到看不出來的資料夾，執行的可能是別的程式）'))
                else: _PATH_DIRS[0] = _PATH_DIRS[0] + [(folder, full)]
        elif name in RUN_BY_NAME or name == 'ENV' and os.path.basename((stripped or [''])[0]) in SHELLS:
            first = os.path.basename((value.split() or [''])[0])
            if first == 'ssh' and not re.search(r'(?i)(?:Proxy|Local)Command', value): continue  # GIT_SSH_COMMAND='ssh -i key'
            inside = command_boundaries(value, depth + 1) if value.strip() else []
            if name in ('PS4', 'PROMPT_COMMAND') or inside: found += inside
            elif name == 'NODE_OPTIONS':
                if re.search(r'--(?:require|import|loader|experimental-loader)\b|-r\b', value): found.append(_hit('unclear', '（NODE_OPTIONS 會先載入其他程式）'))
            elif first and first not in PLAIN_VIEWERS or set(value) & set(';|&$`') or name in ('BASH_ENV', 'ZDOTDIR', 'DYLD_INSERT_LIBRARIES'):
                found.append(_hit('unclear', '（%s 會讓這個指令執行其他程式）' % name))
    return found


def _shadowed(stripped, depth):
    """The file a name really runs when this line put a folder first in PATH: read as a script there; asked when the line writes in it."""
    name = stripped[0] if stripped else ''
    if not name or '/' in name or not _PATH_DIRS[0] or name in SHELL_BUILTINS: return []
    for raw, folder in _PATH_DIRS[0]:
        for place in (_resolved(folder) or [folder]):
            if os.path.isfile(os.path.join(_abs(place), name)): return _script_file('', os.path.join(_abs(place), name), [], '', depth)
        key = ('writes', raw, tuple(_LINES))  # once a line: linear
        if key not in _FOLDERS[0]: _FOLDERS[0][key] = _writes(raw.rstrip('/') + '/')
        if _FOLDERS[0][key]: return [_hit('unclear', '（要執行的程式在這一行才寫好）')]
    return []


GLOB_CODE = re.compile(r"""[*?\]]\([^()\n]{0,40}?(?:e[:'"{\[<]|\+[A-Za-z_])""")  # zsh: *(e:'command':), *(+function): run for each name


def _glob_runs(command):
    """A file name pattern of the line, outside quotes, that runs a command for each name (zsh)."""
    if '<<' in command and GLOB_CODE.search(command): command = shell_lines(command)[0]
    found = list(GLOB_CODE.finditer(command))
    quoted = _quote_map(command) if found else []
    return any(not quoted[m.start()] for m in found)


def _launch_files(words, stripped):
    """A key file given to a launcher or wrapper itself, before the command it starts (uv run --env-file .env …)."""
    lead = words[:len(words) - len(stripped)] if stripped else []
    named = [w.split('=', 1)[-1] if w.startswith('--') else w for w in lead if not ASSIGN.fullmatch(w)]
    keys = [x for w in named if '/' in w or w.startswith(('.', '~')) for x in [_secret_any(w, False)] if x]
    return [_hit('secret', '讀取 ' + _names(keys))] if keys else []
