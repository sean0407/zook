#!/usr/bin/env python3
"""The shared 「先問」 gate for a CLI's own tools (Claude's PreToolUse hook; cursor_guard.py uses it for Cursor).

A Bot whose CLI has the whole Mac works without asking, except at the safety boundaries the user named:
  delete   deleting files (rm, trash, find -delete, moving to the Trash or into a Bot's scratch folder, a Write or Edit that empties
           a file), anywhere. A Bot's own scratch files are deleted with Zook's zook_clean_scratch tool instead (scratch.py, queue #261)
  send     sending something out (mail, posting with curl/wget, scp/rsync/ssh to another machine, git push, gh create/merge/comment)
  secret   keys, passwords and accounts (~/.ssh, ~/.aws, ~/.config/gh, .env, the Keychain, the security command), reading too,
           and searching a folder that holds them
  install  installing software;  system  changing system settings (sudo, defaults write, launchctl, …)
  guard    changing Zook's own safety checks: the app itself, and the hooks and settings Zook writes for a CLI
  unclear  a command that cannot be read reliably (a variable as the command, broken quoting, inline code that may do any of the above)
Every boundary in one tool call is listed on one approval card, one line each; the card holds what is done and where, never the
command itself (it may hold a password). The answer comes from Zook through the reply's worker address and token
(ZOOK_WORKER_URL, ZOOK_WORKER_FILE). Anything else is let through. Anything unexpected (no address, no answer, an error, a
timeout) is a refusal.

This is a careful reading of what the CLI asked for, not a sandbox: a program written to a file and run later is not read.
"""
import glob, hmac, json, math, os, re, shlex, shutil, signal, stat, sys, time, urllib.error, urllib.parse, urllib.request

MAX_INPUT = 4 * 1024 * 1024
HOME = os.path.expanduser('~')
HERE = os.path.dirname(os.path.realpath(__file__))
LABELS = {'split': '一次做了好幾次傳送', 'delete': '刪除檔案', 'send': '對外送出', 'secret': '動到金鑰或密碼', 'install': '安裝軟體', 'system': '改系統設定',
          'guard': '改動 Zook 的安全檢查', 'unclear': '執行一段指令'}
KINDS = tuple(LABELS)
MAX_ACTIONS = 10   # what one card shows in full; more than this, or a line too long to show whole, is refused: the Bot does them one at a time
MAX_TITLE = 200

# ---- what counts as a boundary: the lists of programs, options and paths (zook_gate_words.py, next to this file)
def _load(name):
    """A part of this check kept in its own file next to this one, read into this same namespace (as server.py does for Zook)."""
    path, held = os.path.join(HERE, name), globals().get('_PARTS')  # _PARTS: the text itself, already checked (gate.py, grok_gate_file)
    if held is None:
        with open(path, encoding='utf-8') as f: text = f.read()
    else: text = held[name]
    exec(compile(text, path, 'exec'), globals())


_load('zook_gate_words.py')
_load('zook_gate_plain.py')  # the card's plain words (#234): only words, nothing here decides what is asked


_load('zook_gate_scratch.py')  # a Bot's own scratch folder: moving a file there is a delete (queue #261)


_HELD = [False]  # a reply held to folders: $HOME_DIR/a is outside them, as if it began with $HOME (outside_roots)


def _expand(path):
    if isinstance(path, _Found): return path
    path = str(path or '').strip().strip('"\'')
    if path.startswith('@'): path = path[1:]  # curl's @file
    if path.startswith('~'): path = os.path.expanduser(path)
    end = '' if _HELD[0] else '(?![A-Za-z0-9_])'  # not the start of $HOME_DIR: another variable
    path = re.sub(r'\$(?:\{HOME\}|HOME%s)' % end, lambda m: HOME, path)
    tmp = os.environ.get('TMPDIR', '')
    if tmp: path = re.sub(r'\$(?:\{TMPDIR\}|TMPDIR%s)' % end, lambda m: tmp.rstrip('/'), path)
    return path


_CWD = [os.getcwd()]
_BEFORE = [False]  # read a quoted $ or ~ (a cd's folder, a name), HOME= and an address as before: only to measure whether one card holds the line (_verdict)
_PIPED = [set()]
HEREDOC = r'''(?<!<)<<(?!<)-?[ \t]*(?:'([^'\n]+)'|"([^"\n]+)"|\\?([^\s;&|<>()'"]+))'''  # <<EOF, <<-'END-TEXT': its marker word
GLUED, TARS = '_glued_', ('tar', 'gtar', 'gnutar', 'bsdtar')  # GLUED: where $( … ) was, inside a word
_LINES = []  # the command line being read, and the ones around it (bash -c, $( … ), <( … )): a cd in any of them leads what follows


def _abs(path):
    p = _expand(path)
    return p if os.path.isabs(p) else type(p)(os.path.join(_CWD[0], p))


def _under(path, folders):
    real = _real(_abs(path)) if path else ''
    low = real.lower()
    return any(low == f.lower() or low.startswith(f.lower().rstrip('/') + '/') for f in {x for g in folders for x in (g, _real(g))})


def _holds_secrets(path):
    """The folder is, or holds, a folder of keys or a sign-in: a search from it reads them."""
    real = _real(_abs(path)).rstrip('/') or '/'
    return any(s == real or s.startswith(real.rstrip('/') + '/') for d in SECRET_DIRS + CREDENTIALS + _accounts_folder() for s in {d, os.path.realpath(d)})


def _accounts_folder():
    data = os.environ.get('ZOOK_DATA_DIR', '')
    return [os.path.join(data, 'accounts')] if data else []


def _secret_path(path):
    if not isinstance(path, str) or not path.strip(): return False
    if (os.path.normpath(_abs(path)) + os.sep).startswith(os.path.join(HOME, '.grok', 'bin') + os.sep): return False  # the program itself, not its sign-in
    return _under(path, SECRET_DIRS + CREDENTIALS + _accounts_folder()) or secret_name(path) or _secret_new(path) or isinstance(path, _Single) and _secret_path(_Found(_abs_single(path)))  # ~/.s?h/id_* (#439), /System/Volumes/Data/Users/… (#441)


ATTACHED = re.compile(r'^[0-9A-Za-z]{8}-(.+)$')  # an attachment is kept as 「8 characters of its id」-「the name it was uploaded with」


