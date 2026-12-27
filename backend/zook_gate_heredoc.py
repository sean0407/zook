# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load), queue #415: the text of a here-document handed to a program
(python3 - <<'PY') or written to a file (cat > f <<'END') is that program's or that file's, never lines of this shell. Its lines
that read oddly as shell count as one 「無法判讀」, not one each (twenty openpyxl cells were twenty, and refused); what the text
itself may do (delete, send out, run commands, touch keys) is asked as such, never as 無法判讀. Only when it is read for sure:
otherwise the line is read exactly as main reads it. A card made short enough only this way is never answered by 「總是同意」."""

OWN_TEXT = re.compile(r'''<<(-?)[ \t]*(?:'([\w.-]+)'|"([\w.-]+)"|(\\?)([\w.-]+))(?=[\s;&<>]|$)''')
OWN_PROGRAMS = SYSTEM_PROGRAMS + ('/usr/local/bin/', '/opt/homebrew/bin/')
AROUND = {'cd', 'mkdir', 'echo', 'printf', 'ls', 'pwd', 'true', 'qlmanage', 'file', 'unzip', 'zipinfo', 'soffice', 'libreoffice', 'sips',
          'wc', 'stat', 'du', 'textutil', 'pdftotext', 'mdls', 'shasum', 'md5'}  # what may sit beside a file written: looks at it, never runs it
WRITTEN = re.compile(r'(?i)[^/]*[^./][^/]*\.(?:py|js|mjs|cjs|ts|rb|pl|php|lua|r|swift|csv|tsv|txt|md|json|html|css|xml|svg|ya?ml)')  # a plain file: never .zshrc, Makefile, x.sh, x.command
PROGRAM_FILE = re.compile(r'(?i)\.(?:py|js|mjs|cjs|ts|rb|pl|php|lua|r|swift)$')
# on a line of the shell around it: what may hand the text on to a shell, run the file written, or make the program's name another
# program (a function, an alias, PATH, a grouping whose output is piped): then nothing is taken as one action
NOT_SURE_LINE = re.compile(r'''[\\`#|(){}=$*?\[\]]|(?:^|[\s;&])(?:(?:[^\s;&]*/)?(?:sh|bash|zsh|dash|ksh|fish|csh|tcsh)|eval|source|\.|exec|alias|function|hash|enable|command|builtin|xargs|parallel|env|sudo|doas|osascript|chmod)(?=[\s;&]|$)''')
CODE_UNSURE = re.compile(r'''\b(?:exec|eval|compile|getattr|setattr|__import__|importlib|globals|locals|vars|Function|b64decode|a85decode|unhexlify|fromhex|marshal|pickle|ctypes|cffi|codecs)\b|\brequire\s*\(\s*[^'"\s]|\bimport\s*\(|\\x[0-9a-fA-F]{2}|\\u[0-9a-fA-F]{4}|\\[0-7]{3}|\bchr\s*\(|\[::-1\]|`|sys\.modules|__subclasses__|__builtins__|__dict__|\brunpy\b|\b(?:os|posix|nt|shutil|subprocess|pathlib|sys|socket|http|urllib|xmlrpc|asyncio|ssl)\s+as\b|=[ \t]*(?:\([ \t]*)?(?:os|posix|nt|shutil|subprocess|pathlib|sys|socket|http|urllib|xmlrpc|asyncio|ssl|requests)\b(?![ \t]*\.)|\(\s*(?:os|posix|nt|shutil|subprocess|pathlib|sys|socket|http|urllib|xmlrpc|asyncio|ssl)\s*\)\s*\.|__getattr|getattribute|\brequire\s*\(\s*['"][^'"]*['"]\s*\+|\w\s+\.\s*[A-Za-z_]|\w\.\s+[A-Za-z_]|\\\n''')
CODE_DELETE = re.compile(r'''rmtree|\b(?:os|posix|nt)\.(?:remove|unlink|rmdir|removedirs|rename|renames|replace|truncate)\b|\.(?:unlink|rmdir|rename|truncate)\s*\(|\.replace\s*\((?![^()]*,)|shutil\.move|send2trash|\btrash\b|\brm\b|\brmdir\b|\bunlink\b|\bmv\b|rmSync|rmdirSync|unlinkSync|renameSync|\bfs\.(?:rm|rmdir|unlink|rename|promises)|rm_rf|remove_entry|File\.delete|FileUtils|Deno\.remove|remove_(?:file|dir)|Remove-Item|removeItem|\bdelete\b|truncate|file\.remove''', re.I)
FROM_IMPORT = re.compile(r'\bfrom\s+(os|posix|nt|shutil|pathlib)\s+import\s*([\w \t,*()]+)')  # what a from-import brings in, read once (linear)
FROM_DELETE = re.compile(r'\b(?:remove|unlink|rmdir|removedirs|rename|renames|replace|truncate|rmtree|move)\b|\*')
FROM_RUN = re.compile(r'\b(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*|fork\w*)\b|\*')
DELETE_CALL = re.compile(r'''(?:rmtree|\b(?:os|posix|nt)\.(?:remove|unlink|rmdir|removedirs)|send2trash|unlinkSync|rmSync|rmdirSync|\bfs\.(?:rm|unlink|rmdir))\s*\(\s*['"]([^'"\n]+)['"]\s*[,)]|Path\(\s*['"]([^'"\n]+)['"]\s*\)\s*\.(?:unlink|rmdir)\s*\(''')
CODE_SEND = re.compile(r'''urlopen|urllib|urlretrieve|\brequests\b|httpx|aiohttp|http\.client|httplib|\b(?:https?|ftp|wss?)://|\bsocket\b|smtplib|ftplib|telnetlib|imaplib|poplib|paramiko|sftp|boto|webbrowser|\bfetch\s*\(|XMLHttpRequest|WebSocket|\bnet\.|\bhttps?\.(?:get|request)|\bcurl\b|\bwget\b|\bscp\b|(?<!\.)\bssh\b|\brsync\b|Net::|LWP|open-uri|Faraday|\bfrom\s+(?:http|urllib|socket|ssl|asyncio|email)\b|HTTPS?Connection|open_connection|create_connection|xmlrpc|jsonrpc|ServerProxy|grpc|\bzmq\b|pycurl|mechanize|selenium|playwright|urllib3|\bftp\b|['"]//[\w-]''', re.I)
CODE_RUN = re.compile(r'''subprocess|posix_spawn|\b(?:os|posix|nt)\.(?:system|popen|exec\w*|spawn\w*|fork\w*|posix_spawn\w*)|\bpty\b|child_process|execSync|execFile|spawnSync|\bspawn\s*\(|IO\.popen|\bsystem\s*\(|%x|Open3|do shell script|Deno\.(?:run|Command)|Bun\.(?:spawn|\$)|\bPopen\b|multiprocessing|create_subprocess|NSTask|ProcessBuilder|getRuntime|\bsystem\s+['"%]|\bqx\b|\bProcess\s*\(|\b(?:exec[lv]\w*|spawn[lv]\w*|fork|popen|passthru|proc_open|shell_exec|pcntl_exec)\b|pexpect|\bimport\s+sh\b|\bexec\b|\bopen\s*\((?:[ \t]*\w+[ \t]*,)?[ \t]*['"][^'"\n]*\|''', re.I)
CODE_SECRET = re.compile(r'''\.ssh\b|\.aws\b|\.gnupg|\.config/gh|\.netrc|\.docker|\.kube|\.npmrc|\.pypirc|git-credentials|Keychain|keyring|\bsecurity\b|id_rsa|id_ed25519|id_ecdsa|id_dsa|\.pem\b|\.p12\b|\.env\b|password|passwd|credential|secret|token|api[_-]?key|private[_-]?key|cookie|Login Data|\.key\b|auth\.json|oauth_creds|service-account|\.(?:codex|gemini|grok|claude|cursor)/''', re.I)
CODE_STARTUP = re.compile(r'''\.(?:zshrc|zprofile|zshenv|zlogin|zlogout|bashrc|bash_profile|bash_login|profile|cshrc|tcshrc|kshrc|inputrc)\b|Launch(?:Agents|Daemons)|LoginItems|StartupItems|crontab|\.plist\b''')
CODE_HOME = re.compile(r'''expanduser|expandvars|Path\.home|homedir|os\.environ|getenv|\bENV\b|process\.env|\$HOME|(?<![\w~])~(?=/|['"]|$)''', re.M)


def _quote_map(text):
    """For each place in the text (and its end), whether it is inside '…' or "…", as _in_quotes reads it: in one pass, never once per place."""
    out, quote = [], ''
    for c in text:
        out.append(bool(quote)); quote = ('' if quote == c else quote) if quote else c if c in '\'"' else ''
    return out + [bool(quote)]


def _heredoc_owner(line, op):
    """(the program or 'cat', the file it writes) when the here-document at op is a program's (python3 -, node) or a file's
    (cat > f): on one simple command that does nothing else with it; None when not, or when that cannot be told for sure."""
    quoted = _quote_map(line)
    seps = [j for j, c in enumerate(line) if c in ';&' and not quoted[j] and not (c == '&' and (line[j - 1:j] in ('<', '>') or line[j + 1:j + 2] == '>'))]
    start = max([j + 1 for j in seps if j < op.start()] or [0]); end = min([j for j in seps if j >= op.end()] or [len(line)])
    text = line[start:op.start()] + ' ' + line[op.end():end]
    if '<<' in text: return None
    parts, clear = _split(text)
    if not clear or len(parts) != 1: return None
    words, read, written = _redirects(parts[0]); stripped = _strip(words)
    if not stripped or read or words != stripped or '/' in stripped[0] and not stripped[0].startswith(OWN_PROGRAMS): return None  # VAR=… python3, ./python3: another program
    for w in written:  # > /dev/tcp/…: out to the network; a file named twice on the line (run, sourced) is not only written
        full = _expand(w)
        if set(w) & set('$`*?[]{}') or '..' in w or full.startswith('//') or full != '/dev/null' and any(x.lower().startswith('/dev') for x in (full, os.path.realpath(full) if os.path.isabs(full) else '')): return None
        if not WRITTEN.fullmatch(os.path.basename(full)) or re.search(r'/\.git/|/Launch(?:Agents|Daemons)/|/\.config/|/\.ssh/', full): return None  # .zshrc, Makefile, a hook: run later by something else
        if not _NOTE[0] and sum(x.count(os.path.basename(full)) for x in _OUTER[0]) > 1 and not _run_by_program(os.path.basename(full)): return None
    prog, args = os.path.basename(stripped[0]), stripped[1:]
    if prog == 'cat': return ('cat', written[0]) if not args and len(written) == 1 and '&' not in text else None  # cat >&1 > f: to the output too
    program = prog in INTERPRETERS or re.fullmatch(r'python[23]?(\.\d+)?', prog)
    ok = program and prog not in SHELLS and prog != 'osascript' and all(a.startswith('-') for a in args) and not any(a in INLINE_FLAGS or a == '-m' for a in args)
    return (prog, written[0] if written else '') if ok else None


_NOTE = ['']  # the file, while a line that only writes it with cat > f <<'END' is read as one action (#461): _written_alone has read every other command
_OUTER = [[]]  # the lines of the shell around the here-documents of the line being read


def _run_by_program(name):
    """Every other place the file written is named on the line is a program run by an interpreter (cat > b.py <<'EOF' … && python3 b.py):
    its text is that program's, read as such; never a shell (sh b.sh, source, .), never written twice or read another way."""
    writes = 0
    for line in _OUTER[0]:
        for part in _split(line)[0]:
            if not any(name in w for w in part): continue
            words, read, written = _redirects(part); stripped = _strip(words)
            if any(os.path.basename(_expand(w)) == name for w in written): writes += 1; continue
            prog = os.path.basename(stripped[0]) if stripped else ''
            program = (prog in INTERPRETERS or re.fullmatch(r'python[23]?(\.\d+)?', prog)) and prog not in SHELLS and prog != 'osascript'
            if not program or read or written or words != stripped or name in stripped[0] or not any(os.path.basename(_expand(w)) == name for w in stripped[1:]): return False
    return writes == 1


