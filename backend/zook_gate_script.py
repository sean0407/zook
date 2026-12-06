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
        if whole.count(os.path.basename(full)) > 1 and not (_own_workspace()[0] and _named_after(whole, os.path.basename(full), name)):
            return [_hit('unclear', '（腳本 %s 在同一行裡可能先被寫過）' % _word(path))]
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
            elif _own_file(place) and _own_line(whole):  # it runs where the file is: elsewhere the name finds nothing (named once, see above)
                found += _own_code(text, name, whole, '腳本 %s' % _word(path), place, None if os.path.isabs(full) or len(there) != 1 else [place[:-len(full)].rstrip('/') or '/'])  # #411: the Bot's own, just written
            elif CODE_HINTS.search(text): found.append(_hit('unclear', '（腳本 %s 的程式碼可能刪檔、對外送出或讀取金鑰）' % _word(path)))
        if shell or '/' in word and name not in INTERPRETERS: return found  # a shell runs the first file; the rest are its arguments
    return found


import ast, collections  # noqa: E401  (#411: read as Python)

# ---- #411 (the user's choice, 2026-12-06): a program the Bot wrote itself during this reply, in its own workspace, is not asked
# about for its words alone. Only a Python program, read as Python (ast), and only when what it does to files can be read off it:
# it uses only file, office and number modules (none that reach the network or run programs), no dynamic code, and every file it
# deletes, moves or writes is named by written-out strings (joined, added, or held in a name set once) that land in the workspace.
# Anything else (another language, another module, a name built in other ways) is asked as before #411. Still asked: running other
# programs, key and password places, files outside the workspace.
OWN_MODULES = {'os', 'shutil', 'pathlib', 'openpyxl', 'docx', 'pptx', 'PIL', 'datetime', 'time', 'calendar', 'math', 'decimal',
               'fractions', 'statistics', 'random', 're', 'textwrap', 'collections', 'itertools', 'typing', 'dataclasses', 'enum', 'uuid',
               'copy', 'zoneinfo', '__future__'}
OWN_PIL = {'PIL', 'PIL.Image', 'PIL.ImageDraw', 'PIL.ImageFont', 'PIL.ImageOps', 'PIL.ImageFilter', 'PIL.ImageEnhance', 'PIL.ImageColor'}
OWN_OS = {'path', 'remove', 'unlink', 'rmdir', 'removedirs', 'rename', 'renames', 'replace', 'makedirs', 'mkdir', 'listdir', 'scandir',
          'walk', 'chdir', 'stat', 'utime', 'linesep', 'getcwd'}  # what an own program may use of os; nothing that runs, reads the environment or works on handles
OWN_OS_PATH = {'join', 'exists', 'isfile', 'isdir', 'basename', 'splitext', 'split', 'getsize', 'getmtime', 'normpath', 'abspath', 'dirname'}
OWN_SHUTIL = {'rmtree', 'move', 'copy', 'copy2', 'copyfile', 'copytree'}
OWN_TRUSTED = {'str', 'Path', 'PurePath', 'PurePosixPath', 'open', 'os', 'pathlib', 'shutil', 'print', 'len', 'range'}  # never given another meaning
OWN_READ = {'open', 'load_workbook', 'Document', 'Presentation', 'read_text', 'read_bytes', 'listdir', 'scandir', 'walk', 'stat', 'iterdir',
            'glob', 'rglob', 'exists', 'isfile', 'isdir', 'getsize', 'getmtime'}
OWN_NO_FROM = {'os', 'shutil', 'os.path'}  # from os import remove as r: the call no longer says what it is
OWN_BANNED = {'exec', 'eval', 'compile', '__import__', 'getattr', 'setattr', 'delattr', 'globals', 'locals', 'vars', 'breakpoint',
              'input', 'memoryview', 'help', '__builtins__', '__file__', '__loader__', '__spec__'}