def _uploaded_names(path):
    """The list Zook keeps next to a Bot's attachments folder (.zook-uploads.json): each attachment's name as the user uploaded it.
    Read only when it is a plain file of its own: never through a link, never a pipe that could keep the check waiting."""
    parts = os.path.normpath(path).split(os.sep)
    if 'attachments' not in parts: return {}
    base = os.sep.join(parts[:len(parts) - 1 - parts[::-1].index('attachments')]) or os.sep
    try:
        fd = os.open(os.path.join(base, '.zook-uploads.json'), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1: return {}
            found = json.loads(f.read(1 << 20))
    except (OSError, ValueError): return {}
    return {str(k): str(v) for k, v in found.items()} if isinstance(found, dict) else {}


def secret_name(path, original=None):
    """Whether a file is a key, password or sign-in by its name: the name asked for, the name of what it really is (after links), and
    an attachment's name as the user uploaded it. The one judgement for the CLIs' tools and Zook's own file tools (runtime.py)."""
    names = [os.path.basename(_expand(path).rstrip('/'))]
    try: full = _real(_abs(path)); names.append(os.path.basename(full))
    except (OSError, ValueError): full = ''
    if original: names.append(os.path.basename(str(original)))
    if 'attachments' in os.path.normpath(_abs(path)).split(os.sep) + full.split(os.sep):
        names += [m.group(1) for m in map(ATTACHED.match, list(names)) if m]
        for one in {_abs(path), full}:
            names.append(_uploaded_names(one).get(os.path.basename(one), ''))  # the name the user uploaded it with (Zook keeps a list)
        names += ['.' + n for n in list(names) if n and not n.startswith('.')]  # a name whose leading dot an upload dropped (.env kept as env)
    return any(CREDENTIAL_NAMES.match(n) for n in names if n)


def _system_path(path):
    if not isinstance(path, str) or not path.strip(): return False
    p = _abs(path)
    return _under(p, SYSTEM_DIRS) and not _under(p, TEMP_DIRS) or _startup_file(p)  # ~/.zshrc, a git hook: run by itself (#436)


def _app_folders():
    """Zook itself: the backend these checks run from (and the whole app when it is one), and Zook's data outside the Bots' workspaces."""
    found = [HERE]
    parts = HERE.split(os.sep)
    for i in range(len(parts), 0, -1):
        if parts[i - 1].endswith('.app'): found.append(os.sep.join(parts[:i])); break
    return found


def _guard_path(path):
    """Writing or deleting here changes what checks the Bot: Zook's app, Zook's data, or a CLI's hooks and settings."""
    if not isinstance(path, str) or not path.strip(): return False
    real = _real(_abs(path))
    parts = [p.lower() for p in real.split(os.sep)]
    if re.search(r'/\.cursor/projects/[^/]+/agent-tools(/|$)', '/'.join(parts)): return False  # Cursor's own long tool results, not settings
    if os.path.basename(real) == '.claude.json' or set(parts) & CLI_FOLDERS: return True
    if _under(real, _app_folders()): return True
    data = os.environ.get('ZOOK_DATA_DIR', '')
    if data and _under(real, [data]):
        rest = os.path.relpath(real, os.path.realpath(data)).split(os.sep)
        return not (rest[0] == 'workspaces' and len(rest) > 2)  # a Bot's own files are its work; the rest is Zook's
    return False


def _short(text, most=60):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= most else text[:most - 1] + '…'


def _where(path):
    """Where a file is, whole, for the card: in plain words (zook_gate_plain.py, #234); while decide() measures a card as before #234,
    the words of before."""
    if _REMOTE[0]: return _far_name(path)  # on the other computer (ssh host <<EOF)
    return _where_plain(path) if _PLAIN[0] else _where_before(path)


def _where_before(path):
    """Where a file is, whole, so two files of the same name are told apart: ~/… inside the home folder. A web address: its site only."""
    if isinstance(path, _Unplaced): return _where_before(str(path)) + '?'  # told apart from a place that is known, as the card's words do
    if '$' in str(path) or '`' in str(path): return '「%s」指向的位置' % _short(str(path).strip('"\'').replace('$ZOOKSUB', '$( … )'), 40)  # a variable: where it points is not known here
    if str(path).lower().startswith('file://'): path = _file_url(str(path))
    elif '://' in str(path): return _host(path) or '網址'
    full = os.path.normpath(_abs(path))
    if full == HOME: return '家目錄'
    return '~' + full[len(HOME):] if full.startswith(HOME + os.sep) else full


def _names(paths):
    if not _PLAIN[0] or _REMOTE[0]: return '、'.join(dict.fromkeys(_where(p) for p in paths if p))
    return '、'.join(said for _, said in dict.fromkeys((p, _where(p)) for p in paths if p))  # one line per file named, even when two read alike, and one for each place the same letters mean ('$F' and "$F")


def _word(text):
    """A plain name (a subcommand, a package, a remote) for a card; anything else is left out."""
    return text if isinstance(text, str) and re.fullmatch(r'[\w@.+/=-]{1,60}', text) and ':' not in text and not text.startswith('-') else ''


def _host(arg):
    """Where a URL or host:path goes: the host only (a password in the URL is never kept)."""
    arg = str(arg or '')
    if '://' in arg:
        try: site = urllib.parse.urlsplit(arg)
        except ValueError: return ''
        doubt = not _BEFORE[0] and (site.netloc.count('@') > 1 or re.search(r'[\\\s]', site.netloc) or '@' in arg.split('://', 1)[1].split('/')[0] and '@' not in site.netloc)  # programs read these in different ways
        return '' if doubt else site.hostname or ''
    if arg.startswith('-'): return ''
    web = re.match(r'^(?:[^@/\s]+@)?([\w-]+(?:\.[\w-]+)+)(?::\d+)?/', arg)  # example.com/a/b: the site only, never the path
    if web: return web.group(1)
    m = re.match(r'^(?:[^@/\s]+@)?([\w.-]+)(?::|$)', arg)
    return m.group(1) if m else ''


def _file_url(arg):
    try: return urllib.parse.unquote(urllib.parse.urlsplit(arg).path) or '/'
    except ValueError: return arg


def _curl_addresses(args):
    """Every address curl is given: what is not an option or an option's value, and --url's value. With or without https://."""
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a in ('--url',): out += args[i + 1:i + 2]; i += 2; continue
        if a.startswith('--url='): out.append(a.split('=', 1)[1]); i += 1; continue
        if a.startswith('-') and a != '-':
            i += 2 if a in CURL_VALUED or (re.fullmatch(r'-[a-zA-Z]*[dFTHouAeXbcwxmrECUzDY]', a) and not a.startswith('--')) else 1
            continue
        out.append(a); i += 1
    return out


def _url_hosts(args):
    """The sites a curl or wget command talks to: from its addresses only, never from a header or a value. What a card is measured by (_sites)."""
    hosts = [_host(a) for a in args if '://' in a or re.fullmatch(r'[\w-]+(\.[\w-]+)+(:\d+)?(/\S*)?', a)]
    return '、'.join(dict.fromkeys(h for h in hosts if h))


def _hit(kind, what):
    return (kind, ('%s %s' % (LABELS[kind] if _PLAIN[0] or kind != 'unclear' else '執行無法判讀的指令', what)).strip())


# ---- reading a shell command
def _opens(text, at=0, quote=''):
    """(where each $( … ), <( … ), >( … ) (process substitution) or zsh's =( … ) starts, whether it is inside quotes read for sure: no
    backslash, $( … ), $'…', backtick, comment or second line; the quote it seems in ('…': a shell -c reads it, not this line)).
    at, quote: read on from there, inside that quote; from the start all the same when the quotes are read for sure."""
    sure = not set(text) & set('\n`') and '$(' not in text and "$'" not in text and not re.search(r'\\(?:[\'"\\]|$)', text)  # a # comment: what follows it never runs
    if sure: at, quote = 0, ''
    for j in range(at, len(text) - 1):
        c = text[j]
        if sure and not quote and c == '#' and text[j - 1:j] in ('', ' ', '\t', ';', '&', '|', '('): return  # a comment, read for sure
        if c in '\'"' and quote in ('', c) and (quote == "'" or text[j - 1:j] != '\\'): quote = '' if quote else c
        elif text[j + 1] == '(' and (c in '$<>' or c == '=' and text[j - 1:j] in ('', ' ', '\t', '\n', ';', '&', '|', '(')): yield j, sure and bool(quote), quote


def _closing(text, start):
    """Where what opened at start ends (after its ')'), and whether it ended: as a shell reads it, past quotes, backslashes, # comments
    and here-documents inside (git commit -m "$(cat <<'EOF' … don't … EOF)")."""
    stack, j = [')'], start + 2
    while j < len(text) and stack:
        c, top = text[j], stack[-1]
        if top == "'": stack.pop() if c == "'" else None
        elif c == '\\': j += 1
        elif top in '"`':
            if c == top: stack.pop()
            elif top == '"' and text[j:j + 2] == '$(': stack.append(')'); j += 1
        elif c == '#' and text[j - 1:j] in (' ', '\t', '\n', ';', '&', '|', '('): j = (text.find('\n', j) + 1 or len(text)) - 1
        elif text[j:j + 2] == '<<' and text[j - 1:j] != '<' and re.match(HEREDOC, text[j:]):
            word = next(g for g in re.match(HEREDOC, text[j:]).groups() if g); end = re.search(r'\n\s*%s(?=\n|\)|$)' % re.escape(word), text[j:])
            if not end: return len(text), False
            j += end.end() - 1
        elif c in '\'"`': stack.append(c)
        elif c == '(': stack.append(')')
        elif c == ')': stack.pop()
        j += 1
    return j, not stack


def _inner(command):
    """Commands inside $( … ), <( … ), >( … ) and backticks, which run too; None in place of one whose ) is missing."""
    found = re.findall(r'`([^`]*)`', command)
    for start, quoted, _ in _opens(command):
        j, ended = _closing(command, start)
        if not quoted: found.append(command[start + 2:j - 1] if ended and not re.search(r'\bcase\s+\S+\s+in\b', command[start:j]) else None)  # case's ) ends nothing
    return found


def _split(command):
    """(simple commands, whether the quoting could be read). A simple command is a list of words; redirections stay in it."""
    clear = True
    if _MARKED[0] == 'words': command = _mark_words(command)
    command = re.sub(r'(^|[\s;&|()])\d+(?=[<>])', r'\1' if _AS_ONE[0] else r'\1 ', command)  # the 2 of 2>/dev/null is which output, not a file: only when written right before it
    quoted = '"$' in command and IN_QUOTES not in command
    if quoted: command = re.sub(r'(?<=")\$(?=\{?\w+\}?")', IN_QUOTES, command)  # "$NAME": one word, whatever it holds
    hidden = not set(command) & set('\\`') and "$'" not in command and '$(' not in command and not re.search('[\ue000-\ue0ff]', command)
    plain = command
    if '$' in command and set(command) & set("'\\"): command = _literal_dollars(command)
    whole = _names_whole(plain) if IN_SINGLE in command and not _BEFORE[0] else ()
    if '~' in command and not _BEFORE[0]: command = TILDE_QUOTED.sub(lambda m: m.group().replace('~', IN_TILDE), command)
    if hidden:  # ; | & ( ) < > in quotes are text, not where a command ends ('|')
        out, quote = [], ''
        for c in command:
            out.append(chr(0xE000 + ord(c)) if quote and c != quote and c in ';&|()<>' else c)
            quote = ('' if c == quote else quote) if quote else c if c in '\'"' else ''
        command = ''.join(out)
    try:
        lex = shlex.shlex(command.replace('\n', ' ; '), posix=True, punctuation_chars=';&|()<>')
        lex.whitespace_split = True; lex.commenters = ''
        words = list(lex)
    except ValueError:  # unbalanced quotes: read it word by word, and ask
        clear = False
        words = re.split(r'\s+|(?=[;&|()<>])|(?<=[;&|()<>])', command if hidden else plain)
    parts, current, piped, pipe, joins, mark = [], [], set(), False, [], ''
    for w in (words if _AS_ONE[0] else _marks(words)) + [';']:
        if not w and any(os.path.basename(x) in GREPS for x in current): w = NO_PATTERN  # grep -rn '' app: every line
        if not w: continue
        if set(w) <= set(';&|()<>') and not set(w) & set('<>'):
            if current: piped |= {len(parts)} if pipe else set(); parts.append(current); joins.append(mark); mark = ''
            mark += w
            pipe, current = bool(re.search(r'(?<!\|)\|(?!\|)', w)) or pipe and not current, []  # |, |&, |( but not ||
        else:
            w = re.sub('[\ue000-\ue0ff]', lambda m: chr(ord(m.group()) - 0xE000), w) if hidden else w  # the text in quotes as it was
            if _MARKED[0] == 'words': w = re.sub('[\ue200-\ue2ff]', lambda m: chr(ord(m.group()) - 0xE200), w)
            current.append(_tilde(w, whole) if IN_TILDE in w else _literal(w, whole) if IN_SINGLE in w else _Quoted(w.replace(IN_QUOTES, '$')) if quoted and IN_QUOTES in w else w)
    _PIPED[0], _JOINS[0] = piped, joins + [mark]  # which simple commands read what the one before them writes (… | bash)
    return parts, clear


def _redirects(argv):
    """(the words without redirections, files read with <, files written with > or >>)."""
    words, read, written, i = [], [], [], 0
    while i < len(argv):
        w = argv[i]
        if set(w) <= set('<>&|') and set(w) & set('<>'):
            target = argv[i + 1] if i + 1 < len(argv) else ''
            i += 2
            if w.startswith('<<') or not target or re.fullmatch(r'\d+|-', target): continue  # a here-document, or another output stream
            (read if w in ('<', '<&') else written).append(target)
            if w == '<>': written.append(target)
            continue
        words.append(w); i += 1
    return words, read, written


def _strip(argv):
    """The command itself, after VAR=value, wrappers like env/nohup/xargs and their options. sudo is kept: it is a boundary."""
    argv = list(argv)
    while argv:
        word = argv[0]
        if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*=.*', word): argv.pop(0); continue
        if word == 'coproc' and len(argv) > 2 and re.fullmatch(r'\w+', argv[1]) and argv[2] in ('{', '('): del argv[:2]; continue  # bash: coproc NAME { … }
        if word in SHELL_WORDS: argv.pop(0); continue
        if word == 'repeat' or word == 'function': del argv[:2]; continue  # zsh: repeat N command; function name { … }
        name = os.path.basename(word)
        if name in WRAPPERS:
            argv.pop(0)
            while argv and (argv[0].startswith('-') or (name == 'timeout' and re.fullmatch(r'[\d.]+[smhd]?', argv[0]))):
                option = argv.pop(0)
                if name == 'env' and (option.split('=', 1)[0] == '--split-string' or re.fullmatch(r'-[^-]*S.*', option)): return ['$env -S']  # a command line in one word
                valued = WRAPPER_VALUED.get(name, ())
                if argv and _takes_next(option, valued): argv.pop(0)  # -tn 1: the first letter taking a value takes the rest, or the next word
            continue
        break
    return argv


def _remote(arg):
    """host:path or user@host:path, not a local path with a colon."""
    return bool(re.match(r'^(?:[\w.-]+@)?(?:[\w.-]+|\[[0-9A-Fa-f:.%\w]+\]):(?!//)', arg)) and not arg.startswith('/') and not os.path.exists(_abs(arg))


def command_boundaries(command, depth=0):
    """Every boundary in a shell command line, in order, as (kind, title). The line as a whole (depth 0) gets the card's plain words:
    what its variables hold, and one plain line for what cannot be read through (zook_gate_plain.py); only the words, never the kinds."""
    if depth or not isinstance(command, str) or not (_PLAIN[0] or _HEREDOC[0]): return _command_boundaries(command, depth)
    if not _PLAIN[0]: return _formula_words(command, _one_text(command, _read_once(command))[0])
    if not _HEREDOC[0]:  # main's reading
        _VARS[0] = line_vars(command)
        try:
            found = _read_once(command)
            plain = _unclear_title(command, found) if any(k == 'unclear' for k, _ in found) else ''
        finally: _VARS[0] = {}
        return [(k, plain if k == 'unclear' else t) for k, t in found]
    _VARS[0] = line_vars(command)
    try:
        found, said = _one_text(command, _read_once(command))  # a here-document's program or file: one action (#415)
        found = _formula_words(command, found)  # a key from an Excel formula's $B2: same kind, plain words
        plain = (said and said + _glob_why(found) or _unclear_title(command, found)) if any(k == 'unclear' for k, _ in found) else ''
    finally: _VARS[0] = {}
    return [(k, plain if k == 'unclear' else t) for k, t in found]


def _command_boundaries(command, depth=0):
    if not isinstance(command, str): return []
    if depth > 4: return [_hit('unclear', '（指令包了太多層）')]
    if not _MARKED[0] and _ESCAPED.search(command): return _marks_as_words(command, depth)
    if _AS_ONE[0] or not MIXED.search(command): return _line_boundaries(command, depth)
    was, text, _AS_ONE[0], _TEXT[0] = _AS_ONE[0], _TEXT[0], True, True  # true;>x command: main reads ;> as one word, which is the least that is asked
    try: least = _line_boundaries(command, depth)
    finally: _AS_ONE[0], _TEXT[0] = was, text
    return _stricter(least, _line_boundaries(command, depth))


def _line_boundaries(command, depth):
    found, given, command = [], command, re.sub(r'\\\r?\n', lambda m: m.group() if '#' in command[command.rfind('\n', 0, m.start()) + 1:m.start()] else '', command)  # a backslash at the end of a line joins it to the next (r\⏎m is rm)
    _LINES.append(command); _FOLDERS[0] = _FOLDERS[0] if depth else {}  # a cd here leads the searches inside it too; each line's folders read anew (#490)
    if not depth: _PATH_DIRS[0] = []
    parts, clear = _split(_without_inner(command)); piped = _PIPED[0]  # what runs inside $( … ) is read on its own below, and is counted once
    joins, own, text, far = _JOINS[0], _own_parts(command), _TEXT[0], _REMOTE[0]
    frame = _frame(parts, joins, own, own is None and bool(re.search(r'(?<!<)<<(?!<)', command)))  # its text may not be told apart: where a cd in it leads is not known
    _AT.append(frame)
    try:
        for inner in _inner(command): found += [_hit('unclear', '（括號沒有成對）')] if inner is None else command_boundaries(inner, depth + 1)
        if not clear: found.append(_hit('unclear', '（引號沒有成對）'))
        if _glob_runs(command): found.append(_hit('unclear', '（檔名的寫法會執行其他指令）'))
        there, lines = _far_text(command, parts)  # ssh host <<EOF: these lines run on that computer
        for n, argv in enumerate(parts):
            _REMOTE[0] = there if n in lines else far; frame['at'] = n; _TEXT[0] = text or _is_text(argv, own)  # written to a file: the rules main has not are left out
            hits = _both(_redirects(argv)[0], lambda stripped: _one(parts, n, piped, stripped, command, depth))
            hits += _more_lines(parts, n, piped, command, depth, found + hits) if not _TEXT[0] else []
            found += _far(hits, there) if n in lines else hits
    finally: _LINES.pop(); _AT.pop(); _TEXT[0] = text; _REMOTE[0] = far
    return _unhidden(given, depth, found)  # what a quote in a here-document's text or a comment hid from this reading (#443, #444)


def _one(parts, n, piped, stripped, command, depth):
    """What one simple command of the line does, read with the words before its program taken off (stripped): main's rules, and what was added to them."""
    argv, found = parts[n], []
    words, read, written = _redirects(argv); prog = os.path.basename(stripped[0]) if stripped else ''
    script = prog in SHELLS and not any(re.fullmatch(r'-[a-z]*c[a-z]*', a) for a in stripped[1:]) and (any(re.fullmatch(r'-[a-z]*s[a-z]*', a) for a in stripped[1:]) or all(a.startswith('-') for a in stripped[1:]))
    fed = [w for k, w in enumerate(words[:-1]) if words[k].startswith('<<')]  # bash <<< 'text', bash <<EOF: the program is in the line
    before = [os.path.basename(w) for w in words[:len(words) - len(stripped)]]
    handed = ('xargs' in before or 'parallel' in before) and (prog in SHELLS | {'eval', 'source', '.'})  # xargs bash -c: from the input
    if 'parallel' in before: found += command_boundaries(' '.join(stripped[:next((k for k, w in enumerate(stripped) if w.startswith(':::')), len(stripped))]), depth + 1)  # its command is a shell line
    if (script or (prog in INTERPRETERS or prog.startswith('python')) and all(a.startswith('-') or prog in ('deno', 'bun') and a == 'run' for a in stripped[1:])) and (read or n in piped) or script and '<<' in ''.join(argv) or handed:  # python <<PY: its code is read below
        found += _script_lines(argv[argv.index('<<<') + 1], depth + 1) if script and '<<<' in argv and not handed and not read and n not in piped else [_hit('unclear', '（要執行的程式來自另一個指令的輸出）')]  # … | bash, bash < file
    found += _redirect_hits(read, written, empty=_prints_nothing(stripped, read))
    listed = _listed(_arg_files(words), prog, words)  # xargs -a FILE, parallel --arg-file FILE or :::: FILE: read too
    found += [_hit('secret', '讀取 ' + _names(listed))] if listed else []
    found += _piped_names(parts, n, piped, words, read, stripped, command)  # … | xargs cat: names another command lists (#344)
    return found + _argv_boundaries(stripped, command, depth)


def _without_inner(command):
    """The line without what runs inside each $( … ) and `…` (read on its own): at the start of a word or a value it becomes $ZOOKSUB, as
    the program to run a variable; inside a word it splits the word as before (~/.aws$(…) still reads as ~/.aws), marked."""
    def instead(text, start):  # process substitution: the file name a shell puts there; glued to a word: GLUED, so a name built so is seen
        return '/dev/fd/63' if text[start] in '<>=' else '$ZOOKSUB' if start == 0 or text[start - 1] in ' \t\n;&|(=\'"' else ' %s ' % GLUED
    out, i = re.sub(r'`[^`]*`', lambda m: instead(command, m.start()), command), 0; quote = ''
    while True:
        start, double = next(((k, held) for k, quoted, held in _opens(out, i, quote) if k >= i and not quoted and held != "'"), (-1, ''))  # in '…': left for bash -c
        if start < 0: return out
        out = out[:start] + instead(out, start) + out[_closing(out, start)[0]:]; i, quote = start, double  # what is before it is not read again


def merged(found):
    """One line for each different action, and how many times one is done: two uploads of the same file to the same site are 「共 2 次」."""
    counts = {}
    for hit in found: counts[hit] = counts.get(hit, 0) + 1
    return [(k, t if n == 1 or k == 'unclear' and _PLAIN[0] else '%s（共 %d 次）' % (t, n)) for (k, t), n in counts.items()]


def command_boundary(command, depth=0):
    """The first boundary in a command line, or None."""
    found = command_boundaries(command, depth)
    return found[0] if found else None


def _redirect_hits(read, written, empty=False):
    out = []
    if any(map(_secret_any, read + written)): out.append(_hit('secret', _names(map(_secret_any, read + written))))
    places = {t: _resolved(t) or _as_before(t) or [t] for t in written}  # a relative file, from wherever the line's cds led
    full = _placed([t for t in written if empty and any(map(_nonempty, places[t]))]); written = [x for t in written for x in places[t]]
    if full: out.append(_hit('delete', '清空 %s 的內容' % _names([t if isinstance(t, _Unplaced) or set(t) & set('$`') else os.path.normpath(_abs(t)) for t in full])))  # a.txt and /…/a.txt: one
    wire = [t.split('/')[3] for t in written + read if re.match(r'/dev/(?:tcp|udp)/[^/]+/', t)]  # bash's own network files
    if wire: out.append(_hit('send', '連到 %s' % '、'.join(dict.fromkeys(wire))))
    if any(_guard_path(t) for t in written): out.append(_hit('guard', '寫入 ' + _names([t for t in written if _guard_path(t)])))
    elif any(_system_path(t) for t in written): out.append(_hit('system', '寫入 ' + _names([t for t in written if _system_path(t)])))
    return out


def _nonempty(path):
    try: return os.path.isfile(_abs(path)) and os.path.getsize(_abs(path)) > 0
    except OSError: return False


def _positional(args, valued):
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if a == '--': return out + list(args[i + 1:])  # the end of the options: every word after it is a pattern or a path
        if a.startswith('-') and a != '-':
            i += 2 if _takes_next(a, valued) else 1
            continue
        out.append(a); i += 1
    return out


# rg --files only lists names, as fd does (#138). Only in its plainest form is it taken at its word: the whole command line, typed at
# the top (not inside $( … ), a shell's -c or eval), is `rg --files` followed by nothing but folders, with no character that could
# hand the names on, hide words in a comment, quote, expand or add words (a glob may expand to a file named --pre=…). Any other form
# is read as a search of what is in the files.
RG_LIST_UNSAFE = set('#;|&<>()`$\'"\\\n\r*?[]{}=')


def _rg_list_only(args, whole, depth=0):
    if depth or not isinstance(whole, str) or any(c in RG_LIST_UNSAFE for c in whole) or os.environ.get('RIPGREP_CONFIG_PATH'): return False
    words = whole.split()
    return (words[:2] in (['rg', '--files'], ['ripgrep', '--files']) and list(args) == words[1:]
            and not any(w.startswith('-') for w in words[2:]))


def _options(args):
    """The words before a bare --: only they can be options."""
    return list(args[:args.index('--')]) if '--' in args else list(args)


def _past_pattern(plain, args, given):
    """The words after the search pattern. given: the pattern was set by its own option (-e KEY, --regexp=KEY), so every word is a path.
    A pattern may also be fixed to its option (-eKEY, -ie KEY), which cannot be told apart from another short option with a value that
    holds an e or f (-gfoo): then every word counts, and the current folder too while at most one word is left, so a folder is never
    missed either way."""
    if given: return plain
    if any(re.match(r'-(?!-)[A-Za-z]*[ef]', a) for a in _options(args) if a != '-'): return plain + (['.'] if len(plain) <= 1 else [])
    return plain[1:]


def _search_roots(name, args, whole='', depth=0):
    """(starting folders, whether it reads what is under them) for find and the grep family; None for other commands."""
    if name == 'find':
        starts, lead = [], 0
        while lead < len(args) and re.fullmatch(r'-[HLPEXdsx]+|-O\d*|-[Df]', args[lead]): lead += 2 if args[lead] in ('-D', '-f') else 1  # find -L ~ …
        for a in [x for i, x in enumerate(args[:lead]) if i and args[i - 1] == '-f'] + args[lead:]:
            if a.startswith(('-', '(', '!')) or a in ('(', '!'): break
            starts.append(a)
        return (starts + ['.'] * bool(lead)) or ['.'], any(a in ('-exec', '-execdir', '-ok', '-okdir') for a in args)
    if name in ('grep', 'egrep', 'fgrep', 'ggrep'):
        opts = _options(args)
        recursive = any(a in ('-r', '-R', '--recursive', '--dereference-recursive') or re.fullmatch(r'-[a-zA-Z]*[rR][a-zA-Z]*', a) or a in ('--directories=recurse', '-drecurse')
                        or a in ('-d', '--directories') and opts[i + 1:i + 2] == ['recurse'] for i, a in enumerate(opts))
        plain = _positional(args, GREP_ONLY_VALUED)
        plain = _past_pattern(plain, args, any(a in ('-e', '-f', '--regexp', '--file') or a.startswith(('--regexp=', '--file=')) for a in opts))  # the first is the pattern
        return (plain or (['.'] if recursive else [])), recursive
    if name == 'rsync' and any(re.fullmatch(r'-[a-zA-Z]*[ra][a-zA-Z]*|--archive|--recursive', a) for a in args):
        plain = _positional(args, {'-e', '--rsh', '-f', '--filter', '--exclude', '--include', '--exclude-from', '--include-from', '--files-from'})
        return [a for a in plain[:-1] if not _remote(a) and '://' not in a], True
    if name in ('rg', 'ag', 'ack', 'ugrep', 'ripgrep', 'pt', 'fd', 'fdfind', 'tree', 'zip', 'cp', 'ditto') + TARS:
        if name in ('cp',) and not any(re.fullmatch(r'-[a-zA-Z]*[rRa][a-zA-Z]*', a) for a in args): return None
        if name == 'zip' and not any(re.fullmatch(r'-[a-zA-Z]*r[a-zA-Z]*', a) for a in args): return None
        plain = _positional(args, (RG_VALUED if name in ('rg', 'ripgrep') else UGREP_VALUED if name == 'ugrep' else GREP_VALUED) | {'-f', '--file', '-C', '--directory'})
        if name in ('rg', 'ag', 'ack', 'ugrep', 'ripgrep', 'pt'): plain = _past_pattern(plain, args, any(a in ('-e', '-f', '--regexp', '--file', '--files') or a.startswith(('--regexp=', '--file=')) for a in _options(args)))
        if name in ('zip', 'cp', 'ditto') + TARS: plain = plain[1:] if name == 'zip' else plain if name in TARS else plain[:-1]
        if name in TARS:  # tar -C folder: the names after it are there; each -C from the one before it, so any of them counts
            moved = []
            for v in [v for i, a in enumerate(args) for v in [a[12:] if a.startswith('--directory=') else ''.join(args[i + 1:i + 2]) if a == '--directory' else _short_value(args, i, {'-f', '-b', '-T', '-X', '-s'}, 'C')] if v is not None]:
                moved = list(dict.fromkeys(moved + [v] + ([] if os.path.isabs(_expand(v)) else [os.path.join(d, v) for d in moved])))
                if len(moved) > 40: moved = moved[:40] + [GLUED]; break  # too many to follow: the folder is not known (#344)
            plain = plain + [os.path.join(d, s) for d in moved for s in (plain or ['.']) if not os.path.isabs(_expand(s))]
        listing = name in ('rg', 'ripgrep') and _rg_list_only(args, whole, depth)  # names only (#138)
        if name in ('rg', 'ripgrep') and any(a in ('--in', '--in0') or a.startswith(('--in=', '--in0=')) for a in _options(args)): plain = plain + ['/']  # the paths come from a list Zook does not read: any of them
        return (plain or ['.']), name not in ('fd', 'fdfind', 'tree') and not listing
    return None


def _argv_boundaries(argv, whole, depth):
    if not argv: return []
    word = argv[0]; name = os.path.basename(word); args = [a for a in argv[1:] if a != NO_PATTERN]
    if '$' in word and word != '$' or '`' in word or GLUED in word or GLUED in argv[:2] or word not in ('[', '[[') and re.search(r'\{[^}]*(,|\.\.)|[*?]|\[.|^\{\S*\}$', word): return [_hit('unclear', '（要執行的程式是變數）')]
    if (name in SHELLS | INTERPRETERS | {'source', '.', 'eval'} or name.startswith('python')) and any(re.fullmatch(r'/dev/(?:fd/\d+|stdin)', a) or a == '-' and name in SHELLS for a in args[:3]):  # python - <<PY: its code is read below
        return [_hit('unclear', '（要執行的程式來自另一個指令的輸出）')]  # bash <( … ): what it runs is that command's output
    if word == '$': return []
    plain = [a for a in args if not a.startswith('-')]
    found = []
    if name in SHELLS or name == 'eval':
        after = next((args[i + 1:] for i, a in enumerate(args) if re.fullmatch(r'-[a-z]*c[a-z]*', a)), [])  # bash -c [options] [--] '…'
        script = next((after[k + 1] if x == '--' else x for k, x in enumerate(after) if x == '--' and k + 1 < len(after) or x[:1] != '-'), None) if name in SHELLS else ' '.join(args)
        if script is None and name in SHELLS and any(re.fullmatch(r'-[a-z]*c[a-z]*', a) for a in args): return [_hit('unclear', '（shell -c 沒有寫出要執行的內容）')]
        if script: return ([_hit('unclear', '（指令內容由外層填入變數或 $( … ) 的輸出，可能改變引號或多出指令）')] if _requoted(script) else []) + _script_lines(script, depth + 1)
    if name in INTERPRETERS or re.fullmatch(r'python3(\.\d+)?', name):
        code, own = next((args[i + 1] for i, a in enumerate(args[:-1]) if a in INLINE_FLAGS), None), _inline_code(name, _own_words(name, args))
        if (code is None or own is None) and ('-' in args or not plain) and '<<' in whole: code = '\n'.join(filter(None, (code, whole)))  # the program comes from a here-document
        code = '\n'.join(x for x in (code, own if own != code else None) if x is not None) if code is not None or own is not None else None
        if code is not None and (code_hints(code) or re.match(r'\s*\$(?:ZOOKSUB|\{?[A-Za-z_]\w*\}?\s*$)', own or '')): found.append(_hit('unclear', '（%s 的程式碼可能刪檔、對外送出或讀取金鑰）' % _word(name)))
        found += _code_places(code)
        if name == 'osascript' and re.search(r'\bdelete\b|\btrash\b|move .* to trash', ' '.join(args), re.I): found.append(_hit('delete', '（用 AppleScript）'))
        elif name == 'osascript' and re.search(r'\bmove\b', ' '.join(args), re.I) and re.search(r'zook-scratch', ' '.join(args), re.I):
            found.append(_hit('delete', '（用 AppleScript 移到暫存區）'))
    found += _script_file(name, word, args, whole, depth)
    if name in ('sudo', 'su', 'doas'):
        rest, i = list(args), 0
        while i < len(rest) and rest[i].startswith('-'): i += 2 if rest[i] in ('-u', '-g', '-C', '-h', '-p', '-U', '-c', '-s') and name != 'sudo' or rest[i] in ('-u', '-g', '-C', '-h', '-p', '-U') else 1
        inner = _strip(rest[i:]) if name != 'su' else []
        program = os.path.basename(inner[0]) if inner and shutil.which(inner[0]) else ''  # a program's name, never a word that might be a password
        found.append(_hit('system', '用 %s 執行 %s' % (name, _word(program))))
        if inner: found += _both(rest[i:], lambda w: _argv_boundaries(w, whole, depth + 1))
    if name in DELETE_COMMANDS: found.append(_deleted(name, args, plain))
    roots = _search_roots(name, args, whole, depth)
    if roots is not None:
        starts, reads = roots
        if name == 'find' and ('-delete' in args or any(a in ('-exec', '-execdir', '-ok', '-okdir') and i + 1 < len(args) and os.path.basename(args[i + 1]) in DELETE_COMMANDS for i, a in enumerate(args))):
            found.append(_fit('delete', '（%s）' % _find_words(args), '（find 在 %s 裡找到的檔案）' % (_names(_placed(starts)) or '目前資料夾')))
        letters = {_abs(s): s for s in starts if isinstance(s, _Tilde)}; rooted, unknown = _rooted(starts)  # a relative folder from wherever the line's cds led
        if any(_secret_path(s) for s in rooted + starts): found.append(_hit('secret', '讀取 ' + _names([letters.get(s, s) for s in rooted + starts if _secret_path(s)])))
        if reads and not any(map(_secret_main, rooted + starts)) and any(_holds_any(s) for s in rooted): found.append(_hit('secret', '（搜尋 %s，範圍%s包含%s）' % (_names([letters.get(s, s) for s in rooted if _holds_any(s)]), '可能' if letters else '', _kept_in(rooted))))
        elif unknown and not any(map(_secret_main, rooted + starts)): found.append(_hit('secret', '（搜尋的資料夾要執行時才知道，可能包含 ~/.ssh 等金鑰資料夾）'))
        if reads and name in GREPS and not any(k == 'secret' for k, _ in found): found += _keys_hit(_search_keys(name, args, rooted))
        if name in GREPS and not any(k == 'secret' for k, _ in found): found += _keys_hit(_every_line_keys(name, argv[1:]))
        if name == 'find':
            for i, a in enumerate(args):
                if a in ('-exec', '-execdir', '-ok', '-okdir'):
                    sub = args[i + 1:]; sub = sub[:next((j for j, x in enumerate(sub) if x in (';', '+', '{}+')), len(sub))]
                    listed = _listed(_arg_files(sub), os.path.basename((_strip(sub) or [''])[0]), sub)  # -exec xargs -a FILE
                    found += [_hit('secret', '讀取 ' + _names(listed))] if listed else []
                    if sub and os.path.basename(sub[0]) not in DELETE_COMMANDS: found += _both(sub, lambda w: _argv_boundaries(w, whole, depth + 1))
                    if not any(k == 'secret' for k, _ in found): found += _keys_hit(_found_keys(args[:i], rooted, sub))
    if name in ('mv', 'gmv') and plain and any('.Trash' in x or x.rstrip('/').endswith('/Trash') for x in [plain[-1]] + [y for t in [(_move_args(args) or ('', ''))[1]] if t for y in _placed([t])]):
        found.append(_trashed(name, (_move_args(args) or (None, ''))[0] or plain[:-1]))
    if name == 'ln' and any(a.startswith('-') and 's' in a.lstrip('-') or a == '--symbolic' for a in args):
        if any('ZOOK_SCRATCH' in a or _in_scratch(_abs(a)) for a in plain):  # a link to a scratch folder: what is moved through it lands there
            found.append(_hit('delete', '（建立連到暫存區的連結）'))
    if name in ('mv', 'gmv', 'zmv'): moved = _move_args(args)
    elif name == 'git' and 'mv' in args: moved = _move_args([a for a in args[args.index('mv') + 1:] if a not in ('-k', '-n', '--dry-run')])
    else: moved = None
    if name == 'rsync' and any(a.startswith('--remove-s') for a in args): found.append(_rsync_deletes(args, True))
    if name == 'zip' and any(a in ('-m', '--move') or re.fullmatch(r'-[a-zA-Z0-9]*m[a-zA-Z0-9]*', a) for a in args): found.append(_hit('delete', '（zip 壓縮後刪除原檔）'))
    if name in ('tar', 'gtar', 'gnutar', 'bsdtar') and any(a.startswith('--remove') for a in args): found.append(_hit('delete', '（tar 打包後刪除原檔）'))
    if name == 'rsync' and any(re.match(r'--del(?:ete.*)?$', a) for a in args): found.append(_rsync_deletes(args))
    if moved is not None:  # into a scratch folder: zook_clean_scratch deletes its files without asking, so moving one there is a delete
        sources, dest = moved; folders = _line_folders(whole)
        held = lambda s: not set(s) & set('$`*?[]{}\\') and (folders is not None or os.path.isabs(_expand(s))) and all(_own_scratch(os.path.join(f, _expand(s))) for f in folders or ['/'])
        if _into_scratch(dest, folders):
            if sources is None: found.append(_hit('delete', '（xargs 等傳來的檔案，移到暫存區）'))
            elif any(not held(x) for x in sources): found.append(_hit('delete', '%s（移到暫存區）' % _names([x for x in sources if not held(x)])))
    if name == 'git': found += _git(args, depth)
    if name == 'gh' and args: found += _gh(args)
    before = list(found)  # main's reading of a sending, then the closer one: the stricter of the two
    if name == 'curl':
        sends = False
        for i, a in enumerate(args):
            key = a.split('=', 1)[0]
            if key in ('-X', '--request'):
                method = (a.split('=', 1)[1] if '=' in a else args[i + 1] if i + 1 < len(args) else '').upper()
                if method not in ('GET', 'HEAD', ''): sends = True
            elif key in CURL_SEND or (re.fullmatch(r'-[a-zA-Z]*[dFTK][a-zA-Z]*', a) and not a.startswith('--')): sends = True
        files = [a for i, a in enumerate(args) if i and args[i - 1] in ('-T', '--upload-file')]
        files += [v[1:].split(';')[0] for i, a in enumerate(args) for v in [a.split('=', 1)[1] if a.startswith('--') and '=' in a and a.split('=', 1)[0] in CURL_SEND else args[i + 1] if a in CURL_SEND and i + 1 < len(args) else '']
                  if '@' in v and v.split('=', 1)[-1].startswith('@') for v in [v.split('=', 1)[-1]]]
        urls = _curl_addresses(args)
        if sends and any(a in ('-K', '--config') or a.startswith('--config=') or re.fullmatch(r'-[a-zA-Z]*K.*', a) and not a.startswith('--') for a in args):
            found.append(('split', '這個 curl 指令從設定檔讀取要傳的內容和目的地，看不出會傳幾次、傳到哪裡'))
        elif sends and (why := _pattern_said(urls)): found.append(('split', why))
        elif sends and (len(urls) > 1 or len(files) > 1 or '--next' in args or '-:' in args):  # several sends in one call: each must be shown on its own
            found.append(('split', _many_said(urls, files)))
        elif sends: found.append(_hit('send', '%s到 %s' % (('檔案 %s ' % _names(files)) if files else '', _host(urls[0]) or NO_SITE if urls else '網路')))
    if name == 'wget' and any(a.startswith(WGET_SEND) for a in args): found.append(_hit('send', _sites(args, '網路')))
    if name in COPY_OUT and (name in ('sftp', 'ftp') or any(_remote(a) for a in plain)):
        local = [a for a in plain if not _remote(a)] if name in ('scp', 'rsync') else []
        found.append(_hit('send', '%s到 %s' % (('檔案 %s ' % _names(local)) if local else '', '、'.join(dict.fromkeys(_host(a) for a in plain if _remote(a) or name in ('sftp', 'ftp'))) or '其他電腦')))
    closer = {'curl': _curl, 'wget': _wget}.get(name) or (_copies_out if name in COPY_OUT else None)
    if closer: found = before + _stricter(found[len(before):], _either(closer, args, name if name in COPY_OUT else whole))
    if name == 'curl' and not any(k == 'split' for k, _ in found) and (why := _curl_unsure(args, whole)): found.append(('split', why))
    found += _more_acts(name, args, plain, whole, depth, found)
    if name in CONNECT and plain: found.append(_connected(name, args, plain))
    if name in MAIL_COMMANDS: found.append(_mailed(name, args, plain))
    if name == 'security': found.append(_hit('secret', '（鑰匙圈）security %s' % _word(plain[0] if plain else '')))
    if name in ('ssh-keygen', 'ssh-add'): found.append(_hit('secret', name))
    packages = lambda items: ' '.join(w for w in map(_word, items) if w)[:80]
    if name in INSTALLERS and plain and plain[0] in INSTALLERS[name]: found.append(_hit('install', '%s %s' % (name, packages(plain[:6]))))
    if name.startswith('python') and args[:2] == ['-m', 'pip'] and len(args) > 2 and args[2] in INSTALLERS['pip']: found.append(_hit('install', 'pip ' + packages(args[2:8])))
    if name in NODE_INSTALLERS and (plain and _for_all(name, args) or plain[:1] == ['global']):
        found.append(_hit('install', '%s %s' % (name, packages(plain[:6]))))
    if name == 'defaults' and plain and plain[0] in ('write', 'delete', 'import', 'rename'): found.append(_hit('system', 'defaults %s %s' % (plain[0], _word(plain[1]) if len(plain) > 1 else '')))
    if name in SYSTEM_COMMANDS and name not in ('sudo', 'su', 'doas') and not (name == 'launchctl' and plain[:1] in (['list'], ['print'])) and not (name == 'diskutil' and plain[:1] in (['list'], ['info'])) and not (name == 'tmutil' and plain[:1] in (['status'], ['listbackups'])):
        found.append(_hit('system', _system_words(name, args, plain)))
    # Writing: where a command puts files.
    targets = []
    if name in ('cp', 'ln', 'install', 'ditto', 'rsync') and plain: targets = plain[-1:]
    elif name == 'mv' and plain: targets = plain  # moving Zook's checks away changes them too
    elif name in ('tee', 'touch', 'mkdir', 'truncate', 'chmod', 'chown', 'chgrp', 'chflags', 'xattr', 'patch'): targets = plain
    elif name in ('sed', 'gsed', 'perl') and any(a.startswith('-i') or a == '--in-place' or re.fullmatch(r'-[a-zA-Z]*i[a-zA-Z]*', a) for a in args): targets = plain[1:] if name != 'perl' else plain
    elif name == 'dd': targets = [a[3:] for a in args if a.startswith('of=')]
    if name in TARS or name == 'rsync':  # tar -T FILE, rsync --files-from=FILE: the names to pack come from that file
        found += [_hit('secret', '讀取 ' + _names(x))] if (x := _listed([v for i, a in enumerate(args) for v in [a.split('=', 1)[1] if a.startswith('--files-from=') else ''.join(args[i + 1:i + 2]) if a == '--files-from' else _short_value(args, i, {'-f', '-C', '-b', '-X', '-s'}, 'T') if name in TARS else None] if v], name, (), plain[:-1] if name == 'rsync' else None)) else []  # rsync: names are under its sources
    letter = {'sort': 'o', 'curl': 'o', 'wget': 'O', 'unzip': 'd'}.get(name, '')  # sort -o FILE, curl -o FILE, wget -O FILE, unzip -d FOLDER
    targets += [v for i in range(len(args)) for v in [_short_value(args, i, set(), letter) if letter else None] if v] + [a.split('=', 1)[1] for a in args if a.startswith(('--output=', '--output-document=')) and name in ('sort', 'curl', 'wget')]
    if name == 'unzip' and not any(a.startswith('-') and 'd' in a for a in args) or name in TARS and any(a in ('--extract', '--get') or re.fullmatch(r'-?[a-zA-Z]*x[a-zA-Z]*', a) for a in args[:1] + [a for a in args if a[:1] == '-']):
        targets += [v for i in range(len(args)) for v in [_short_value(args, i, {'-f', '-b', '-T', '-X', '-s'}, 'C') if name in TARS else None] if v] + [a[12:] for a in args if a.startswith('--directory=')] or ['.']  # unpacking here
    more, unpacked = _write_targets(name, args, plain, targets)  # awk -i inplace, sponge, git clone, wget, patch (#494): read apart below
    if name == 'truncate' and any(re.fullmatch(r'(-s|--size=?)0?', a) or a in ('-s0', '--size=0') for a in args) and ('0' in args or any(a.endswith('0') for a in args)):
        found.append(_hit('delete', '清空 %s 的內容' % _names(_placed([a for a in plain if a != '0']))))
    if name in ('cp', 'mv') and plain[:1] == ['/dev/null'] and len(plain) == 2 and _full(plain[1]): found.append(_hit('delete', '清空 %s 的內容' % _names(_placed(plain[1:]))))
    targets = [x for t in targets for x in _resolved(t) or _as_before(t) or [t]]; removed = [x for t in plain for x in _resolved(t) or _as_before(t) or [t]] if name in DELETE_COMMANDS else []
    if any(map(_secret_any, targets)) and not any(k == 'secret' for k, _ in found): found.append(_hit('secret', '寫入 ' + _names(map(_secret_any, targets))))  # sort -boauth.json
    if any(_guard_path(t) for t in targets): found.append(_hit('guard', '修改 ' + _names([t for t in targets if _guard_path(t)])))
    elif name not in DELETE_COMMANDS and any(_system_path(t) for t in targets) and name not in ('touch', 'mkdir'): found.append(_hit('system', '寫入 ' + _names([t for t in targets if _system_path(t)])))
    found += _more_hits(more, unpacked, found)  # and unpacking or patching in ~, ~/.config, ~/Library (#494)
    if any(_guard_path(t) for t in removed): found.append(_hit('guard', '刪除 ' + _names([t for t in removed if _guard_path(t)])))
    local = [_file_url(a) if a.lower().startswith('file://') else a for a in args]  # file:// is a file on this Mac, checked like one
    if name == 'git' and (inside := _versions(args)): local = [a for a in local if not any(a.endswith(':' + v) and _secret_any(v) for v in inside)] + [v if '/' in v else './' + v for v in inside]  # HEAD:.env
    web = set(_curl_addresses(args)) if name in ('curl', 'wget') else set()  # an address without https:// is still not a file here
    touched = [a for a in local if '://' not in a and a not in web and (a.startswith(('/', '~', '$HOME', '${HOME}', '.', '@')) or '/' in a or os.path.basename(a).startswith('.env'))]
    touched += [a.split('=', 1)[1] for a in args if a.startswith('--') and '=' in a]
    greps = name in ('grep', 'egrep', 'fgrep', 'ggrep', 'rg', 'ripgrep', 'ugrep')  # their own words after -e are patterns, not files
    touched += [a[k:] for a in args if re.match(r'-[^-]', a) and not greps for k in range(2, len(a)) if k == 2 or a[k] in '/~$.']  # a value fixed to its option: -oFILE
    touched += _bare_keys(name, args) if roots is None or name in ('cp', 'ditto', 'rsync') else []  # cat server.key: no path says it is one
    if greps:  # the files its patterns or globs come from: -f FILE, -if FILE, --file FILE (a variable there: not known, so asked)
        valued, opts = RG_VALUED if name in ('rg', 'ripgrep') else UGREP_VALUED if name == 'ugrep' else GREP_ONLY_VALUED, _options(args)
        files = [a.split('=', 1)[1] if '=' in a else args[i + 1] if i + 1 < len(args) else '' for i, a in enumerate(opts) if a.split('=', 1)[0] in ('--file', '--exclude-from', '--include-from', '--ignore-file')]
        files += [v for v in (_short_value(args, i, valued, 'f') for i in range(len(opts))) if v]
        if any(map(_read_file, files)): found.append(_hit('secret', '讀取 ' + _names(map(_read_file, files))))
    bare = (plain or ['.'] * (name in BARE_LISTS)) if (roots is None or name == 'rsync') and (_folders() != [_CWD[0]] or _secret_path(_CWD[0])) else []  # after a cd, a bare name may be in a folder of keys (not a search's words)
    bare += [a for i, a in enumerate(args) if ('$' in a or GLUED in a) and a[:1] != '-' and '://' not in a and not (i and args[i - 1] in ('-m', '--message', '-e', '--regexp', '-t', '--title', '-b', '--body', '-p', '--pattern', '-c', '--command', '-d', '--data', '-H', '--header', '-u', '--user')) and not greps]  # a file named by a variable (not an option's value)
    hits = [x for x in list(map(_secret_any, touched)) + [_secret_any(a, name not in ('echo', 'printf', 'test', '[', '[[', 'export', 'cd', 'pushd', 'chdir', 'ls')) for a in bare] if x]
    if extra := [h for h in hits if not any(k == 'secret' and (_where(h) in {x.split(' ')[-1] for x in t.split('、')} or not _BEFORE[0] and isinstance(h, (_Single, _Tilde)) and any(x.endswith(' ' + _where(h)) for x in t.split('、'))) for k, t in found)]: found.append(_hit('secret', _names(extra)))  # a key not on the card yet (cp ~/.ssh/a ~/.s?h/b)
    found += _more_secret(more, unpacked, found)  # wget -P ~/.ssh … (#494): after every key line main finds
    return _said_there(name, args, found)


def command_summary(command):
    """What the activity record keeps of a command: the same lines as an approval card, or the programs it runs; never the command."""
    found = merged(command_boundaries(command))
    if found: return '；'.join(t for _, t in found)[:600]
    parts, _ = _split(command if isinstance(command, str) else '')
    names = [n for n in (_word(os.path.basename(_strip(_redirects(p)[0])[0])) for p in parts if _strip(_redirects(p)[0])) if n]
    return ('執行指令：' + '、'.join(dict.fromkeys(names))[:200]) if names else '執行指令'


# ---- the CLI's own tools


def _paths(data):
    for key in PATH_KEYS:
        value = data.get(key)
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, str) and item: yield item