def _program_texts(command):
    """(the line without the text of each here-document, its marker line kept; [(program or 'cat', file written, its text)]) when
    every here-document on it is a program's or a file's; None when there is none, or the line cannot be read for sure (see
    NOT_SURE_LINE, quotes over lines, a marker not ended or ended only as main reads it, <<PY whose text has $ or `): then the
    whole line is read as main reads it."""
    lines, out, i, owned, spans = command.split('\n'), [], 0, [], []
    while i < len(lines):  # the lines of the shell, every here-document's text left out
        line = lines[i]; out.append(line); i += 1
        if NOT_SURE_LINE.search(re.sub(r'<<-?[ \t]*\\(?=[\w.-])', '<<', line)) or re.search(r'(?:^|[;&])\s*[^\s;&<>]*/', line) or _quote_map(line)[-1]: return None  # ./x.sh, /tmp/python3: another program
        ops, j, quoted = [], 0, _quote_map(line)
        while True:
            j = line.find('<<', j)
            if j < 0: break
            if line[j + 2:j + 3] == '<' or line[j - 1:j] == '<': j += 3; continue  # <<< 'text': not a here-document
            m = OWN_TEXT.match(line, j)
            if not m or quoted[j] or len(ops) >= 8: return None  # many on one line: as main
            ops.append(m); j = m.end()
        for m in ops:  # each one's text follows in turn, from the next line to the line holding only its marker
            word = next(g for g in m.groups()[1:] if g and g != '\\')
            end = next((k for k in range(i, len(lines)) if (lines[k].lstrip('\t') if m.group(1) else lines[k]) == word), None)  # its first end only:
            ends = [end] if end is not None else []  # linear over many here-documents
            if not ends or any(lines[k].strip() == word for k in range(i, ends[0])): return None  # not ended, or main ends it before bash
            body = lines[i:ends[0]]
            if not (m.group(2) or m.group(3) or m.group(4)) and any(set(x) & set('$`\\') for x in body): return None  # <<PY: $ and ` in it are the shell's
            owned.append((line, m, body)); spans.append((i, ends[0])); out.append(lines[ends[0]]); i = ends[0] + 1
    if not any(body for _, _, body in owned): return None
    _OUTER[0] = [x for x in out]
    try: who = [_heredoc_owner(line, m) for line, m, _ in owned]
    finally: _OUTER[0] = []
    if None in who: return None
    if not _NOTE[0] and any(w[0] == 'cat' and not PROGRAM_FILE.search(w[1] or '') for w in who): return None  # a note, a list,
    # a page written (cat > report.md): never run, read exactly as main (its words are no program's)
    if not _NOTE[0] and any(w[0] == 'cat' for w in who):  # a file written: every other command only looks at it or is an interpreter (make, open, at, git: as main);
        for line in [x for k, x in enumerate(lines) if not any(a <= k <= b for a, b in spans)]:  # every other command on the line: only cd, mkdir, echo … or a program run by an interpreter (make, open, at, git: as main)
            for part in _split(line)[0]:
                stripped = _strip(_redirects(part)[0]); prog = os.path.basename(stripped[0]) if stripped else ''
                if prog == 'cat' and any(w.startswith('<<') and not w.startswith('<<<') for w in part): continue  # its own here-document (open x --args '<''<' is not)
                if part and not (prog in AROUND or (prog in INTERPRETERS or re.fullmatch(r'python[23]?(\.\d+)?', prog)) and prog not in SHELLS and prog != 'osascript'): return None
    return '\n'.join(out), [(w[0], w[1], body) for w, (_, _, body) in zip(who, owned)]  # a program's text (python3 -): nothing else on the line reads it


