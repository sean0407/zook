# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load): a script file a command runs (bash x.sh, python3 x.py, ./x.sh) is read
as the line would be, since what it does is in the file, not the line (review of PR #164)."""

SYSTEM_PROGRAMS = ('/bin/', '/sbin/', '/usr/bin/', '/usr/sbin/', '/usr/libexec/', '/System/')  # macOS's own, sealed: not written by a Bot
BINARY_MAGIC = (b'\x7fELF', b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xfe\xed\xfa')
SHELL_VALUED = {'-o', '+o', '-O', '+O'}  # bash -o pipefail: an option's name, never a file


def _script_file(name, word, args, whole, depth):
    """A script file the command runs (bash x.sh, source x.sh, python3 x.py, deno run x.ts, ./x.sh): what it does is in the file, not
    the line, so the file is read as the line would be. The script is the first word that is a file there (options, their values and
    subcommands such as run are not); a file named twice in the line (it may be written by this same line before it runs), one Zook
    cannot read, or one too big, is asked."""
    shell = name in SHELLS or name in ('source', '.')
    if name in SHELLS | INTERPRETERS | {'source', '.'} or re.fullmatch(r'python[23]?(\.\d+)?', name):
        after = args[args.index('--') + 1:] if '--' in args else []  # after --, every word is a name, even one starting with -
        args = args[:args.index('--')] if '--' in args else args
        if not shell and (any(a in INLINE_FLAGS and (a != '-r' or name == 'php') for a in args) or '-m' in args): return []  # node -r loads a file
        if name in SHELLS and any(re.fullmatch(r'-[a-zA-Z]*c[a-zA-Z]*', a) for a in args): return []
        if name in SHELLS and any(re.fullmatch(r'-[a-zA-Z]*n[a-zA-Z]*', a) for a in args): return []  # bash -n: read, never run
        if shell:  # the script is the first word that is a file; what follows it are its arguments
            words, skip = [], False
            for a in args:
                if skip: skip = False; continue
                if a in SHELL_VALUED: skip = True; continue
                if a != '--' and not a.startswith(('-', '+')): words.append(a)
        else:  # every word that is a file: the script, and what --require, --import, -r … load and run with it (a data file is read too)
            words = [a.split('=', 1)[1] if a.startswith('-') else a for a in args if not a.startswith(('-', '+')) or a.startswith('-') and '=' in a]
        words += after
    elif '/' in word and not _expand(word).startswith(SYSTEM_PROGRAMS): words = [word]  # ./x.sh, ~/bin/tool, /usr/local/bin/tool
    else: return []
    folders, found = _line_folders(whole), []
    for path in words:
        if set(path) & set('$`*?[]{}') or GLUED in path: return [_hit('unclear', '（要執行的腳本是變數）')]
        full = _expand(path)
        if whole.count(os.path.basename(full)) > 1: return [_hit('unclear', '（腳本 %s 在同一行裡可能先被寫過）' % _word(path))]
        if os.path.isabs(full): places = [full]
        elif folders is None: return [_hit('unclear', '（看不出要執行哪個腳本：%s）' % _word(path))]
        else: places = list(dict.fromkeys(os.path.join(f, full) for f in folders))
        there = [p for p in places if os.path.isfile(p)]
        if not there:
            if any(os.path.lexists(p) and not os.path.isdir(p) for p in places): return [_hit('unclear', '（腳本 %s 讀不到）' % _word(path))]
            continue  # not a file: an option's value, a subcommand (deno run), or a script that is not there and fails
        for place in there:
            try:
                if os.path.getsize(place) > 512 * 1024: found.append(_hit('unclear', '（腳本 %s 太大，讀不完）' % _word(path))); continue
                with open(place, 'rb') as f: data = f.read()
            except OSError: found.append(_hit('unclear', '（腳本 %s 讀不到）' % _word(path))); continue
            if data.startswith(BINARY_MAGIC) and not shell and name not in INTERPRETERS: continue  # a built program: not readable as a script
            text = data.decode('utf-8', 'replace')
            first = text.split('\n', 1)[0]
            if shell or first.startswith('#!') and re.search(r'\b(?:ba|z|k|da|fi)?sh\b', first) and not re.search(r'python|node|perl|ruby|php|osascript|deno|bun', first):
                found += command_boundaries(text, depth + 1)
            elif _own_file(place) and _own_line(whole): found += _own_code(text, name, whole, '腳本 %s' % _word(path))  # #411: the Bot's own, just written
            elif CODE_HINTS.search(text): found.append(_hit('unclear', '（腳本 %s 的程式碼可能刪檔、對外送出或讀取金鑰）' % _word(path)))
        if shell or '/' in word and name not in INTERPRETERS: return found  # a shell runs the first file; the rest are its arguments
    return found


# ---- #411 (the user's choice, 2026-12-06): a program the Bot wrote itself during this reply, in its own workspace, is not asked
# about for its words alone. What it plainly does outside the workspace still is: deleting or moving files there (a path written
# out, from the home folder or the environment, or relative to a folder outside it), sending out, keys and passwords, and running
# other programs. A program whose names are hard to read off its text (built, loaded, or taken from its own place or from data) is
# read as before. Not a sandbox: a list of words, as the rest of this gate.
OWN_RUN = re.compile(r'\b(?:os\.(?:system|popen|exec\w*|spawn\w*|fork\w*|posix_spawn\w*|startfile)|subprocess|child_process|execSync|spawnSync|IO\.popen|do shell script|pty|Popen|pexpect|plumbum|NSTask)\b|'
                     r'\b(?:system|exec\w*|eval|popen|spawn\w*|fork)\s*\(|shell\s*=\s*True|Deno\.(?:run|Command)|Bun\.(?:spawn|\$)|Runtime\.getRuntime|ProcessBuilder|%x\s*[({\[]|\bqx\s*[({\[/|]', re.I)
OWN_SEND = re.compile(r'\b(?:requests|httpx|aiohttp|urllib\d?|urlopen|http\.client|http\.server|smtplib|ftplib|imaplib|poplib|telnetlib|xmlrpc|paramiko|socket\w*|ssl|'
                      r'XMLHttpRequest|websocket\w*|axios|curl|webbrowser|sendBeacon|grpc|boto\w*|dgram|open_connection|create_connection)\b|'
                      r'require\s*\(\s*[\'"](?:node:)?(?:https?2?|net|tls|dgram|dns)[\'"]|\bfrom\s+[\'"](?:node:)?(?:https?2?|net|tls|dgram|dns)[\'"]|\bimport\s+(?:ssl|socket)\b|'
                      r'\bfetch\s*\(|Net::|LWP|URLSession|NSURL|\w+://', re.I)
OWN_SECRET = re.compile(r'keyring|Keychain|\.ssh\b|\.aws\b|\.env\b|\.netrc|\.config\b|id_rsa|id_ed25519|password|passwd|security\s+find|\.gnupg|\.docker|'
                        r'\.npmrc|\.pypirc|\.kube|\.codex|\.claude|\.grok|\.gemini|\.cursor|cookies|login data|_history|accounts\.json|credential|token|secret|'
                        r'Library/Application Support', re.I)
# places the program does not write out: the home folder, the environment, the arguments and input it is given, what it reads
OWN_WIDE = re.compile(r'expanduser|Path\.home|homedir|os\.environ|getenv|process\.env|ENV\[|\$HOME|chdir|\bglob\b|\bcwd\b|NSHomeDirectory|'
                      r'\bargv\b|\bARGV\b|\$ARGV|stdin|STDIN|\binput\s*\(|readline|fileinput|\.read(?:lines?)?\s*\(|read_text|readFile|<STDIN>|'
                      r'os\.sep\b|\.anchor\b|symlink|readlink|\bln\s+-s', re.I)
# what makes a program's names and calls hard to read off its text (built names, loaded code, paths from its own place or data):
# such a program is read as before #411, by its words
OWN_OBSCURE = re.compile(r'__import__|importlib|runpy|getattr|setattr|globals\s*\(|locals\s*\(|vars\s*\(|__builtins__|__dict__|\bcompile\s*\(|ctypes|cffi|'
                         r'marshal|pickle|shelve|\bchr\s*\(|\bord\s*\(|\bbytes\s*\(|bytearray|fromhex|unhexlify|\bb64|base64|codecs|rot13|\.decode\s*\(|'
                         r'fromCharCode|Buffer\.from|\batob\b|\bbtoa\b|\\x[0-9a-f]{2}|\\u[0-9a-f]{4}|\\[0-7]{3}|\[\s*::\s*-1\s*\]|reversed\s*\(|reverse\s*\(|'
                         r'__file__|__dirname|__filename|import\.meta|dirname|\.parents?\b|getcwd|pardir|abspath|realpath|resolve\s*\(|\bjson\b|yaml|toml|'
                         r'\bcsv\b|sqlite|\.loads?\s*\(|require\s*\(\s*[^\'"\s)]|\bimport\s*\(|\bFunction\s*\(|\bvm\b|worker_threads|'
                         r'from\s+(?:os|shutil)\s+import', re.I)  # from os import system as s: the call no longer says what it is
# the only modules an own program may use: files, office documents, numbers and text. Any other (a network or browser library, a
# shell helper, a local module, an attachment) makes it read as before.
OWN_PY_MODULES = {'os', 'shutil', 'pathlib', 'openpyxl', 'xlsxwriter', 'docx', 'pptx', 'reportlab', 'PIL', 'pandas', 'numpy', 'datetime',
                  'time', 'calendar', 'math', 'decimal', 'fractions', 'statistics', 'random', 're', 'string', 'textwrap', 'collections',
                  'itertools', 'functools', 'operator', 'typing', 'dataclasses', 'enum', 'uuid', 'copy', 'pprint', 'unicodedata', 'zoneinfo',
                  '__future__'}
OWN_JS_MODULES = {'fs', 'path', 'fs/promises', 'exceljs', 'xlsx', 'docx', 'pptxgenjs', 'pdfkit', 'pdf-lib'}
OWN_PY_IMPORT = re.compile(r'(?:^|[;:])\s*(?:import\s+([\w., ]+)|from\s+([\w.]+)\s+import\b)', re.M)
OWN_JS_IMPORT = re.compile(r"""\brequire\s*\(\s*['"`]([^'"`]*)['"`]|\bfrom\s+['"]([^'"]*)['"]|\bimport\s+['"]([^'"]*)['"]""")
OWN_MORE = re.compile(r'path\.sep|\bsep\b|curdir|pardir|getuid|getpw|pw_dir|expandvars|tempfile|tmpdir|gettempdir|\bsys\b|breakpoint|'
                      r'%c|\{[^{}]*:c\}|[\'"]\s*\[|(?<!path)(?<!os)\.(?:replace|strip|lstrip|rstrip|removeprefix|removesuffix|split|rsplit|partition|'
                      r'rpartition|translate|format|join|center|ljust|rjust|zfill|expandtabs|swapcase|casefold|upper|lower|title|capitalize)\s*\(|'
                      r'\beval\b|\bFunction\b|globalThis|\bmodule\b|require\.|process\.(?!exit\b|stdout\b|stderr\b)|\bos\.kill', re.I)


def _own_modules(text, name):
    """Whether the program is Python or Node and uses only the modules above."""
    if re.fullmatch(r'python[23]?(\.\d+)?', name):
        for m in OWN_PY_IMPORT.finditer(text):
            names = [m.group(2)] if m.group(2) else [w.split()[0] for w in m.group(1).split(',') if w.strip()]
            if any(n.split('.')[0] not in OWN_PY_MODULES for n in names): return False
        return True
    if name in ('node', 'nodejs'):
        found = [next(g for g in m.groups() if g is not None) for m in OWN_JS_IMPORT.finditer(text)]
        return all(re.sub(r'^node:', '', n) in OWN_JS_MODULES for n in found)
    return False


OWN_TICKS = ('perl', 'ruby', 'php')  # where `…` runs a command; in Python and JavaScript it is only text
OWN_LITERAL = re.compile(r'"((?:\\.|[^"\\\n])*)"|\'((?:\\.|[^\'\\\n])*)\'|`([^`]*)`')


def _own_workspace():
    """This Bot's workspace, from the scratch folder Zook named for this reply (ZOOK_SCRATCH), and when the reply began; or ('', None)."""
    own = os.environ.get('ZOOK_SCRATCH', '')
    try: since = float(os.environ.get('ZOOK_REPLY_SINCE') or '')
    except ValueError: since = None
    if not own.endswith('/.zook-scratch') or since is None or since != since: return '', None
    return os.path.realpath(os.path.dirname(own)), since


def _within(path, folder):
    try: return os.path.commonpath([path, folder]) == folder
    except ValueError: return False


def _own_file(place):
    """A regular file in this Bot's workspace, changed during this reply, and not one Zook put there (attachments, group files)."""
    ws, since = _own_workspace()
    if not ws: return False
    real = os.path.realpath(place)
    if not _within(real, ws) or _within(real, os.path.join(ws, 'attachments')): return False
    try: info = os.stat(real)
    except OSError: return False
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_mtime >= since and not _copy_of_attachment(real, info, ws)  # a hard link may be an attachment


def _copy_of_attachment(real, info, ws):
    """Whether the file is the same as one Zook put in the attachments folder (copied, not written by the Bot)."""
    try:
        mine = None
        for top, _, names in os.walk(os.path.join(ws, 'attachments')):
            for n in names:
                other = os.path.join(top, n)
                if os.path.getsize(other) != info.st_size: continue
                if mine is None:
                    with open(real, 'rb') as f: mine = f.read()
                with open(other, 'rb') as f:
                    if f.read() == mine: return True
    except OSError: return True
    return False


def _own_line(whole):
    """Whether the line runs the program as written: no PATH, PYTHONPATH, NODE_OPTIONS and the like set for it, and no option that
    loads other code (python -X, node -r / --require / --import / --loader)."""
    if re.search(r'(?:^|[\s;&|(])(?:export\s+|env\s+(?:-\S+\s+)*)?(?:PATH|PYTHON\w*|NODE_\w+|LD_\w+|DYLD_\w+|PERL\w*|RUBY\w*|BASH_ENV|ENV|DENO_\w+|BUN_\w+)=', whole): return False
    return not re.search(r'(?:^|\s)(?:-X|-r|--require|--import|--loader|--experimental-loader|-I\S*|-M\S*)(?=\s|=|$)', whole)


def _own_code(text, name, whole, what):
    """The boundaries of the Bot's own program: only what it plainly does outside its workspace."""
    ws, _ = _own_workspace()
    code, text = text, text.replace(ws, '/WS').replace(os.path.dirname(os.environ.get('ZOOK_SCRATCH', '')) or ws, '/WS') if ws else text  # its folder's name is no word
    if not _own_modules(text, name) or OWN_OBSCURE.search(text) or OWN_MORE.search(text) or \
            any(re.fullmatch(r'[./]+', g) or '..' in g for m in OWN_LITERAL.finditer(text) for g in m.groups() if g is not None):
        return [_hit('unclear', '（%s 可能刪檔、對外送出或讀取金鑰）' % what)] if CODE_HINTS.search(text) else []  # as before #411
    found = []
    if OWN_RUN.search(text) or name in OWN_TICKS and '`' in text: found.append(_hit('unclear', '（%s 會執行其他程式）' % what))
    if OWN_SEND.search(text): found.append(_hit('send', '（%s 的程式碼會連網或寄信）' % what))
    if OWN_SECRET.search(text): found.append(_hit('secret', '（%s 的程式碼提到金鑰或密碼）' % what))
    if CODE_HINTS.search(text) and not found and not _own_inside(code, whole, ws):
        found.append(_hit('delete', '（%s 可能刪除或搬動工作資料夾以外的檔案）' % what))
    return found


OWN_CHDIR = re.compile(r'\b(?:os\.chdir|process\.chdir|Dir\.chdir)\s*\(\s*(?:"([^"\\\n]*)"|\'([^\'\\\n]*)\')\s*\)')


def _own_chdir(text, folder, ws):
    """The folder a program first goes into, when that is the first thing it does to files: os.chdir("<a folder in the workspace>")
    written out, before any word that deletes or moves, and the only chdir in it; else ''."""
    m = OWN_CHDIR.search(text); hint = CODE_HINTS.search(text)
    if not m or len(re.findall(r'chdir', text)) != 1 or hint and hint.start() < m.start(): return ''
    place = os.path.realpath(os.path.join(folder, _expand(m.group(1) if m.group(1) is not None else m.group(2))))
    return place if _within(place, ws) else ''


def _own_inside(text, whole, ws):
    """Whether every place the program names is in the workspace: the folders the line runs in (relative names land there), and
    each written-out path; nothing taken from the home folder or the environment."""
    folders = _line_folders(whole)
    if not ws or folders is None: return False
    moved = _own_chdir(text, folders[0], ws)
    if moved: folders, text = [moved], OWN_CHDIR.sub('', text, count=1)  # it first goes into its workspace: names are from there
    if not all(_within(os.path.realpath(_expand(f)), ws) for f in folders): return False
    if OWN_WIDE.search(text): return False
    for m in OWN_LITERAL.finditer(text):  # each written-out name, resolved as the program would (a link in the workspace may lead out)
        s = next(g for g in m.groups() if g is not None)
        if not s or '\0' in s or len(s) > 1024: continue
        if s.startswith('$') or not _within(os.path.realpath(_expand(s if os.path.isabs(_expand(s)) else os.path.join(folders[0], s))), ws): return False
    return True


OWN_FEED = re.compile(r"""^(?P<head>(?:.*?(?:&&|\|\||;)\s*)?)(?P<prog>[\w./-]+)(?P<opts>(?:\s+-[\w-]*)*)\s+<<[ \t]*(?:'(?P<q>[A-Za-z_][\w-]*)'|"(?P<d>[A-Za-z_][\w-]*)")\s*$""")


def _own_prog(prog):
    """The interpreter by name, or from the usual places; not a program of the same name somewhere else."""
    return '/' not in prog or os.path.dirname(prog) in ('/usr/bin', '/bin', '/usr/local/bin', '/opt/homebrew/bin')


def _plain_prefix(text):
    """Whether the shell surely reads the interpreter as a command: what comes before it (since the start, or since the last program
    taken out) has no comment, quote left open, other here-document, or anything the shell expands or escapes."""
    if re.search(r'[#`\\$(){}<>|]|<<', text): return False
    try: shlex.split(text)
    except ValueError: return False
    for part in re.split(r'&&|;|\n', text):  # cd, mkdir, ls, pwd, echo and printf only: nothing that can change what python3 means
        words = shlex.split(part)
        if words and words[0] not in ('cd', 'mkdir', 'ls', 'pwd', 'echo', 'printf', 'true'): return False
    return True


def _own_heredocs(command):
    """(the line with each program fed to Python, Node and the like through a quoted here-document taken out, [their boundaries]).
    python3 - <<'PY' … PY is the Bot's own program written in this reply: read as a program (_own_code), not as shell lines. Only
    a quoted marker (nothing in it is expanded by the shell), alone on its line after the interpreter and its options; anything else
    is left as it was, and asked as before."""
    if not _own_workspace()[0] or '<<' not in command or not _own_line(command): return command, []
    lines, out, programs, i, start = command.split('\n'), [], [], 0, 0
    while i < len(lines):
        m = OWN_FEED.match(lines[i])
        name = os.path.basename(m.group('prog')) if m else ''
        if m and (name in ('node', 'nodejs') or re.fullmatch(r'python[23]?(\.\d+)?', name)) and _own_prog(m.group('prog')) \
                and _plain_prefix('\n'.join(lines[start:i] + [m.group('head')])):
            marker = m.group('q') or m.group('d')
            end = next((k for k in range(i + 1, len(lines)) if lines[k] == marker), None)
            if end is not None:
                out.append('%s%s%s -c \'\'' % (m.group('head'), m.group('prog'), m.group('opts')))
                programs.append((name, '\n'.join(lines[i + 1:end]))); i = start = end + 1; continue
        out.append(lines[i]); i += 1
    if not programs: return command, []
    line = '\n'.join(out)
    return line, [hit for name, body in programs for hit in _own_code(body, name, line, '%s 的程式碼' % _word(name))]