def _emptied(path, data, tool):
    """A Write that leaves an existing file empty, or an Edit that removes everything in it."""
    if not os.path.isfile(_expand(path)): return False
    try: size = os.path.getsize(_expand(path))
    except OSError: return False
    if size == 0: return False
    if path in [_abs(p) for p in data.get('emptied') or []]: return True  # a patch, read by cli_gate.py
    if tool == 'write':
        content = data.get('content', data.get('contents', data.get('file_text')))
        return isinstance(content, str) and not content.strip()
    if tool in ('edit', 'strreplace', 'str_replace'):
        old, new = data.get('old_string', data.get('old_str')), data.get('new_string', data.get('new_str'))
        if not isinstance(old, str) or not isinstance(new, str) or new.strip(): return False
        every, past = data.get('replace_all') is True, size > 16 * MAX_INPUT  # past: longer than any old_string, so not looked through whole
        try:
            with open(_expand(path), encoding='utf-8', errors='replace') as f: start = f.read(2 * 1024 * 1024); text = start if past else start + f.read()
        except OSError: return True  # there, but cannot be read: asked
        return past and every or any(old.strip() == t.strip() or every and not t.replace(old, '').strip() for t in dict.fromkeys((start, text)))  # its start alone too
    return False


def boundaries(tool, data, home=''):
    """Every boundary this tool call crosses, as (kind, title); [] when none. tool is the CLI's own tool name."""
    low = str(tool or '').lower(); data = data if isinstance(data, dict) else {}
    if low.startswith('mcp'): return []  # Zook's own tools are checked by Zook itself
    _CWD[0] = home or os.getcwd()
    if low in SHELL_TOOLS or (isinstance(data.get('command'), str) and low not in READ_TOOLS | WRITE_TOOLS):
        return command_boundaries(data.get('command') or '')
    as_is = {}  # a path with a $: where it is as written, which no shell fills in. Both places are checked, the one as written is named
    paths = [_unfilled(x, as_is) for p in _paths(data) for x in dict.fromkeys([p, _file_url(p) if p.lower().startswith('file://') else p])]  # file:///…/.ssh/config too (#441)
    either = lambda check, p: check(p) or p in as_is and check(as_is[p])
    names = lambda ps: _names([as_is.get(p, p) if _PLAIN[0] else p for p in ps])
    if low == 'delete': return [_hit('delete', names(paths) or '檔案')] + ([_hit('guard', '刪除 ' + names([p for p in paths if either(_guard_path, p)]))] if any(either(_guard_path, p) for p in paths) else [])
    if low == 'glob' and isinstance(data.get('pattern'), str):  # file:///…/.ssh/* as the file it names too (#494)
        paths += _glob_places(paths, data['pattern'], as_is)
    found = []
    secret = [p for p in paths if either(_secret_path, p)]
    if secret: found.append(_hit('secret', '%s %s' % ('讀取' if low in READ_TOOLS else '修改', names(secret))))
    if low in ('grep', 'semanticsearch', 'codebasesearch', 'filesearch') and not any(_secret_main(_abs(p)) for p in _paths(data)) and any(either(_holds_any, p) for p in (paths or [_CWD[0]])):
        found.append(_hit('secret', '（搜尋 %s，範圍包含%s）' % (names([p for p in (paths or [_CWD[0]]) if either(_holds_any, p)]), _kept_in(paths + list(as_is.values()) or [_CWD[0]]))))
    if low == 'grep' and not found:
        _FOLDERS[0] = {}
        found += _keys_hit(_tool_keys(data, paths + list(as_is.values()) or [_CWD[0]], data.get('output_mode') in ('files_with_matches', 'count') or tool == 'Grep' and 'output_mode' not in data))
    if low in WRITE_TOOLS:
        for p in paths:
            if either(_guard_path, p): found.append(_hit('guard', '修改 ' + names([p])))
            elif either(_system_path, p): found.append(_hit('system', '修改 ' + names([p])))
            if either(lambda x: _emptied(x, data, low), p): found.append(_hit('delete', '清空 %s 的內容' % names([p])))
    return found