CELL_DOLLAR = re.compile(r'\$(?=[A-Z]{1,3}\$?\d)|(?<=[A-Z])\$(?=\d)')  # a cell's $ in an Excel formula: $B2, $A$1, B$2
SHELL_FILLS = re.compile(r'''expandvars|environ|getenv|Template|substitute|envsubst|format_map|\bsh\b|bash|zsh|osascript|getoutput|getstatusoutput|\.replace\s*\(|\.format\s*\(|\bsub\s*\(|%\s*[({\w]''')
PLAIN_PY = re.compile(r'''[ \t]*(?:(?:cd|mkdir[ \t]+-p)[ \t]+(?:[\w./~@+,:=-]+|'[^'\n]*'|"[^"$`\\\n]*")[ \t]*&&[ \t]*)*'''
                      r'''python[23]?(?:\.\d+)?(?:[ \t]+-)?[ \t]+<<-?[ \t]*(?:'[\w.-]+'|"[\w.-]+")[ \t]*''')  # a plain line handing the text to Python
PATHLIKE = re.compile(r'''(?:^|[\s=(,])[/~]|/\.|\.[A-Za-z]|~|/[\w.-]+/''')  # a string naming a place: /Users/…, ~/…, a/.ssh, x.pem
LEAD_LINE = re.compile(r'''[ \t]*(?:(?:cd|mkdir[ \t]+-p)[ \t]+(?:[\w./~@+,:=-]+|'[^'\n]*'|"[^"$`\\\n]*")[ \t]*&&[ \t]*)*''')  # blank, or cd … && only
LIKE_FORMULA = '%s（可能只是 Excel 公式裡的 $B2 這類儲存格，請確認）' % LABELS['secret']