OWN_RUN_ATTR = re.compile(r'(?:exec|spawn|fork|posix_spawn|show)\w*|system|popen|kill|killpg|startfile|abort|_exit|plock|grab\w*')
OWN_MODULE_ATTR = {'os', 'sys', 'shutil', 'subprocess', 'io', 'builtins', 'importlib', 'socket', 'ctypes', 'posix', 'pathlib', 'urllib',
                   'request', 'http', 'tempfile', 'glob', 'operator', 'functools', 'codecs', 'pickle', 'zipfile', 'tarfile'}
OWN_TOUCH = {'remove', 'unlink', 'rmdir', 'removedirs', 'rename', 'renames', 'replace', 'rmtree', 'move', 'copy', 'copy2', 'copyfile',
             'copytree', 'copymode', 'copystat', 'write_text', 'write_bytes', 'touch', 'mkdir', 'makedirs', 'symlink', 'symlink_to',
             'hardlink_to', 'link', 'link_to', 'chmod', 'lchmod', 'chown', 'lchown', 'utime', 'truncate', 'chdir', 'mkfifo', 'mknod',
             'setxattr', 'removexattr', 'unpack_archive', 'make_archive', 'open', 'save', 'to_excel', 'to_csv', 'save_workbook',
             'fchdir', 'chroot'}
OWN_RECEIVER_IS_PATH = {'unlink', 'rmdir', 'rename', 'replace', 'write_text', 'write_bytes', 'touch', 'mkdir', 'symlink_to',
                        'hardlink_to', 'link_to', 'chmod', 'lchmod', 'open'}
OWN_PATH_MODULES = {'os', 'shutil', 'os.path', 'pathlib'}
OWN_SECRET = re.compile(r'keyring|Keychain|\.ssh\b|\.aws\b|\.env\b|\.netrc|\.config\b|id_rsa|id_ed25519|password|passwd|\.gnupg|\.docker|'
                        r'\.npmrc|\.pypirc|\.kube|\.codex|\.claude|\.grok|\.gemini|\.cursor|cookies|login data|_history|accounts\.json|'
                        r'credential|token|secret|Library/Application Support|Library/Messages|Library/Mail|Library/Safari|chat\.db|Keychains', re.I)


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
    return stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and since <= info.st_mtime <= time.time() + 5 and not _copy_of_attachment(real, info, ws)  # not dated ahead  # a hard link may be an attachment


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


def _named_after(whole, base, name):
    """#411: the script is first named where the interpreter runs it, and every other mention comes after that command has ended
    (after ;, && or ||: no pipe, redirection, background, substitution, loop or function that could change it first)."""
    shell = re.sub(r"'[^']*'|\"(?:\\.|[^\"\\])*\"", "''", whole)  # the shell's own words, not what is quoted
    if re.search(r'\$\(|`|<\(|>\(', whole) or re.search(r'\b(?:for|while|until|select|function|coproc)\b|\(\s*\)', shell): return False
    i = whole.find(base)
    start = max([whole.rfind(sep, 0, i) + len(sep) for sep in ('&&', '||', ';', '\n') if whole.rfind(sep, 0, i) >= 0] + [0])
    if not re.fullmatch(r'\s*(?:\S*/)?%s(?:\s+-\w+)*\s+(?:\S*/)?' % re.escape(name), whole[start:i]): return False
    end = re.search(r'&&|\|\||;|\n', whole[i:])
    if not end or re.search(r'[|&<>]', whole[i:i + end.start()]): return False
    for part in re.split(r'&&|\|\||;|\n', whole[i + end.start():]):  # each later mention only reads it: head build.py, cat build.py
        if base not in part: continue
        words = part.split()
        if not words or words[0] not in ('head', 'tail', 'cat', 'wc', 'ls', 'file', 'stat', 'grep') or re.search(r'[<>|&]', part): return False
    return True


def _own_line(whole):
    """Whether the line runs the program as written: no PATH, PYTHONPATH and the like set for it, and no option that loads other code."""
    if re.search(r'(?:^|[\s;&|(])(?:export\s+|env\s+(?:-\S+\s+)*)?(?:PATH|PYTHON\w*|NODE_\w+|LD_\w+|DYLD_\w+|PERL\w*|RUBY\w*|BASH_ENV|ENV|DENO_\w+|BUN_\w+)=', whole): return False
    return not re.search(r'(?:^|\s)(?:-X|-r|--require|--import|--loader|--experimental-loader|-I\S*|-M\S*)(?=\s|=|$)', whole)