def boundary(tool, data, home=''):
    """The first boundary of a tool call, or None."""
    found = boundaries(tool, data, home)
    return found[0] if found else None


# ---- asking the user through Zook
def _cut(title):
    """A title too long for the card with each long path cut in its middle, its start and its last 60 characters kept (#415), read
    word by word; still too long, or longer than any card could show: as it was (refused, as main)."""
    if len(title) <= MAX_TITLE or len(title) > 4 * MAX_TITLE: return title
    words = re.split(r'([\s「」、]+)', title)
    return ''.join(w[:20] + '…' + w[-60:] if w.count('/') >= 3 and len(w) > 90 else w for w in words)


def worker_token():
    """This reply's token, from the file Zook made for it. A reply that began before an update has it in its environment."""
    path = os.environ.get('ZOOK_WORKER_FILE')
    if not path: return os.environ.get('ZOOK_WORKER_TOKEN', '')
    try:
        with open(path, encoding='ascii') as f: return f.read(4096).strip()
    except (OSError, ValueError): return ''


def ask(actions, whole=False):
    """True only when the user allowed every one of these on Zook's approval card. Only what is done and where is sent. whole: the
    card is short enough only because a here-document's text was taken as one action (#415), or is asked every time: never answered by
    「總是同意」. An action may carry a web address, which Zook puts on its line."""
    url, token = os.environ.get('ZOOK_WORKER_URL', ''), worker_token()
    if not url.startswith('http://127.0.0.1:') or not token: return False
    try: wait = max(30, int(os.environ.get('ZOOK_TOOL_WAIT') or 660))
    except ValueError: wait = 660
    items = [dict(zip(('kind', 'title', 'address'), a)) for a in actions]
    body = json.dumps({'method': 'gate', 'params': dict({'actions': items}, **({'toolUseId': _TOOL_USE[0]} if _TOOL_USE[0] else {}), **({'merged': True} if whole else {}))}).encode()
    # The token is never sent: the request is signed with it, and only an answer proved with it for this very request counts
    # (another program on that port can neither learn it nor approve in Zook's place).
    nonce, when = os.urandom(16).hex(), str(int(time.time() * 1000))
    where = urllib.parse.urlsplit(url); target = '%s%s' % (where.port, where.path)  # for this address only: not usable at another
    sig = hmac.new(token.encode(), b'\n'.join(x if isinstance(x, bytes) else x.encode() for x in ('call', nonce, when, target, body)), 'sha256').hexdigest()
    req = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json', 'X-Zook-Nonce': nonce, 'X-Zook-Time': when, 'X-Zook-Sig': sig})
    try:
        with urllib.request.urlopen(req, timeout=wait) as response:
            raw = response.read(65536); proof = response.headers.get('X-Zook-Proof') or ''; status = response.status
        answer = json.loads(raw)
    except (urllib.error.URLError, ValueError, OSError):
        return False
    expected = hmac.new(token.encode(), b'\n'.join(x if isinstance(x, bytes) else str(x).encode() for x in ('answer', nonce, status, raw)), 'sha256').hexdigest()
    return hmac.compare_digest(proof, expected) and isinstance(answer, dict) and answer.get('approved') is True