_FOLD = [None, ()]  # (the line, the places of its keys said as maybe a formula) as the card's words read it: the measured reading folds the same


def _formula_words(command, found):
    """main's hits, every kind kept: the keys main asked only for where a variable points, when that variable is a cell's $ of an Excel
    formula ('=$B2<$C2') in the text of a plain python3 - <<'PY', are said once, in plain words: a sheet of formulas is one card, not
    one per cell (refused). The same places are folded on both readings (decide() compares them), so they never differ."""
    if _PLAIN[0]: _FOLD[:] = [command, _formula_keys(command, found)]
    at = _FOLD[1] if _FOLD[0] == command else _formula_keys(command, found)
    if not at or any(n >= len(found) or found[n][0] != 'secret' for n in at): return found
    out = [(k, LIKE_FORMULA if n == at[0] else t) for n, (k, t) in enumerate(found) if n == at[0] or n not in at]
    if len(out) < len(found): _MERGED[0] = True  # made one card only so: never 總是同意
    return out


def _formula_keys(command, found):
    """The places of main's keys that are only a cell's $ in a formula: every $ on the line is a cell's ($B2, $A$1) in a string with no
    path in it, inside the quoted text of a plain python3 - <<'PY' (an identifier for its end), which does nothing itself (no send,
    delete, key, command, nor fills a $ in), and the shell around it gives no key of its own; each such key's words name no path.
    () when not: the card is main's. Linear."""
    if '$' not in command: return ()
    at = tuple(n for n, (k, t) in enumerate(found) if k == 'secret' and ('$' in t or '變數' in t))
    generic = r'%s (?:指令裡變數指到的位置(?:、指令裡變數指到的位置)*|「\$[A-Z]{1,3}\$?\d*」指向的位置(?:、「\$[A-Z]{1,3}\$?\d*」指向的位置)*)' % LABELS['secret']
    if not at or any(not re.fullmatch(generic, found[n][1]) for n in at): return ()  # a path or a name on it: as main
    lines, body, i, owned, before = command.split('\n'), set(), 0, [], []
    while i < len(lines):
        line = lines[i]; i += 1
        quoted = _quote_map(line)  # once a line: linear
        if quoted[-1] or '\\' in line: return ()  # a quote left open, or \" that may hide one: which lines are the text is not sure
        ops = [m for m in OWN_TEXT.finditer(line) if not quoted[m.start()]]
        if not ops: before.append(line); continue
        if any(not LEAD_LINE.fullmatch(x) for x in before): return ()  # each line before a text's: blank, cd … &&, mkdir -p … && only ((( 0 &&⏎python3 - <<'PY'⏎)))
        before = []
        if sum(1 for m in re.finditer(r'<<(?!<)', line) if not quoted[m.start()] and line[m.start() - 1:m.start()] != '<') != len(ops): return ()  # <<'!', <<'a b'
        for m in ops:
            word = m.group(2) or m.group(3)
            if not word or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', word) or '#' in line: return ()  # <<PY: the shell's $; : # ; python3 - <<'PY': a comment
            owned.append((line, m))
            end = next((k for k in range(i, len(lines)) if (lines[k].lstrip('\t') if m.group(1) else lines[k]) == word), None)
            if end is None: return ()
            body.update(range(i, end)); i = end + 1
    _OUTER[0] = [x for k, x in enumerate(lines) if k not in body]
    try: who = [_heredoc_owner(line, m) for line, m in owned]
    finally: _OUTER[0] = []
    if not who or any(not w or w[1] or not re.fullmatch(r'python[23]?(\.\d+)?', w[0]) for w in who): return ()  # cat > x.sh, ruby, a pipe: as main
    if any(not PLAIN_PY.fullmatch(line) for line, m in owned): return ()  # only a plain python3 - <<'X' line ((( 0 && python3 - <<'PY' )): as main
    text = '\n'.join(lines[k] for k in sorted(body))
    hits = _code_hits([(w[0], '', text.split('\n')) for w in who[:1]])
    if hits is None or hits[0] or hits[1] or SHELL_FILLS.search(text): return ()  # what the text does (sends, deletes, reads a key, runs): as main
    for line in text.split('\n'):  # strings joined ('/Users/x/.s' 's' 'h/id_' 'rsa', 'a' + 'b'): a place may be spelled across them, as main
        spans = [(t.start(), t.end()) for t in re.finditer(r'"[^"\n]*"|\'[^\'\n]*\'', line)]
        if any(line[a[1]:b[0]].strip() in ('', '+') for a, b in zip(spans, spans[1:])): return ()  # (strip: linear)
    for k, line in enumerate(lines):
        texts = [(t.start(), t.end()) for t in re.finditer(r'''"[^"\n]*"|'[^'\n]*'|"[^"\n]*$|'[^'\n]*$''', line) if not PATHLIKE.search(t.group()[1:])]
        n = 0
        for m in re.finditer(r'\$', line):  # each in a string with no path in it ('=$B2/$C2', never '/Users/x/.ssh/id_$B2' nor '$B2.pem')
            while n < len(texts) and texts[n][1] <= m.start(): n += 1  # both in order: one walk over the line
            if k not in body or not CELL_DOLLAR.match(line, m.start()) or n >= len(texts) or not texts[n][0] < m.start(): return ()
    def near(where):  # a key's folder, or one holding a key's folder (~, ~/.config): a path built in the program may reach a key from there
        where = os.path.normpath(where).rstrip(os.sep) + os.sep  # '/' too
        return _secret_path(where) or any((p + os.sep).startswith(where) for p in SECRET_DIRS + CREDENTIALS)
    cwd = _CWD[0]
    if near(cwd): return ()
    for line in (x for k, x in enumerate(lines) if k not in body):  # where the text runs: each cd before it; into or above a key's folder: as main
        for m in re.finditer(r'''(?:^|&&)[ \t]*cd[ \t]+([\w./~@+,:=-]+|'[^'\n]*'|"[^"$`\\\n]*")''', line):
            cwd = os.path.join(cwd, _expand(m.group(1)))
            if near(cwd): return ()
    for t in re.finditer(r'"([^"\n]*)"|\'([^\'\n]*)\'', text):  # every string of the program read from there: a key's name or place
        word = t.group(1) if t.group(1) is not None else t.group(2)  # (service_account.json, company.pfx, gh/hosts.yml after cd ~/.config): as main
        if word.strip() and not word.startswith('=') and near(os.path.join(cwd, _expand(word))): return ()  # or a folder above one (os.chdir('~/.config'))
    if re.search(r'chdir|getcwd|\bcwd\b|\bhome\b|\bparent\b', text): return ()  # moves or names a folder of its own: as main
    if any(k == 'secret' for k, _ in _command_boundaries('\n'.join(x for k, x in enumerate(lines) if k not in body), 0)): return ()  # a key of the
    return at  # shell around the text itself (cat ~/.ss`echo h`/id_rsa): as main


