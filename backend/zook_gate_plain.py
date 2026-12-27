# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load): the words of an approval card for a CLI's own command (#234): what a variable set on the same line holds, Zook's
own folders and the Mac's temporary folder by name, and what a command does in the activity list's plain words. Only words: nothing
here decides what is asked."""
import os, re

MADE_TEMP = '\x01temp'  # a variable that holds what mktemp made on the same line


QUOTED = re.compile(r'\'[^\']*\'|"(?:[^"\\]|\\.)*"')


def _unquoted(command):
    """(the line with the text inside quotes left out, the script of sh -c '…' when the whole line is just that). A value right after
    NAME= keeps its quotes; a double-quoted word keeps only its $NAME uses; other quoted text (echo "D=/x", here-strings) is data."""
    out, scripts, pos = [], [], 0
    for m in QUOTED.finditer(command):
        before, word = ('_' if pos else '') + command[pos:m.start()], m.group(0)  # since the quote before it: a line of many quotes stays quick
        if re.search(r'(?:^|\s)-[A-Za-z]*c\s*$', before):
            inner = word[1:-1]
            scripts.append(re.sub(r'\\([$"`\\])', r'\1', inner) if word[0] == '"' else inner); keep = ' _ '
        elif before.endswith('='): keep = word
        elif word[0] == '"': keep = '"%s"' % ' '.join(re.findall(r'\$\{?[A-Za-z_]\w*\}?', word))
        else:
            if '$' in word: return command, None  # a $ written inside single quotes is a $, not a variable: nothing is guessed
            keep = '_'
        out.append(command[pos:m.start()] + keep); pos = m.end()
    out.append(command[pos:])
    return ''.join(out), scripts


def _runs_a_dot(command):
    held = _PIPED[0], _JOINS[0]
    try: return any(_strip(_redirects(p)[0])[:1] == ['.'] for p in _split(_without_inner(command))[0])
    finally: _PIPED[0], _JOINS[0] = held


def line_vars(command, depth=0):
    """The variables a command line plainly sets to something readable, for the card's words only: a statement of its own NAME=value
    (also after export/local …), a value made of other such variables, or $(mktemp …). Nothing is known when the line could set it
    otherwise or only sometimes (if, for, read, ||, && before it, a here-document, braces, a subshell), when it is used before it is set,
    when the name appears as a bare word, when it is set twice to different things, or when a relative value meets a cd: then the
    card says a variable decides. A line that is only sh -c '…' is read through its script; with anything else around it, nothing is known."""
    text, scripts = _unquoted(command)
    if scripts is None: return {}
    text = re.split(r'<<(?!<)', text)[0]  # what follows a here-document marker (outside quotes) may be its text, not commands
    if scripts:
        wrapper = re.sub(r'(?:^|(?<=\s))(?:/\S*/)?(?:sh|bash|zsh|dash|ksh)\s+-[A-Za-z]*c\s+_', '', text, count=1).strip()
        return line_vars(scripts[0], depth + 1) if len(scripts) == 1 and not wrapper and depth < 3 else {}
    rest = re.sub(r'\$\(\s*mktemp\b[^()`]*\)|\$\{[A-Za-z_]\w*\}', '', text)
    if re.search(r'\b(?:if|then|else|elif|fi|for|while|until|do|done|case|esac|select|function|coproc|read|unset|mapfile|readarray|getopts|eval|source|let)\b|\|\||[(){}`]|&&\s*(?:export\s+|local\s+)?[A-Za-z_]\w*=', rest):
        return {}
    if re.search(r'(?:^|[;&|\n])[ \t]*\.[ \t]', rest): return {}  # . FILE is source FILE
    if re.search(r'\.\s', command) and _runs_a_dot(re.split(r'<<(?!<)', command)[0]): return {}  # command . FILE, \\. FILE, >x . FILE
    moves = re.search(r'(?:^|[\s;&|])(?:cd|pushd|popd|chdir)\b', rest)
    found, at = {}, {}
    for m in re.finditer(r'(?:^|[;\n]|&&)\s*(?:(?:export|readonly)\s+)?([A-Za-z_]\w*)=(\$\(\s*mktemp\b[^()`]*\)|"\$\(\s*mktemp\b[^()`"]*\)"|"[^"`]*"|\'[^\']*\'|[^\s;&|()`"\']*)(?=\s*(?:;|&&|\n|$))', text):
        name, value = m.group(1), m.group(2)
        if re.match(r'"?\$\(\s*mktemp\b', value): value = MADE_TEMP if re.fullmatch(r'"?\$\(\s*mktemp(?:\s+-[dq]+)*\s+-[dq]*d[dq]*(?:\s+-[dq]+)*\s*\)"?', value) else None  # only a folder in the Mac's own temporary place
        elif value[:1] in '"\'' and len(value) >= 2:
            if value[0] == "'" and '$' in value: value = None  # a literal $: shown as a variable, never expanded later
            else: value = value[1:-1]
            if value and value.startswith('~'): value = None  # ~ in quotes is a folder named ~, not home
        if value is not None and ('$(' in value or '`' in value): value = None
        if value is not None and moves and value != MADE_TEMP and not value.startswith(('/', '~', '$HOME', '${HOME}', '$TMPDIR', '${TMPDIR}')): value = None  # relative, after a cd
        found[name] = value if found.get(name, value) == value else None
        at.setdefault(name, []).append((m.start(1), m.end()))
    for name in list(found):
        used = [u.start() for u in re.finditer(r'\$(?:\{%s\}|%s(?!\w))' % (name, name), text)]
        bare = [b.start() for b in re.finditer(r'(?<![\w$])%s(?!\w)' % name, text) if not (b.start() > 0 and text[b.start() - 1] == '{' and text[b.start() - 2:b.start()] == '${')]
        if (used and min(used) < at[name][0][0]) or any(not any(a <= b < e for a, e in at[name]) for b in bare): found[name] = None
    return found


def mid(text, most=90):
    """Long text with its middle left out, so the start and the file name both stay."""
    text = str(text)
    return text if len(text) <= most else text[:most // 2 - 1] + '…' + text[-(most - most // 2):]


ATTACHED_ID = re.compile(r'^[0-9A-Za-z]{8}-(?=.)')


def place(full, temp, data, scratch_part, own=''):
    """Zook's own folders (and, with temp, the Mac's temporary folder) in words: never the path inside Zook's data or /var/folders."""
    for one in (full,):  # already where it really is (zook_gate._where): never named by a link on the way
        base = next((d for d in dict.fromkeys((data, os.path.realpath(data) if data else '')) if d and under_plain(one, d)), '')
        if base:
            rest = [p for p in os.path.relpath(one, base).split(os.sep) if p and p != '.']
            if rest[:1] == ['workspaces'] and len(rest) >= 2 and rest[1] != own: return ''  # another Bot's (or not known whose): its full path
            if rest[:1] == ['workspaces'] and len(rest) > 2:
                inside = rest[2:]
                if inside[0] == '.zook-scratch': return 'Bot 的暫存資料夾' + ('裡的 %s' % '/'.join(inside[1:]) if inside[1:] else '')
                if inside[:2] == ['attachments', 'group-files'] and inside[2:]: return '群組共用檔案「%s」' % '/'.join(inside[2:])
                if inside[0] == 'attachments' and inside[1:]: return '你上傳的附件「%s」' % ATTACHED_ID.sub('', '/'.join(inside[1:]))
                return 'Bot 工作資料夾裡的 %s' % '/'.join(inside)
            if rest[:1] == ['workspaces'] and len(rest) == 2: return 'Bot 工作資料夾'
            return 'Zook 的資料' + ('「%s」' % '/'.join(rest) if rest else '')
        if scratch_part.search(one) and own and '/workspaces/%s/.zook-scratch' % own in one:
            inside = one.split('/.zook-scratch', 1)[1].strip('/')
            return 'Bot 的暫存資料夾' + ('裡的 %s' % inside if inside else '')
        m = temp and re.match(r'^(?:/private)?/var/folders/[^/]+/[^/]+/T(?:/(.*))?$', one)
        if m: return '系統暫存資料夾' + ('裡的 %s' % m.group(1) if m.group(1) else '')
        if temp and (one == '/private/tmp' or one.startswith('/private/tmp/')): return one[len('/private'):]
    return ''