def outside_roots(tool, data, home=''):
    """When Zook limits this reply to some folders (ZOOK_GATE_ROOTS): the paths this call would reach outside them. A command line
    cannot be held to folders, so any command is outside."""
    try: roots = json.loads(os.environ.get('ZOOK_GATE_ROOTS') or 'null')
    except ValueError: return ['（設定無法讀取）']
    if roots is None: return []
    low = str(tool or '').lower(); data = data if isinstance(data, dict) else {}
    if low.startswith('mcp') or low in ('task', 'agent', 'todowrite'): return []
    _CWD[0] = home or os.getcwd()
    if low in SHELL_TOOLS or isinstance(data.get('command'), str):
        if os.environ.get('ZOOK_GATE_SHELL') != '1' or not isinstance(roots, list): return ['（指令）']
        named = _command_paths(data.get('command') or '')
        return [p for p in named if p.startswith('（') or not _under(p, [str(r) for r in roots if isinstance(r, str) and r])]
    as_is = {}
    paths = [_unfilled(p, as_is) for p in _paths(data)]
    if low == 'glob' and isinstance(data.get('pattern'), str):  # file:///…/.ssh/* as the file it names too (#494)
        paths += _glob_places(paths, data['pattern'], as_is)
    paths += as_is.values()
    if low in ('grep', 'glob', 'ls', 'listdir', 'list_dir') and not paths: paths = [_CWD[0]]  # its default: where it started
    if not paths and low not in READ_TOOLS | WRITE_TOOLS | {'delete'}: return []
    return [p for p in (paths or ['（沒有路徑）']) if not (isinstance(roots, list) and _under(type(p)(re.split(r'[*?\[{]', p)[0] or '/'), [str(r) for r in roots if isinstance(r, str) and r]))]