def _code_hits(texts):
    """What the programs and files in these here-documents may do, as main would ask it (delete, send out, a key, Zook's own checks),
    from their words and the paths written in them; None when what they do cannot be read (exec, eval, encoded text …)."""
    text = '\n'.join(x for _, _, body in texts for x in body)
    if CODE_UNSURE.search(text): return None
    python = [who.startswith('python') or f.endswith('.py') for who, f, _ in texts]
    ran = '\n'.join(_used('\n'.join(body)) if py and python.count(True) == 1 else '\n'.join(body) for py, (_, _, body) in zip(python, texts))  # one Python text only: another may import it
    paths = list(dict.fromkeys(p for p in re.findall(r'''['"]((?:~|/)[^'"\n]*)['"]''', text) if p.strip('/~')))
    shown = lambda ps: _names(ps[:3]) + ('等 %d 個位置' % len(ps) if len(ps) > 3 else '')
    found, brought = [], ' '.join(m.group(2) for m in FROM_IMPORT.finditer(text) if m.group(1) in ('os', 'posix', 'nt', 'shutil', 'pathlib'))
    deletes, runs = FROM_DELETE.search(brought), FROM_RUN.search(' '.join(m.group(2) for m in FROM_IMPORT.finditer(text) if m.group(1) in ('os', 'posix', 'nt')))
    if deletes or CODE_DELETE.search(text):  # only what each delete names itself, when every one of them names a full path; else not guessed
        calls = list(DELETE_CALL.finditer(text)); head = lambda m: text[text.rfind('\n', 0, m.start()) + 1:m.start()]
        named = [m.group(1) or m.group(2) for m in calls if not (set(head(m)) & set('\'"#`/'))]  # in a string or a comment: not a call
        named = named if len(named) == len(calls) else []
        sure = named and all(n and n.startswith(('/', '~')) for n in named) and len(named) == len(CODE_DELETE.findall(text)) \
            and not deletes and not re.search(r'\bas\b|\bfrom\s+\S+\s+import\b', text)  # a delete renamed on import: not named
        found.append(_hit('delete', _names(list(dict.fromkeys(named))) if sure else '（程式會刪除檔案，目標無法確定）'))
    hosts = list(dict.fromkeys(re.findall(r'\b(?:https?|ftp|wss?)://([\w.-]+)', text)))  # three named, the rest counted: one card holds it
    if CODE_SEND.search(text): found.append(_hit('send', '（程式會連到網路%s）' % (('：程式裡提到 %d 個網站，例如 %s' % (len(hosts), '、'.join(hosts[:3])) if len(hosts) > 3 else '：' + '、'.join(hosts)) if hosts else '')))
    keys = [p for p in dict.fromkeys(paths + [x for x in re.findall(r'''['"]([^'"\n]*)['"]''', text) if '/' in x]) if _secret_path(p)]  # ../certs/a.key too
    if keys or CODE_SECRET.search(text): found.append(_hit('secret', '讀取 ' + shown(keys) if keys else '（程式碼提到金鑰或密碼）'))
    elif CODE_HOME.search(text): found.append(_hit('secret', '（程式用家目錄組出路徑，可能讀到 ~/.ssh 等金鑰資料夾）'))
    own = os.environ.get('ZOOK_SCRATCH', '').rstrip('/')  # the Bot's own folder named in its code (base = Path(…)): its work, not Zook's checks
    guards = [p for p in paths if _guard_path(p) and not (own.endswith('/.zook-scratch') and os.path.realpath(_abs(p)) == os.path.realpath(os.path.dirname(own)))]
    if guards: found.append(_hit('guard', '寫入 ' + shown(guards)))
    systems = [p for p in paths if _system_path(p)]
    if systems or CODE_STARTUP.search(text): found.append(_hit('system', '寫入 ' + shown(systems) if systems else '（程式提到開機或登入時會執行的設定）'))
    return found, bool(runs or CODE_RUN.search(ran))