def _own_code(text, name, whole, what, place=None, here=None):
    """The boundaries of the Bot's own program: what it plainly does outside its workspace; or, when that cannot be read off it,
    the words as before #411."""
    before = [_hit('unclear', '（%s 的程式碼可能刪檔、對外送出或讀取金鑰）' % what)] if CODE_HINTS.search(text) else []
    ws, _ = _own_workspace()
    folders = here or _line_folders(whole)
    if not ws or folders is None or not re.fullmatch(r'python3(\.\d+)?', name): return before
    if re.search(r'^[ \t\f]*#.*?coding[:=]', '\n'.join(text.split('\n')[:2]), re.M) or text.startswith('\ufeff'): return before  # read in another encoding
    try: tree = ast.parse(text)
    except (SyntaxError, ValueError): return before
    near = [os.path.dirname(place)] if place else []
    reader = _OwnPython(tree, folders + near, ws); reader.script = place or ''
    found = reader.hits(what)
    return before if found is None else found


class _OwnPython:
    """Reads one Python program: None when it is not plain enough to read (see above), else its boundaries."""

    def __init__(self, tree, folders, ws):
        self.tree, self.folders, self.ws, self.out = tree, folders, ws, []
        stores = collections.Counter(n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load))
        stores.update(a.arg for a in ast.walk(tree) if isinstance(a, ast.arg))
        stores.update(n for s in ast.walk(tree) if isinstance(s, (ast.Global, ast.Nonlocal)) for n in s.names)
        self.once = {}
        for s in tree.body:  # a name set once, at the top: its value can be read
            if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and stores[s.targets[0].id] == 1:
                self.once[s.targets[0].id] = s.value
        self.modules, self.imported = set(), set()

    def hits(self, what):
        alias = {}  # a name in the program -> the module it is
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split('.')[0]
                    if top not in OWN_MODULES or top == 'PIL' and a.name not in OWN_PIL: return None
                    if a.asname and (a.asname in OWN_TRUSTED and a.asname != a.name or '.' in a.name): return None
                    self.modules.add(a.asname or top); self.imported.add(a.asname or top); alias[a.asname or top] = a.asname and a.name or top
            elif isinstance(node, ast.ImportFrom):
                if node.level or not node.module or node.module.split('.')[0] not in OWN_MODULES or node.module in OWN_NO_FROM: return None
                if any(a.name == '*' or a.name in OWN_TOUCH or OWN_RUN_ATTR.fullmatch(a.name) or (a.asname or a.name) in OWN_TOUCH or
                       (a.asname or a.name) in OWN_TRUSTED and not (node.module == 'pathlib' and a.name == (a.asname or a.name)) or
                       node.module == 'PIL' and 'PIL.' + a.name not in OWN_PIL or node.module.startswith('PIL.') and node.module not in OWN_PIL
                       for a in node.names): return None
                alias['<from>' + node.module] = node.module  # not a name: only for the module-file check below
                if node.module == 'pathlib': self.modules.update(a.asname or a.name for a in node.names)
                else: self.imported.update(a.asname or a.name for a in node.names)
            elif isinstance(node, ast.Name) and (node.id in OWN_BANNED or node.id.startswith('__') and node.id != '__name__'): return None
            elif isinstance(node, ast.Name) and node.id in OWN_TRUSTED and not isinstance(node.ctx, ast.Load): return None  # str = …
            elif isinstance(node, ast.Attribute) and (node.attr.startswith('_') or node.attr in OWN_MODULE_ATTR and not
                                                      (node.attr == 'path' and isinstance(node.value, ast.Name) and alias.get(node.value.id) == 'os')): return None
            elif isinstance(node, (ast.ClassDef, ast.Global, ast.Nonlocal)): return None
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in OWN_TRUSTED | OWN_TOUCH | OWN_READ: return None
            elif isinstance(node, ast.arg) and node.arg in OWN_TRUSTED: return None
        for node in ast.walk(self.tree):  # what each module is used for
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in alias:
                mod = alias[node.value.id]
                if mod == 'os' and node.attr not in OWN_OS or mod == 'shutil' and node.attr not in OWN_SHUTIL: return None
                if not isinstance(node.ctx, ast.Load): return None  # os.path.join = …
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute) and node.value.attr == 'path' and \
                    isinstance(node.value.value, ast.Name) and alias.get(node.value.value.id) == 'os':
                if node.attr not in OWN_OS_PATH or not isinstance(node.ctx, ast.Load): return None
        for folder in self.folders:  # python3 puts the program's folder (or the current one) first: a module file there is run instead of
            try: names = os.listdir(folder)  # any module of that name, even one an allowed module imports in turn (random imports bisect)
            except OSError: return None
            for n in names:
                stem, ext = os.path.splitext(n)
                if not stem.isidentifier() or os.path.join(folder, n) == self.script: continue
                if ext in ('.py', '.pyc', '.pyw', '.so') or os.path.isfile(os.path.join(folder, n, '__init__.py')): return None
        base = self.base()
        if base is None: return None
        run = secret = outside = False
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Attribute) and OWN_RUN_ATTR.fullmatch(node.attr): run = True
            if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
                s = node.value.decode('utf-8', 'replace') if isinstance(node.value, bytes) else node.value
                if OWN_SECRET.search(s.replace(self.ws, '')): secret = True
            name = node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else None
            if name in OWN_TOUCH and not self.touches_inside(node, base): outside = True
            if name in OWN_READ and isinstance(getattr(node, 'ctx', None), ast.Load):
                read = self.read_place(node)
                if read is None or OWN_SECRET.search(read.replace(self.ws, '')): secret = True
                elif any(OWN_SECRET.search(self.outside(os.path.realpath(os.path.join(base, part)))) for part in read.split('\0')): secret = True  # a link to a key
        found = []
        if run: found.append(_hit('unclear', '（%s 會執行其他程式）' % what))
        if secret: found.append(_hit('secret', '（%s 的程式碼提到金鑰或密碼）' % what))
        if outside: found.append(_hit('delete', '（%s 可能刪除、搬動或寫入工作資料夾以外的檔案）' % what))
        return found

    def outside(self, real):
        """The part of a real path that is not this workspace (whose own folder may be under Library/Application Support)."""
        return real[len(self.ws):] if _within(real, self.ws) else real

    def read_place(self, node):
        """The file a read names (all its written-out strings, joined), or None when it cannot be read off the program."""
        call = next((c for c in ast.walk(self.tree) if isinstance(c, ast.Call) and c.func is node), None)
        if call is None: return None
        args = [a for a in call.args if not (isinstance(a, ast.Constant) and not isinstance(a.value, str))]
        if isinstance(node, ast.Attribute) and not (isinstance(node.value, ast.Name) and node.value.id in self.imported | self.modules or
                                                    isinstance(node.value, ast.Attribute) and node.value.attr == 'path' and isinstance(node.value.value, ast.Name)):
            args.append(node.value)  # Path('a').read_text(): the path is the object it is called on
        vals = [self.value(a) for a in args[:2]]
        return None if None in vals or any('\0' in v for v in vals) else '\0'.join(vals)

    def base(self):
        """The folder relative names are from: the folders the line runs in, all in the workspace; or a first os.chdir("<a folder in
        the workspace>") before anything else; None when neither."""
        first = next((s for s in self.tree.body if not isinstance(s, (ast.Import, ast.ImportFrom)) and not  # p = "<folder>" first is fine
                      (isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name) and s.targets[0].id in self.once and self.value(s.value) is not None)), None)
        call = first.value if isinstance(first, ast.Expr) and isinstance(first.value, ast.Call) else None
        if call and isinstance(call.func, ast.Attribute) and call.func.attr == 'chdir' and len(call.args) == 1 and not call.keywords:
            place = self.value(call.args[0])
            place = place and os.path.realpath(os.path.join(self.folders[0], place))
            if place and _within(place, self.ws): self.first_chdir = call; return place
        return self.folders[0] if all(_within(os.path.realpath(_expand(f)), self.ws) for f in self.folders) else None

    def touches_inside(self, node, base):
        """A name that deletes, moves or writes: only called, by a path module or on a path, with paths that land in the workspace."""
        call = next((c for c in ast.walk(self.tree) if isinstance(c, ast.Call) and c.func is node), None)
        if call is None: return False  # the function passed around: what it is called with cannot be read
        if call is getattr(self, 'first_chdir', None): return True
        attr = node.attr if isinstance(node, ast.Attribute) else node.id
        if attr == 'chdir': return False  # a second chdir: names after it are from elsewhere
        if attr == 'open':  # open(name), open(name, 'r…'), Path(name).open() and Image.open(name) only read
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in self.imported - self.modules: return True
            at = 1 if isinstance(node, ast.Name) else 0
            mode = call.args[at] if len(call.args) > at else next((k.value for k in call.keywords if k.arg == 'mode'), None)
            mode = 'r' if mode is None else self.value(mode)
            if mode is not None and not set(mode) & set('wax+'): return True
        paths = [a for a in call.args] + [k.value for k in call.keywords if k.arg not in ('exist_ok', 'parents', 'ignore_errors', 'missing_ok', 'mode', 'encoding', 'newline', 'index', 'sheet_name', 'follow_symlinks', 'dirs_exist_ok', 'errors', 'buffering')]
        if isinstance(node, ast.Attribute) and attr in OWN_RECEIVER_IS_PATH:
            receiver = node.value
            if not (isinstance(receiver, ast.Name) and receiver.id in self.modules | OWN_PATH_MODULES or
                    isinstance(receiver, ast.Attribute) and isinstance(receiver.value, ast.Name) and receiver.value.id == 'os' and receiver.attr == 'path'):
                paths.append(receiver)
        for p in paths:
            if isinstance(p, ast.Constant) and not isinstance(p.value, str): continue  # a number, True, None
            if isinstance(p, ast.Starred): return False
            v = self.value(p)
            if v is None or '\0' in v or not _within(os.path.realpath(v if os.path.isabs(v) else os.path.join(base, v)), self.ws): return False
        return True

    def value(self, node, depth=0):
        """The string a path expression makes from written-out strings only, or None."""
        if depth > 20: return None
        v = lambda n: self.value(n, depth + 1)
        if isinstance(node, ast.Constant) and isinstance(node.value, str): return node.value
        if isinstance(node, ast.Name): return v(self.once[node.id]) if node.id in self.once else None
        if isinstance(node, ast.JoinedStr):
            parts = [v(p.value) if isinstance(p, ast.FormattedValue) and p.conversion == -1 and p.format_spec is None else v(p) for p in node.values]
            return None if None in parts else ''.join(parts)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Div)):
            a, b = v(node.left), v(node.right)
            return None if a is None or b is None else a + b if isinstance(node.op, ast.Add) else os.path.join(a, b)
        if isinstance(node, ast.Call) and not node.keywords:
            f = node.func
            fname = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            through = fname in ('Path', 'PurePath', 'PurePosixPath', 'str') or fname in ('join', 'normpath') and isinstance(f, ast.Attribute) and \
                isinstance(f.value, ast.Attribute) and f.value.attr == 'path' and isinstance(f.value.value, ast.Name) and f.value.value.id == 'os'
            if fname in ('Path', 'PurePath', 'PurePosixPath') and isinstance(f, ast.Attribute) and not (isinstance(f.value, ast.Name) and f.value.id == 'pathlib'): through = False
            if through:
                parts = [v(a) for a in node.args]
                if None in parts: return None
                if not parts: return '.'
                return os.path.normpath(os.path.join(*parts)) if fname == 'normpath' else os.path.join(*parts)
        return None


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
    for part in re.split(r'&&|;|\n', text):  # a few plain commands only: nothing that can change what python3 means
        words = shlex.split(part)
        if words and not (words[0] in ('cd', 'mkdir', 'ls', 'pwd', 'echo', 'printf', 'true', 'head', 'cat', 'wc') or re.fullmatch(r'python3(\.\d+)?', words[0])): return False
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
        if m and re.fullmatch(r'python3(\.\d+)?', name) and _own_prog(m.group('prog')) \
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