def held_refusal(away):
    """The refusal for a path outside what this reply may reach: where it was stopped, why, where to save instead, what the user can do."""
    reason, then = HELD.get(os.environ.get('ZOOK_GATE_WHY') or '', ('這一則只能動到 Zook 允許的資料夾', '使用者可以在「編輯 Bot」查看這個 Bot 的存取範圍'))
    save = os.environ.get('ZOOK_GATE_SAVE') or ''
    instead = '請改存到 %s，回覆時寫出實際位置；' % save if save else ''
    tell = '直接告訴使用者擋在哪裡、為什麼（%s），以及：%s。不要改用別的方法繞過。' % (reason, then)
    named = _names([p for p in away if not p.startswith('（')])
    if not named and away and away[0] == '（無法判讀的指令）':
        return ('沒有做：這個指令用了變數、$( )、內嵌程式或另一個 shell，Zook 看不出它會動到哪些檔案，而這一則只能動到允許的資料夾，所以擋下了。'
                '改用寫出完整路徑的簡單指令或寫檔工具；暫存檔也放在允許的資料夾裡，不要用 mktemp、/tmp 或 $變數。%s%s' % (instead, tell))
    return '沒有做：%s 不在這一則可以動的範圍，擋在 Zook 的存取範圍（不是檔案本身的問題）。%s%s' % (named or away[0], instead, tell)