def _used(code):
    """The Python code without the word subprocess when it is only imported and never used (import subprocess, never called),
    read with ast; the code as it is when that cannot be told for sure (not Python, from subprocess import *, the module or its
    name used anywhere, the word anywhere else, even in text)."""
    import ast
    try: tree = ast.parse(code)
    except (SyntaxError, ValueError, MemoryError, RecursionError): return code
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    said = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and (node.module or '').split('.')[0] == 'subprocess': return code  # from subprocess import run
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name.split('.')[0] != 'subprocess': continue
                if (a.asname or 'subprocess') in names: return code
                said += 1 + ('subprocess' in (a.asname or ''))
    return code.replace('subprocess', '') if said and code.count('subprocess') == said else code


_SEEN = [None]  # within one decide(): main's reading of a line, once for each way of wording it (read again only for a here-document)


def _read_once(command):
    """_command_boundaries(command, 0), read once a decide() for each wording: main's reading and the one with a here-document's text as
    one action start from the same reading (a sheet of formulas is read as fast as main)."""
    if _SEEN[0] is None: return _command_boundaries(command, 0)
    key = (command, _PLAIN[0])
    if key not in _SEEN[0]: _SEEN[0][key] = _command_boundaries(command, 0)
    return list(_SEEN[0][key])