def under_plain(path, folder):
    folder = folder.rstrip('/')
    return bool(folder) and (path == folder or path.startswith(folder + '/'))


def resolve(text, known, expand, depth=0):
    """The text with $NAME and ${NAME} put in from the variables of this line (and $HOME, $TMPDIR, ~); None when one is not known."""
    def put(m):  # the line's own values first: HOME or TMPDIR set on the line wins over the environment's
        name = m.group(1) or m.group(2)
        if name not in known and name in ('HOME', 'TMPDIR'): return m.group(0)  # the environment's: expanded once, at the end
        value = known.get(name)
        if value is None or depth > 5: raise KeyError
        value = resolve(value, known, expand, depth + 1) if '$' in value else value
        if value is None: raise KeyError
        return value
    try: out = re.sub(r'\$\{([A-Za-z_]\w*)\}|\$([A-Za-z_]\w*)', put, text)
    except KeyError: return None
    if depth: return out
    out = expand(out)
    if '$' in out or '`' in out: return None
    out = out.replace('\0', '$')
    if MADE_TEMP in out[1:]: return None  # a made folder in the middle of a path: not a place
    return out


_WORDS = {}  # actwords.py, loaded once


def plain_steps(command, gate, here):
    """What a command does, in the activity list's plain words (actwords.py: fixed words, a file's own name, the kind of program; never
    the command or code). Loaded from Zook's backend next to this file; [] when it is not there."""
    if 'describe' not in _WORDS:
        _WORDS['describe'] = None
        try:
            space = {'gate_module': lambda: gate, '__name__': 'zook_gate_actwords'}
            with open(os.path.join(here, 'zook', 'actwords.py'), encoding='utf-8') as f: exec(compile(f.read(), 'actwords.py', 'exec'), space)
            _WORDS['describe'] = space
        except Exception: pass
    space = _WORDS['describe']
    if not space: return []
    try: steps, _ = space['_describe'](space['shell_inner'](command))
    except Exception: return []
    return [x for x in dict.fromkeys(steps) if x not in (space['OTHER'], space['UNREADABLE'])]