_HEREDOC = [False]  # read a here-document's text as one action (#415): only when main's reading cannot fit one card


def decide(tool, data, home=''):
    """(allowed, why) for one tool call. Read exactly as main; only a line main refuses as too much for one card (twenty openpyxl cells,
    each 「無法判讀」) is read again with each here-document's text as one action (#415), and asked on one card when it fits."""
    _HELD[0] = True
    try: away = outside_roots(tool, data, home)
    finally: _HELD[0] = False
    if away: return False, held_refusal(away)
    was, _HEREDOC[0], _SEEN[0], _HIDDEN[0], _SCRIPTS[0] = _HEREDOC[0], False, {}, False, {}
    try:
        said = _verdict(tool, data, home)
        if said[0] == 'full': said = _merged_card(tool, data, home) or said  # exactly one plain python3 - <<'PY' text, nothing else risky
    finally: _HEREDOC[0], _SEEN[0], read, _SCRIPTS[0] = was, None, _SCRIPTS[0], None
    if said[0] != 'ask': return said[1]
    if (ask(said[1], True) if said[2] or _HIDDEN[0] else ask(said[1])):
        if _scripts_changed(read, tool, data, home, said): return False, '要執行的腳本在等使用者核准時被改過了，沒有執行。請再試一次。'
        return True, ''  # found only past a hiding quote: never 總是同意
    return False, '使用者沒有允許：%s。不要改用其他方法做這件事，直接告訴使用者沒有做。' % '；'.join(t for _, t in said[1])