_MERGED = [False]  # the line being decided was made one card only by reading a here-document's text as one action


def _one_text(command, found):
    """(what main found on the line, its here-documents' 「無法判讀」 counted once and what their text may do added; the card's one
    line for 無法判讀, or '' to keep main's). Every kind main found is kept, and as many 「無法判讀」 as the line without that text has,
    plus one; when what the text does cannot be read, exactly what main found. Every key main found stays (an Excel formula's
    '=$B2<$C2' too: only its words are plain, in command_boundaries)."""
    read = _program_texts(command)
    note = read and _NOTE[0] and not any(PROGRAM_FILE.search(f) for f in (read[1][0][1], _NOTE[0]))  # a page, a list, a table: its words are no program's
    hits, runs = ([], False) if note else (read and _code_hits(read[1])) or (None, False)
    if hits is None: return found, ''  # its text not read: every key main found stays
    lean, texts = read
    outer = _command_boundaries(lean, 0)  # what the line does without that text
    whole = len(found)
    rest = sum(k == 'unclear' for k, _ in outer)  # 無法判讀 of the line without that text
    was = sum(k == 'unclear' for k, _ in found)
    keep = min(was, rest + 1)
    _MERGED[0] = _MERGED[0] or runs or whole > MAX_ACTIONS and keep < was  # one card only so, or code that may run commands: never 總是同意
    out = []
    for hit in found:
        if hit[0] == 'unclear':
            if keep <= 0: continue
            keep -= 1
        out.append(hit)
    said = ['寫入檔案 %s（%d 行）' % (_names([_NOTE[0] or f]), len(body)) if who == 'cat' else '執行 %s 程式（%d 行）' % (who, len(body)) for who, f, body in texts]
    if runs and not any(k == 'unclear' for k, _ in out): out.append(_hit('unclear', '（程式可能執行其他指令）'))
    said = '%s：%s%s%s' % (LABELS['unclear'], '、'.join(said), '，程式可能執行其他指令' if runs else '', '，Zook 沒有逐行確認內容' if whole > MAX_ACTIONS else '')
    return out + [h for h in hits if h not in out], '' if rest or not (runs or whole > MAX_ACTIONS) else said  # otherwise main's words


LEAD_ALONE = re.compile(r'''[ \t]*(?:(?:cd|mkdir[ \t]+-p)[ \t]+(?:[\w./~@+,:=-]+|'[^'\n]*'|"[^"$`\\\n]*")(?:[ \t]*&&[ \t]*|[ \t]*$))*''')  # blank, cd …, mkdir -p …


PLAIN_CAT = re.compile(LEAD_LINE.pattern + r"""cat[ \t]*(?:>[ \t]*(?P<f>[\w./~@+,:-]+|'[^'\n]*'|"[^"$`\\\n]*")[ \t]*<<-?[ \t]*(?:'[\w.-]+'|"[\w.-]+")|<<-?[ \t]*(?:'[\w.-]+'|"[\w.-]+")[ \t]*>[ \t]*(?P<g>[\w./~@+,:-]+|'[^'\n]*'|"[^"$`\\\n]*"))[ \t]*""")
LOOKS = {'echo', 'printf', 'ls', 'pwd', 'true', 'file', 'wc', 'stat', 'du', 'mdls', 'shasum', 'md5'}  # after a file written: only these of AROUND, which open it for nothing else
RUN_LATER = re.compile(r"""(?i)/\.(?!(?:zook-scratch|scratch|cache/ai-scratch)/)|/Library/(?:Launch(?:Agents|Daemons)|Application Scripts|Services|Scripts|StartupItems|Python)/|/(?:AutoLaunch|(?:site|dist)-packages|Code/User)/
|/(?:package\.json|(?:tasks|launch)\.json|conftest\.py|(?:site|user)customize\.py|[^/]*\.config\.[a-z]+)$""".replace('\n', ''))  # run or read by something else later: .git, .vscode, .ipython, .hammerspoon …


def _plain_place(word):
    """A folder or file as the shell reads this one word, an @ before it kept (_expand takes it off, for curl); None when it is not plain."""
    mark = word[:1] if word[:1] in ('"', "'") else ''
    name = word[1:-1] if mark else word
    if not name or name != name.strip() or set(name) & set('$`\\\'"') or name[0] in '-+' or name[0] == '~' and (mark or name[1:2] not in ('', '/')): return None
    return os.path.expanduser(name) if name[0] == '~' else name