_PLAIN = [True]  # False only while decide() measures a card as before #234
_VARS = [{}]  # the variables of the command line being read (line_vars), for the card's words only


def _resolve(text):
    return resolve(text, _VARS[0], _expand)


def _place(full, temp=False):
    own = os.environ.get('ZOOK_SCRATCH', '')  # <data>/workspaces/<this Bot>/.zook-scratch: only this Bot's own folders are named
    return place(full, temp, os.environ.get('ZOOK_DATA_DIR', ''), SCRATCH_PART, os.path.basename(os.path.dirname(own)) if own.endswith('/.zook-scratch') else '')


def _plain_steps(command):
    return plain_steps(command, type('Gate', (), {k: staticmethod(v) if callable(v) else v for k, v in globals().items() if not k.startswith('__')}), HERE)


def _unclear_title(command, found=()):
    """The one line for a command whose every effect cannot be read from it: what it does and which files, in plain words (#234),
    never 「無法判讀」. Why it is asked is said by the card itself; a # that may be a pattern's letter is said too (#491)."""
    steps = _plain_steps(command)
    shown = '、'.join(steps[:3]) + ('等 %d 個步驟' % len(steps) if len(steps) > 3 else '')
    return ('%s：%s' % (LABELS['unclear'], _short(shown, 150)) if steps else '%s（Zook 看不出它會做什麼）' % LABELS['unclear']) + _glob_why(found)


def _glob_why(found):
    """（括號裡的 # …無法確定） when the glob reading's reason is among the hits, for the card's one line (#491); else ''."""
    return '（%s）' % GLOB_WHY if any(GLOB_WHY in t for _, t in found) else ''


def _marked(text):
    """The text holds the mark for what $( … ) prints (GLUED), not a file named like it: such a name is on the line as it is typed."""
    return GLUED in text and bool(_LINES) and ('$ZOOKSUB' in text or next(x for x in text.split('/') if GLUED in x).strip(' "\'') not in _LINES[0])


class _Found(str):
    """A path the disk gave (a link followed, a wildcard's match, a folder's list): its $, ` or ~ is a letter of the name, never read again."""


def _found(path):
    return _Found(path) if set(path) & set('$`~\'"') or path != path.strip() or path[:1] == '@' else path


class _Guessed(str):
    """A folder a cd may lead to whose own $ or ~ is in quotes, or a path (said) in it: looked at, never named on the card as where it is."""
    said = ''


IN_KEYS = '資料夾要執行時才知道，可能是放金鑰的資料夾'  # git add x: which of its words are files is not told


def _in_folder(folder, path):
    if not isinstance(folder, _Guessed): return os.path.join(folder, path)
    out = _Guessed(os.path.join(folder, path)); out.said = path; return out


def _unfilled(path, as_is):
    """_abs of a file tool's path; one with a $ or ` is also put in as_is, under it: the place no shell has read (~ alone is the home folder)."""
    full = _abs(path)
    if set(path) & set('$`') and '://' not in path and not isinstance(path, _Found): as_is[full] = _Found(os.path.join(_CWD[0], os.path.expanduser(path) if path[:1] == '~' else path))
    return full