def _verdict(tool, data, home):
    """('ask', the card's actions, whether only a here-document's text made it one card), ('done', (allowed, why)), or ('full', (False,
    why)) when one card cannot hold it. Main's reading, or with _HEREDOC each here-document's text as one action."""
    _MERGED[0] = False
    raw = boundaries(tool, data, home)
    if not raw: return 'done', (True, '')
    split = [t for k, t in raw if k == 'split']
    if split: return 'done', (False, '%s。請拆成幾個指令，每次一個檔案、一個目的地，讓使用者逐一確認。' % split[0])
    fit = lambda hits: [(k, _cut(t) if k == 'unclear' else t) for k, t in merged(hits)] if _HEREDOC[0] else merged(hits)  # a long 無法判讀 cut short (#415)
    found = fit(raw); whole = _MERGED[0] and _HEREDOC[0]
    _BEFORE[0] = True  # a card too long is measured exactly as before #234: the new words never turn a refusal into a card
    try:
        was = boundaries(tool, data, home) if set(str(data)) & set('$~`') else None  # and what two readings differed on then is still refused
        _PLAIN[0] = False; measured = same = boundaries(tool, data, home); _BEFORE[0] = False
        if [k for k, _ in same] != [k for k, _ in raw]: same = boundaries(tool, data, home)  # a folder not known asks more than before
    finally: _PLAIN[0], _BEFORE[0] = True, False
    if [k for k, _ in same] != [k for k, _ in raw] or was and [k for k, _ in was] != [k for k, _ in measured]: return 'done', (False, _two_readings(tool, data, home, raw))  # they differ: nothing is asked
    full = max(len(raw), len(measured)) > MAX_ACTIONS or any(len(t) > MAX_TITLE for _, t in merged(measured)) if not _HEREDOC[0] else \
        max(len(raw), len(measured)) > MAX_ACTIONS or any(len(t) > MAX_TITLE and (k != 'unclear' or '、' in t or '（共' in t) for k, t in merged(measured)) \
        or any(len(t) > MAX_TITLE and ('、' in t or '（共' in t) for k, t in merged(raw) if k == 'unclear') \
        or any(k == 'unclear' and len(m) > MAX_TITLE and len(f) > MAX_TITLE for (k, f), (_, m) in zip(found, merged(same))) \
        or len(set(t for _, t in found)) < len(set(t for _, t in merged(raw))) \
        or any(set(t) & set('*?[') for t in [was for (_, t), (_, was) in zip(found, merged(raw)) if t != was])  # cut short alike, or a wildcard
    long = (False, '這一步同時要做 %d 件需要核准的事，或目標太長，一張核准卡放不下。請分成幾個較小的步驟，一次一件，讓使用者逐一確認。' % len(raw))
    if full: return 'full', long
    if was is not None and found != (old := fit(was)) and any(len(' '.join(t.split())) > MAX_TITLE for _, t in found + old): return 'done', long  # said in new words, and too long in either: no such card is shown (runtime.py)
    return 'ask', found, whole


_TOOL_USE = ['']


def call_name(value):
    """A CLI's own name for one tool call when it can be used to find the call again, '' otherwise. Read the same way on both sides (live.py)."""
    return value if isinstance(value, str) and re.fullmatch(r'[\w-]{1,100}', value, re.A) else ''


def _mark(what, call=None):
    """Leave Zook a sign that this hook really runs in this very CLI: the random word Zook gave this CLI when it started
    (ZOOK_GATE_NONCE), added to its file (ZOOK_GATE_MARK). Nothing else knows the word, so no other Bot or program can leave it.
    With the CLI's own name for the call the line is word:tool:<call>, so it can be found in what the CLI wrote (live.py); without, word:tool."""
    mark, nonce = os.environ.get('ZOOK_GATE_MARK'), os.environ.get('ZOOK_GATE_NONCE')
    if not mark or not nonce: return
    try:
        fd = os.open(mark, os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        try: os.write(fd, (':'.join([nonce, what] + ([call] if call_name(call) else [])) + '\n').encode())
        finally: os.close(fd)
    except OSError: pass


def main():
    """Claude Code's PreToolUse hook. Always answers allow or deny: Zook gives Claude no tool in advance, so a tool runs only on this
    answer. Exits 2 on any failure, and the hook is set to block on failure too."""
    raw, marked = b'', False
    try:
        limit_reading()
        raw = sys.stdin.buffer.read(MAX_INPUT + 1)
        if len(raw) > MAX_INPUT: raise ValueError('too large')
        event = json.loads(raw.decode('utf-8'))
        if not isinstance(event, dict): raise ValueError('not an object')
        marked = True
        if event.get('hook_event_name') == 'SessionStart': _mark('start'); return 0  # only that Claude started: not that a tool was checked
        _mark('tool', event.get('tool_use_id'))
        data = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else {}
        _TOOL_USE[0] = str(event.get('tool_use_id') or '')[:100]  # so the record of this call can say the user allowed it
        allowed, why = decide(event.get('tool_name'), data, str(event.get('cwd') or ''))
        if allowed and os.environ.get('ZOOK_GATE_DEFER') == '1': return 0  # a read-only reply: Claude's own rules decide what is inside the folders
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'allow' if allowed else 'deny',
                                                 'permissionDecisionReason': 'Zook 的安全檢查允許了這次動作。' if allowed else why}}, ensure_ascii=False))
        return 0
    except Exception:
        if not marked:  # it did run, and refuses: for which call is only known when a too large event can be read whole
            try: call = call_name(json.loads(raw + sys.stdin.buffer.read(16 * MAX_INPUT))['tool_use_id'])
            except Exception: call = ''
            _mark('tool' if call else 'unread', call)  # unread stands in for no call's check (gate.py)
        sys.stderr.write('Zook 的安全檢查出錯，所以擋下了這個動作。請直接告訴使用者。\n')
        return 2


_load('zook_gate_shell.py')  # where a command runs and what it reads: cd, variables, xargs -a (queue #293)
_load('zook_gate_read.py')  # settings, launchers, options and variables taken apart; the folder each command runs in
_load('zook_gate_script.py')  # a script file the command runs is read as the line would be (PR #164)
_load('zook_gate_heredoc.py')  # a here-document's program or file is one action (#415)
_load('zook_gate_outer.py')  # the shell's own lines, here-documents' text and comments left out (#443, #444)
_load('zook_gate_google.py')  # the built-in Google tools' drafts and Sheet writes (#409)
_load('zook_gate_paths.py')  # keys behind a wildcard or /System/Volumes/Data, files run by themselves (#436, #439, #441)
_load('zook_gate_acts.py')  # git, gh, curl, uploads, a command handed on as text, a file emptied
_load('zook_gate_keys.py')  # key files by a bare name, inside what is searched, in another version, in code
_load('zook_gate_card.py')  # what a card names: which files, which computer, which way, what runs there
_load('zook_gate_services.py')  # services and databases, tokens shown, a CLI's own settings, scripts looked at again

if __name__ == '__main__':
    sys.exit(main())