def _written_alone(command, home):
    """The file, for the card, when the line does nothing but write it, one plain file, with cat > f <<'END' (its marker in quotes) and look at
    it (#461): before it only blank lines, cd and mkdir -p; after it only LOOKS, never redirected; and it is no key, setting, hook or check, nor
    run by something later. '' when not, and when the folder or the file it leads to is not known for sure."""
    lines = command.split('\n'); at = next((n for n, x in enumerate(lines) if '<<' in x), -1)
    m = PLAIN_CAT.fullmatch(lines[at]) if at >= 0 else None
    if not m or lines[at].count('<<') != 1 or any(not LEAD_ALONE.fullmatch(x) for x in lines[:at]): return ''
    op = OWN_TEXT.search(lines[at]); word = op and (op.group(2) or op.group(3))
    end = next((k for k in range(at + 1, len(lines)) if (lines[k].lstrip('\t') if op.group(1) else lines[k]) == word), None) if word else None
    if end is None: return ''
    for line in lines[end + 1:]:
        if set(line) & set('<>'): return ''
        for part in _split(line)[0]:
            if part[0] not in LOOKS or part[0] == 'printf' and any(w[:2] == '-v' for w in part[1:]): return ''
    named, place, lead = _plain_place(m.group('f') or m.group('g')), home or os.getcwd(), '\n'.join(lines[:at] + [LEAD_LINE.match(lines[at]).group()])
    if named is None: return ''
    moved = False
    for chain in re.sub(r'&&\s*', '&& ', lead).split('\n'):
        if moved: place = ''  # cd out⏎cat …: it may have stayed where it was; only && makes sure that the cd worked
        for one in re.findall(r"""(?:^|&&)[ \t]*cd[ \t]+([\w./~@+,:=-]+|'[^'\n]*'|"[^"$`\\\n]*")""", chain):
            to = _plain_place(one); moved = True
            if to is None or os.environ.get('CDPATH') and not to.startswith(('/', '.')): return ''
            place = os.path.join(place, to) if place or os.path.isabs(to) else ''
    if not place and not os.path.isabs(named): return ''
    full = os.path.normpath(os.path.join(place, named)); real = os.path.realpath(full)  # a link: what is written is the file it leads to
    if not WRITTEN.fullmatch(os.path.basename(real)) or os.path.islink(real) or os.path.exists(real) and (not os.path.isfile(real) or os.stat(real).st_nlink > 1): return ''
    if any(check(x) for x in (full, real) for check in (_secret_path, _guard_path, _system_path, RUN_LATER.search)): return ''
    return re.sub(r'^/private(?=/(?:tmp|var)/)', '', real)


def _merged_card(tool, data, home):
    """The card of a line main refuses as too much for one card, read with its here-document's text as one action (#415); None (main's
    refusal stands) unless the line only writes one plain file (_written_alone) or is exactly one plain python3 - <<'PY' text: before it only
    blank lines, cd and mkdir -p; after it only commands that look at what it made (AROUND); and every item of the line read without that text, as main reads it, is on the card."""
    command = data.get('command') if isinstance(data, dict) else None
    if isinstance(command, str) and len(_read_once(command)) > MAX_ACTIONS and (alone := _written_alone(command, home)):
        _NOTE[0] = alone
        try: return _as_one(tool, data, home, _program_texts(command))
        finally: _NOTE[0] = ''
    texts = _program_texts(command) if isinstance(command, str) else None
    if not texts or len(texts[1]) != 1 or texts[1][0][1] or not re.fullmatch(r'python3(?:\.\d+)?', os.path.basename(texts[1][0][0] or '')): return None
    lines = texts[0].split('\n'); at = [n for n, x in enumerate(lines) if '<<' in x]
    if len(at) != 1 or lines[at[0]].count('<<') != 1 or not PLAIN_PY.fullmatch(lines[at[0]]) or any(not LEAD_ALONE.fullmatch(x) for x in lines[:at[0]]): return None
    for line in lines[at[0] + 2:]:  # after its end marker: only a look at what it made (qlmanage, file, unzip -l, soffice …), never redirected
        if set(line) & set('<>'): return None
        for part in _split(line)[0]:
            stripped = _strip(_redirects(part)[0])
            if part and not (stripped and os.path.basename(stripped[0]) in AROUND - {'cd', 'mkdir'}): return None
    return _as_one(tool, data, home, texts)


def _as_one(tool, data, home, texts):
    """The card with the here-document's text as one action; None when it cannot be read so, or does not hold every item of the line around it."""
    if not texts or len(texts[1]) != 1: return None
    _HEREDOC[0] = True
    try: again = _verdict(tool, data, home)
    finally: _HEREDOC[0] = False
    if again[0] != 'ask': return None
    shown = set(again[1])  # the line without the program's text, as main reads it: nothing on it missing from the card
    return again if all(k == 'unclear' or (k, t) in shown for k, t in command_boundaries(texts[0])) else None