def _where_plain(path):
    """Where a file is, whole, in plain words (#234): a variable set on the same line is shown as what it holds, one set elsewhere says
    so; this Bot's own folders and the Mac's temporary folder are named, not spelled out; a linked folder on the way is followed."""
    if _marked(str(path or '')):  # a name finished by what $( … ) prints: never the mark standing for it
        head = str(path).strip('"\'').split(GLUED)[0].rpartition('/')[0]
        return ('「%s/」底下' % mid(head, 60) if head and not set(head) & set('$`') else '') + '指令執行時才知道的位置'
    if isinstance(path, _Unplaced) and path[:5] == '$PWD/' and not (_as_named() and path[5:] in _at()[0]['parts'][_at()[1]]): return IN_KEYS  # chmod 755 a: not each of its words is a file
    if isinstance(path, _Unplaced): return '「%s」（資料夾要執行時才知道）' % mid(str(path).replace('$PWD/', '', 1).strip('"\''), 60)
    if isinstance(path, _Guessed) and path.said: return IN_KEYS if _GUESS[0] else '「%s」（資料夾要執行時才知道）' % mid(path.said, 60)
    if isinstance(path, _Found): return _place_said(path)
    if path and (said := _by_letters(path)): return said
    text = str(path or '').strip('"\'').replace('\\$', '$')  # \$ inside sh -c "…" is a $ once the inner shell reads it
    if '$' in text or '`' in text:
        known = None if '$ZOOKSUB' in text else _resolve(text)  # what $( … ) prints is not known here
        if known is None:
            tail = text.rstrip('/').split('/')[-1]
            return '「%s」（位置由指令裡的變數決定）' % mid(tail, 60) if '/' in text and tail and not set(tail) & set('$`{}()') else '指令裡變數指到的位置'
        if known.startswith(MADE_TEMP):
            rest = known[len(MADE_TEMP):].strip('/')
            return '暫存資料夾裡的 %s' % rest if rest else '暫存資料夾'
        text = known
    if text.lower().startswith('file://'): text = _file_url(text)
    elif '://' in text: return _host(text) or '網址'
    return _place_said(_abs(text))


AS_NAMED = {'rm', 'mv', 'cp', 'cat', 'echo', 'printf', 'tee', 'touch', 'mkdir', 'rmdir', 'ln', 'trash', 'unlink'}  # they take a name as it is; ssh, npm or a program may read ~ themselves


def _as_named(*also):
    f, n = _at(); return bool(f) and (_redirects(f['parts'][n])[0] or ['echo'])[0] in AS_NAMED | set(also)


def _by_letters(path):
    """The place of a word that is a name letter by letter ('$A/b', '~/a'), or that it is known only when the line runs; None for any other word."""
    f, n = _at(); named = _as_named('cd', 'pushd') if isinstance(path, _Single) else _as_named()
    if f and isinstance(path, _Tilde) and _is_text(f['parts'][n], f['own']): return None  # a program's text: it may read ~ itself
    if not isinstance(path, _Tilde) and not (isinstance(path, _Single) and (named or _as_named('curl'))): return None  # awk '{print $1}' a: not each word is a file
    if not named or isinstance(path, _Tilde) and (not isinstance(path, _Literal) and set(path) & set('$`')): where = None
    else: where = _CWD[0] if os.path.isabs(path) else None if _elsewhere(_AT[-1]) else _here()
    return _place_said(os.path.join(where, str(path))) if where else '「%s」（資料夾要執行時才知道）' % mid(path, 60)


def _place_said(full):
    full = os.path.normpath(full)
    full = os.path.join(os.path.realpath(os.path.dirname(full)), os.path.basename(full)) if os.path.basename(full) else full
    home = next((h for h in (HOME, os.path.realpath(HOME)) if full == h or full.startswith(h + os.sep)), '')
    if home and full == home: return '家目錄'
    if home and any(under_plain(home, x) for d in _accounts_folder() for x in (d, os.path.realpath(d))) and any(under_plain(HOME + full[len(home):], d) for d in SECRET_DIRS if not d.endswith('/Keychains')):
        return '~' + full[len(home):]  # an extra Antigravity account's home (#442): ~/.ssh as the command says it; its own keychain and sign-in are Zook's data
    return _place(full) or ('~' + full[len(home):] if home else _place(full, temp=True) or full)  # never cut short: the card shows the whole target


def _two_readings(tool, data, home, first):
    """Why a call is refused whose reading in plain words and the one in main's words differ: a file changed between them only when the same
    reading differs from itself too; otherwise where it goes is known only when it runs ($( … ) in a path), and that is said."""
    held, _SEEN[0] = _SEEN[0], {} if _SEEN[0] is not None else None  # looked at again, not remembered
    try: again = boundaries(tool, data, home)
    finally: _SEEN[0] = held
    if [k for k, _ in again] != [k for k, _ in first]: return '檔案在檢查時變動了，請再試一次。'
    text = data.get('command') if isinstance(data, dict) else ''
    if isinstance(text, str) and set(text) & set('$`'): return '這一步會動到的位置要執行時才知道，Zook 看不出會動到哪裡，所以擋下了。請改成直接寫出完整的位置，不要用變數或 $( … )。'
    return 'Zook 看不準這一步會動到哪裡，所以擋下了。請分成幾個簡單的指令，並寫出完整的位置。'
