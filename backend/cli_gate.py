#!/usr/bin/env python3
"""The 「先問」 gate for Codex, Grok, Antigravity (#390) and Gemini (#392): their own PreToolUse hook, set up by Zook for a reply with the whole Mac.

The checking is zook_gate.py, exactly as for Claude and Cursor; this file only reads each CLI's event and answers in its words.
Usage: cli_gate.py codex|grok|antigravity|gemini|claude (claude: only its WebFetch; grok web: only the pages it opens), with the event on stdin. Checked on the real CLIs (2026-11-30):
  codex 0.172   hooks given with -c hooks.PreToolUse=… run only with --dangerously-bypass-hook-trust; the event is Claude's
                (tool_name, tool_input, cwd, tool_use_id). It refuses an "allow" answer, so an allowed call gets no answer at all.
  grok 1.0.92   hooks in the workspace's .grok/hooks/ (the folder is trusted with --trust); the event carries Claude's names too
                (tool_name run_terminal_command, read_file, write, search_replace). failClosed makes a crash a refusal.
  agy 1.5.20    hooks in the workspace's .agents/hooks.json; the event is {toolCall: {id, name, args: {CommandLine, Path, …}}, cwd};
                the answer is {decision: allow|deny, reason}. A hook that fails stops the tool.
  gemini 0.71.1 BeforeTool hooks in .gemini/settings.json of the folder it starts in (Zook's Bot workspace); the event is Claude's
                (tool_name run_shell_command, write_file, replace, read_file, …; file_path, dir_path, include) and the answer is agy's.
                A hook that fails or times out lets the tool run, so the hook's command answers deny itself (gate.py, gemini_gate_file).
Anything unexpected is a refusal: exit 2, which every one of them treats as "do not run it".
"""
import collections, json, os, re, shlex, signal, sys, urllib.parse
if 'zook_gate' not in sys.modules: sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # there already: the checked copy a held Grok runs, whose folder is not to be trusted
import zook_gate  # noqa: E402  (next to this file)

# Each CLI's own tool names, as the names zook_gate.py reads (its SHELL_TOOLS, READ_TOOLS, WRITE_TOOLS, 'delete').
NAMES = {'run_terminal_command': 'bash', 'run_shell_command': 'bash', 'run_command': 'bash', 'send_command_input': 'bash', 'exec_command': 'bash', 'shell': 'bash', 'local_shell': 'bash',
         'read_file': 'read', 'read_many_files': 'read', 'view_file': 'read', 'view_file_outline': 'read', 'view_content_chunk': 'read', 'read_notebook': 'read',
         'search_replace': 'edit', 'replace': 'edit', 'hashline_edit': 'edit', 'replace_file_content': 'edit', 'multi_replace_file_content': 'edit', 'edit_notebook': 'edit',
         'write_file': 'write', 'write_to_file': 'write', 'grep_search': 'grep', 'find_by_name': 'grep', 'list_directory': 'list_dir',
         'delete_file': 'delete', 'delete_directory': 'delete'}
GEMINI_NEEDS = {'write_file': 'file_path', 'replace': 'file_path', 'read_file': 'file_path', 'read_many_files': 'include', 'list_directory': 'dir_path'}  # a call without it: refused
GLOB = re.compile(r'[*?\[{]')
PATCH_FILE = re.compile(r'\*\*\* (?:(Add|Update|Delete) File|(Move) to): (.+)')  # against each line without the spaces around it, as Codex reads it
WEB_TOOLS = {'webfetch', 'web_fetch', 'read_url_content', 'read_url', 'execute_url'}  # each CLI's own tool that opens a web address
WEB_ADDRESS = re.compile(r'(?i)https?://[^\s<>"\'「」（）]+')
INFO_ONLY = {'--version', '-V', '--help', '-h'}  # bash --version: says something and ends
READ_LIMIT = 60  # seconds for reading one call, the wait for the user's answer not counted; every CLI's own limit is far longer


def carries_data(url):
    """The built-in browser's rule (browser_carries_data): a query, a fragment or a long path may carry data to the site."""
    try: parts = urllib.parse.urlsplit(url if re.match(r'(?i)https?://', url) else 'https://' + url)
    except ValueError: return True  # cannot be read: asked
    return bool(parts.query or parts.fragment or len(parts.path) > 100)


def _web_actions(data):
    """The card's lines for a web tool's call: each address that carries data, as it is (Zook takes the keys out of it, then names its site
    and shortens it: Redactor.address), never in the line's own words, which the CLI is told too. An address is a field of its own (url, Url), with or without https://, or is
    written among other words (Gemini's prompt)."""
    found = []
    def look(key, value):
        if isinstance(value, dict): [look(k, v) for k, v in value.items()]
        elif isinstance(value, list): [look(key, v) for v in value]
        elif isinstance(value, str): found.extend([value.strip()] if 'url' in key.lower() and value.strip() else WEB_ADDRESS.findall(value))
    look('', data)
    return [zook_gate._hit('send', '開啟網址，網址裡的內容會送到') + (u,) for u in dict.fromkeys(found) if carries_data(u)]


def _patch_takes(text):
    """(marks, takes) of a patch: each marker line as (Add, Update, Delete or Move, path), and each file it leaves without a word of its
    own as (path, the lines it takes out), None for a file written whole with nothing in it."""
    marks, files = [], []
    for line in text.split('\n'):
        found = PATCH_FILE.match(line.strip())
        if found:
            marks.append((found.group(1) or found.group(2), found.group(3)))
            if found.group(1): files.append((marks[-1][0], found.group(3), [], []))
        elif files and not line.startswith(('@@', '***')): files[-1][2 if line.startswith('-') else 3].append(line[1:])
    return marks, [(path, None if what == 'Add' else out) for what, path, out, left in files if what != 'Delete' and not ''.join(left).strip() and (what == 'Add' or out)]


def _patch_data(text):
    """What a patch adds, changes, moves, deletes and empties, as decide() reads it; None when it names no file."""
    (found, takes), moves, last = _patch_takes(text), [], ''
    for what, path in found:
        if what == 'Move' and last: moves.append((last, path))  # Update File: a, then Move to: b
        last = path if what == 'Update' else ''
    return {'paths': [p for _, p in found], 'deleted': [p for what, p in found if what == 'Delete'], 'moves': moves, 'takes': takes} if found else None


PATCHERS = ('apply_patch', 'applypatch')  # Codex puts this program on its shell's path: the patch is its argument, or comes in on its input
PATCH_TEXT = re.compile(r'\*\*\* Begin Patch.*?(?:\*\*\* End Patch|\Z)', re.S)


def _patch_places(command, depth=0):
    """For each apply_patch a shell line runs: (the folder it runs in, or None when not known; every folder it may run in, or None when one
    cannot be known). Followed as the card's paths are (_here): a cd in ( … ), $( … ) or another shell ends with it."""
    gate, fed = zook_gate, []; own, _, unsure = gate.shell_lines(command, fed=fed)
    text = command if fed or unsure else own; out = []
    parts = gate._split(gate._without_inner(text))[0]; frame = gate._frame(parts, gate._JOINS[0], None, bool(fed or unsure))
    gate._LINES.append(text); gate._AT.append(frame); gate._FOLDERS[0] = {}
    try:
        for inner in gate._inner(text) if depth < 4 else (): out += _patch_places(inner, depth + 1) if inner else []
        for n, part in enumerate(parts):
            frame['at'] = n; words = gate._start(gate._redirects(part)[0]); name, args = os.path.basename(words[0]) if words else '', words[1:]
            if name in PATCHERS and args[:1] not in (['--help'], ['-h'], ['--version']): out.append((None if gate._elsewhere(frame) else gate._here(), gate._folders()))
            if name in gate.SHELLS and depth < 4:
                script = next((args[i + 1] for i, a in enumerate(args[:-1]) if re.fullmatch(r'-[a-z]*c[a-z]*', a)), '')
                out += _patch_places(script, depth + 1) if script else []
    finally: gate._LINES.pop(); gate._AT.pop(); gate._FOLDERS[0] = {}
    return out


def _patches(command, cwd):
    """[(patch, folder, folders)] a shell line applies with apply_patch (the folders as in _patch_places); the patch is None when what it
    changes is not on the line."""
    if not any(p in command for p in PATCHERS): return []
    held, zook_gate._CWD[0] = zook_gate._CWD[0], cwd
    try: places = _patch_places(PATCH_TEXT.sub(lambda m: 'PATCH' if m.group().endswith('End Patch') else m.group(), command))  # its text moves nothing
    finally: zook_gate._CWD[0] = held
    if not places: return []
    texts = [t if '\n' in t else t.replace('\\n', '\n') for t in PATCH_TEXT.findall(command)]  # $'…\n…', printf '…\n…'
    if len(texts) != len(places) and any(p != places[0] for p in places):  # which patch goes where is not known
        every = None if any(p[1] is None for p in places) else list(dict.fromkeys(f for p in places for f in p[1]))
        places = [(None, every)] * len(places)
    return [(_patch_data(t),) + places[min(i, len(places) - 1)] for i, t in enumerate(texts)] + [(None,) + p for p in places[len(texts):]]


def _whole(path, lines):
    """Whether these lines are everything the file holds (blank lines aside). A file that is there but cannot be read: taken as so, and asked."""
    left, some = collections.Counter(y.strip() for x in lines for y in x.replace('\r', '\n').split('\n') if y.strip()), False
    try:
        with open(path, encoding='utf-8', errors='replace') as f:
            for line in iter(lambda: f.readline(zook_gate.MAX_INPUT), ''):
                line = line.strip()
                if not line: continue
                if not left[line]: return False  # a line that stays
                left[line] -= 1; some = True
    except (FileNotFoundError, NotADirectoryError): return False
    except OSError: return True
    return some and not any(left.values())


def _opens(command):
    """The program this command leaves open for text typed later (bash, python3 -i x.py), which Codex may not show to any check; or ''."""
    parts, _ = zook_gate._split(zook_gate._without_inner(command)); piped = zook_gate._PIPED[0]
    for n, argv in enumerate(parts):
        words, read, _ = zook_gate._redirects(argv); words = zook_gate._start(words)
        prog, args = os.path.basename(words[0]) if words else '', words[1:]
        shell, python = prog in zook_gate.SHELLS, bool(re.fullmatch(r'python[23]?(\.\d+)?', prog))
        if not (shell or python or prog in zook_gate.INTERPRETERS) or n in piped or read or any(a.startswith('<<') for a in argv): continue
        if any(a in INFO_ONLY or a == '-v' and not shell and not python for a in args): continue
        if not shell and prog not in ('perl', 'ruby') and any(a in ('-i', '--interactive') for a in args): return prog
        if python and any(re.match(r'-[bBdEIOPqRsSuvx]*i', a) for a in zook_gate._own_words(prog, args)): return prog  # -ic CODE: stays open after it
        if any(re.fullmatch(r'-[a-zA-Z]*c[a-zA-Z]*', a) if shell else a in zook_gate.INLINE_FLAGS for a in args): continue  # given what to run
        if not shell and (zook_gate._inline_code(prog, args) is not None or python and zook_gate._letter_values(args, 'm', 'WXcQ')): continue  # written together: -mpytest, -c'…'
        if all(a.startswith('-') for a in args): return prog
    return ''


def _agy_args(args):
    """agy's arguments (CommandLine, Cwd, Path, TargetFile, DirectoryPath, Content, Input, …) under the keys zook_gate.py reads."""
    data, paths = {}, []
    for key, value in args.items():
        low = key.lower()
        if low in ('commandline', 'command', 'input'): data['command'] = value
        elif low in ('content', 'codecontent', 'contents'): data['content'] = value
        elif 'url' in low: data[key] = value  # a web page's address
        elif low == 'emptyfile' and value in (True, 'true'): data.setdefault('content', '')
        elif low == 'targetcontent': data['old_string'] = value
        elif low == 'replacementcontent': data['new_string'] = value
        elif low == 'allowmultiple': data['replace_all'] = value in (True, 'true')
        elif low == 'replacementchunks' and isinstance(value, list): data['_chunks'] = [c for c in value if isinstance(c, dict)]
        elif low == 'cwd' and isinstance(value, str): data['_cwd'] = value
        elif re.search(r'(path|file|directory|dir)s?$', low) or re.fullmatch(r'(source|destination|src|dst|dest|from|to|target)', low):
            paths += [v for v in (value if isinstance(value, list) else [value]) if isinstance(v, str) and v]
            if isinstance(value, str) and re.match(r'(source|src|from|old)', low): data['_src'] = value  # a move's two ends, by name
            elif isinstance(value, str) and re.match(r'(dest|dst|to|new)', low): data['_dst'] = value
    if paths: data['paths'] = paths
    chunks = data.pop('_chunks', [])
    if chunks and not any(str(c.get('ReplacementContent') or '').strip() for c in chunks): data['takes'] = [(p, [str(c.get('TargetContent') or '') for c in chunks]) for p in paths]
    return data


def _key_name(pattern):
    """A file pattern that could name a key file (*.pem, .env*, {id_rsa,x}): its {a,b} spelled out, and each wildcard tried as
    nothing and as a letter, against zook_gate's names of key files."""
    forms = [pattern]
    for _ in range(4):  # {…} inside {…}: a few levels
        forms = [f[:m.start()] + alt + f[m.end():] for f in forms[:64] for m in [re.search(r'\{([^{}]*)\}', f)] if m for alt in m.group(1).split(',')] or forms
    forms = [re.sub(r'\[!?\^?([^\]])[^\]]*\]', c, re.sub(r'[*?]', w, f)) for f in forms[:64] for w in ('', 'x') for c in ('', 'x', r'\1')]  # [ab]: none, a letter, its first
    return any(zook_gate.secret_name(f) for f in forms)


def _gemini_search(tool, data, cwd):
    """Gemini's read_many_files, glob and grep_search, read as the search they are (zook_gate's rule for rg and find): each pattern's
    fixed folder before its first wildcard, from dir_path, or from each of Gemini's folders (its workspace and the home folder, given
    with --include-directories) when there is none. A folder that is or holds keys (the home folder, ~/.ssh) is asked as reading them."""
    home = os.path.expanduser('~')
    where = data.get('dir_path') if isinstance(data.get('dir_path'), str) and data['dir_path'] else ''
    starts = [os.path.join(cwd or home, os.path.expanduser(where))] if where else [cwd or home, home]
    patterns = data['include'] if tool == 'read_many_files' else [data.get('pattern') if tool == 'glob' else '']
    paths, extra = [], str(data.get('include_pattern') or '') if tool == 'grep_search' else ''  # the files a search looks at, a glob too
    if '..' in extra or re.search(r'\{[^}]*/', extra) or (extra and _key_name(os.path.join(cwd or home, extra))): raise ValueError('pattern')
    for raw in patterns:
        text = os.path.expanduser(str(raw or ''))
        for full in [text] if os.path.isabs(text) else [os.path.join(s, text) for s in starts]:
            if GLOB.search(full):
                # .. (also inside {a,b}, which the glob expands) climbs out of the folder, and a {…} holding a / can start elsewhere: refused
                if '..' in full or re.search(r'\{[^}]*/', full): raise ValueError('pattern')
                fixed = GLOB.split(full)[0]
                paths.append((fixed if fixed.endswith('/') else os.path.dirname(fixed)) or '/')
                if _key_name(full): raise ValueError('key file')  # *.pem, .env*: refused (the hook's command says no)
            else: paths.append(full)
    if not paths: raise ValueError('search')  # nothing to read where: refused
    return {'paths': paths + [k for p in paths if os.path.isdir(p) and not zook_gate._holds_secrets(p) for k in _key_files(p)]}


def _key_files(folder, most=20000):
    """The key files a search from this folder could reach (by name, or a link into a key folder), whatever its pattern says, so
    the check asks for them. Links to folders are followed too (Gemini's glob may), each real folder once; a folder that cannot be
    listed, or too much to look through, is refused."""
    def stop(error): raise error
    found, seen, been = [], 0, set()
    for top, dirs, files in os.walk(folder, onerror=stop, followlinks=True):
        real = os.path.realpath(top)
        if real in been: dirs[:] = []; continue  # a link back to a folder already looked through
        been.add(real)
        for name in list(dirs) + files:
            seen += 1
            if seen > most: raise ValueError('too many files')
            path = os.path.join(top, name)
            if zook_gate.secret_name(path) or zook_gate._secret_path(path) or (name in dirs and zook_gate._holds_secrets(path)):
                found.append(path)
                if name in dirs: dirs.remove(name)  # asked about as a whole; not looked into
    return found


def read_event(kind, event):
    """(tool, data, cwd, tool_use_id) as zook_gate.decide reads them."""
    if kind == 'antigravity':
        call = event.get('toolCall') if isinstance(event.get('toolCall'), dict) else {}
        if not isinstance(call.get('args'), dict): raise ValueError('no arguments')  # unexpected: refused
        tool, data = str(call.get('name') or ''), _agy_args(call['args'])
        ident = call.get('id')
    else:
        tool = str(event.get('tool_name') or event.get('toolName') or '')
        data = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else event.get('toolInput')
        if not isinstance(data, dict): raise ValueError('no input')  # unexpected: refused
        data, ident = dict(data), event.get('tool_use_id') or event.get('toolUseId')
        if event.get('toolInputTruncated') is True: raise ValueError('truncated')  # a command cut short cannot be read
        if 'command' not in data and 'cmd' in data: data['command'] = data['cmd']  # Codex's exec_command
        if isinstance(data.get('command'), list):  # an argv: ["bash", "-lc", "…"] is the line itself
            argv = [str(a) for a in data['command']]
            data['command'] = argv[2] if len(argv) == 3 and argv[1] in ('-c', '-lc') else shlex.join(argv)
        for key in ('workdir', 'dir_path', 'cwd'):
            if isinstance(data.get(key), str) and data[key]: data['_cwd'] = data[key]; break
        if kind == 'gemini' and str(event.get('hook_event_name') or '') != 'BeforeTool': raise ValueError('event')  # Gemini lets a silent answer through
        if kind == 'gemini' and tool != 'run_shell_command':  # its file tools: dir_path is what they look in, not where a command runs
            data.pop('_cwd', None)
            need = GEMINI_NEEDS.get(tool)
            if need and not (isinstance(data.get(need), list if need == 'include' else str) and data[need]): raise ValueError('path')
            if tool in ('read_many_files', 'glob', 'grep_search'): tool, data = 'grep_search', _gemini_search(tool, data, str(event.get('cwd') or ''))
            elif isinstance(data.get('dir_path'), str) and 'path' not in data: data['path'] = data['dir_path']
    low = tool.lower()
    if low in ('apply_patch', 'applypatch'):  # Codex: the patch text names the files it adds, changes, moves and deletes
        text = next((data[k] for k in ('command', 'patch', 'input') if isinstance(data.get(k), str)), '')
        data = _patch_data(text)
        if not data: raise ValueError('patch')  # a patch Zook cannot read: refused
    if low == 'write_stdin':  # Codex: text typed into a program that is already open; none only waits for more output
        chars = data.get('chars')
        if chars is not None and not isinstance(chars, str): raise ValueError('chars')
        tool, data = 'typed', {'command': chars or ''}
    tool = NAMES.get(low, tool)
    shell = tool.lower() in zook_gate.SHELL_TOOLS  # Bash, as Codex names it in its event, too
    if shell and not (isinstance(data.get('command'), str) and data['command'].strip()): raise ValueError('command')  # a command it cannot read: refused
    if shell and kind == 'codex': data['opens'] = _opens(data['command'])
    cwd, where = str(event.get('cwd') or ''), str(data.pop('_cwd', '') or '')
    cwd = os.path.join(cwd, where) if where else cwd  # a relative folder is from where the CLI is
    if shell and kind == 'codex': data['patches'] = _patches(data['command'], cwd)
    return tool, data, cwd, str(ident or '')[:100]


def _shell(words, paths, cwd):
    return zook_gate.decide('bash', {'command': ' '.join([words, '--'] + [shlex.quote(p) for p in paths])}, cwd)


def decide(tool, data, cwd):
    """zook_gate.decide. Deleting and moving are read as the rm or mv they are, so the shell's rules apply to them (moving to the Trash
    is deleting); a tool whose name says it deletes or moves, with ends that cannot be told apart, is asked as deleting. A patch is
    checked for each file it deletes and moves, then for the rest, those it empties too, as one write. Every check must allow."""
    src, dst = data.pop('_src', None), data.pop('_dst', None)
    deleted, moves = data.pop('deleted', None) or [], data.pop('moves', None) or []
    patches = data.pop('patches', None)
    if patches: return _with_patches(tool, dict(data), cwd, patches)
    takes, opens, low = data.pop('takes', None) or [], data.pop('opens', ''), tool.lower()
    if low in WEB_TOOLS:
        actions = _web_actions(data)
        if len(actions) > zook_gate.MAX_ACTIONS: return False, '這一步要開太多個帶資料的網址，一張核准卡放不下。請分成幾次。'
        return _asked(actions)
    if low == 'typed':  # to a shell or to another program: read as a command, then as code
        text = data['command'].strip('\x03\x04 \r\n\t')
        if not text or not zook_gate.boundaries('bash', {'command': text}, cwd): text = 'python3 -c ' + shlex.quote(text)
        return zook_gate.decide('bash', {'command': text}, cwd)
    if low != 'delete' and re.search(r'delet|remov|trash|unlink', low):
        return _shell('rm', data['paths'], cwd) if data.get('paths') else (False, '看不出這次要刪除哪些檔案，所以擋下了。')
    if re.search(r'move|renam', low) and not data.get('paths'): return False, '看不出這次搬移的來源和目的地，所以擋下了。'
    if re.search(r'move|renam', low):
        return _shell('mv', [src, dst], cwd) if src and dst else _shell('rm', data['paths'], cwd)
    checks = ([('rm', deleted)] if deleted else []) + [('mv', list(m)) for m in moves]
    for words, paths in checks:
        allowed, why = _shell(words, paths, cwd)
        if not allowed: return allowed, why
    emptied = list(dict.fromkeys(p for p, lines in takes if lines is None or _whole(os.path.join(cwd, os.path.expanduser(p)), lines)))
    if checks:
        rest = [p for p in data['paths'] if p not in deleted]
        if not rest: return True, ''
        data = {'paths': rest}
    if emptied: data['emptied'] = emptied
    allowed, why = zook_gate.decide(tool, data, cwd)
    if not allowed or not opens: return allowed, why
    return _asked([zook_gate._hit('unclear', '開啟「%s」等待輸入，Zook 可能看不到之後輸入的內容' % opens)])


def _with_patches(tool, data, cwd, patches):
    """decide() for a shell line that applies patches: each patch as Codex's own tool is read, and the line itself, on one card."""
    real, held, asked = zook_gate.ask, [], []
    def collect(actions, whole=False): held.extend(a for a in actions if a not in held); return True
    def ask(actions, whole=False):
        first = [] if asked else held; asked.append(True)
        rest = [a for a in actions if a not in first]
        return real(first + rest, whole) if len(first + rest) <= zook_gate.MAX_ACTIONS else real(first, whole) and real(rest, whole)
    try:
        zook_gate.ask = collect
        for patch, folder, folders in patches:
            if not patch: collect([zook_gate._hit('unclear', '（apply_patch 要改的內容看不到）')]); continue
            fixed = all(os.path.isabs(zook_gate._expand(p)) for p in patch['paths'])
            allowed, why = decide('apply_patch', dict(patch), folder or cwd) if folder or fixed else _patch_anywhere(patch, cwd, folders)
            if not allowed: return allowed, why
        if len(held) > zook_gate.MAX_ACTIONS: return False, '這一步要做太多件需要核准的事，一張核准卡放不下。請分成幾次。'
        zook_gate.ask = ask
        allowed, why = decide(tool, data, cwd)
    finally: zook_gate.ask = real
    return (allowed, why) if not allowed or asked else _asked(held, False)


NOWHERE = '（看不出是哪個資料夾）'


def _patch_anywhere(patch, cwd, folders):
    """decide() for a patch whose folder is not known: judged in every folder it may be in, the strictest counting, and what depends on
    the folder says so, so that the card never names a file of the same name elsewhere. No folder known at all: asked."""
    ask, seen = zook_gate.ask, []
    try:
        for folder in (folders or [cwd]) + [os.path.join(cwd, NOWHERE)]:  # the last: what is asked there too does not depend on the folder
            one = []; zook_gate.ask = lambda actions, whole=False: one.extend(actions) or True
            allowed, why = decide('apply_patch', dict(patch), folder)
            if not allowed and NOWHERE not in folder: return allowed, why
            seen.append((folder, one))
    finally: zook_gate.ask = ask
    same, found = seen.pop()[1], [] if folders else [zook_gate._hit('unclear', '（看不出 apply_patch 改的是哪個資料夾裡的檔案）')]
    for folder, actions in seen:
        found += [(k, t) if (k, t) in same else (k, t.replace(zook_gate._where(folder).rstrip('/') + '/', '') + NOWHERE) for k, t in actions]
    if any(len(t) > zook_gate.MAX_TITLE for _, t in found): return False, '看不出 apply_patch 改的是哪個資料夾，檔名又太長，一張核准卡放不下。請寫出完整的資料夾再試。'
    return (True, '') if not found or ask(list(dict.fromkeys(found))) else (False, '')


def _asked(actions, whole=True):
    """(allowed, why) from the user's answer on one card, never 「總是同意」's (whole); nothing to ask is allowed."""
    if not actions or zook_gate.ask(actions, whole): return True, ''
    return False, '沒有獲准（使用者沒有允許，或這一則只能讀）：%s。' % '；'.join(dict.fromkeys(a[1] + '那個網站' * (len(a) > 2) for a in actions))


def _too_long(*_):
    sys.stderr.write('這個動作太長，Zook 的安全檢查讀不完，所以擋下了。請拆成幾個較小的步驟。\n'); sys.stderr.flush()
    os._exit(2)


def _limit_reading():
    """Reading one call ends within READ_LIMIT seconds in all, or it is refused: a CLI may run the tool when its hook runs out of time."""
    asks = zook_gate.ask
    def ask(*given):
        left = signal.setitimer(signal.ITIMER_REAL, 0)[0]
        try: return asks(*given)
        finally: signal.setitimer(signal.ITIMER_REAL, max(left, 0.001))  # goes on from where it stopped
    zook_gate.ask = ask
    signal.signal(signal.SIGALRM, _too_long); signal.setitimer(signal.ITIMER_REAL, READ_LIMIT)


def answer(kind, allowed, why):
    if kind in ('antigravity', 'gemini'): return {'decision': 'allow'} if allowed else {'decision': 'deny', 'reason': why}
    if allowed: return None if kind == 'codex' else {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'allow'}}
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny', 'permissionDecisionReason': why}}


def main():
    kind = sys.argv[1] if len(sys.argv) > 1 else ''
    try:
        if kind not in ('codex', 'grok', 'antigravity', 'gemini', 'claude'): raise ValueError('kind')
        _limit_reading()
        raw = sys.stdin.buffer.read(zook_gate.MAX_INPUT + 1)
        if len(raw) > zook_gate.MAX_INPUT: raise ValueError('too large')
        event = json.loads(raw.decode('utf-8'))
        if not isinstance(event, dict): raise ValueError('not an object')
        if kind != 'gemini' and str(event.get('hook_event_name') or event.get('hookEventName') or '') in ('SessionStart', 'session_start'): return 0
        if kind != 'claude': zook_gate._mark('tool')  # the sign that this hook really runs in this CLI (gate.py checks it after the reply)
        pages = sys.argv[2:3] == ['web']  # a held Grok: only the pages it opens are looked at; its own rules decide the rest
        if pages and str(event.get('tool_name') or event.get('toolName') or '').lower() not in WEB_TOOLS: return 0
        tool, data, cwd, ident = read_event(kind, event)
        zook_gate._TOOL_USE[0] = ident
        allowed, why = decide(tool, data, cwd)
        if allowed and kind == 'gemini' and tool.lower() not in zook_gate.READ_TOOLS: zook_gate._mark('did')  # more than reading: not to be done again
        if not allowed: why += ' 請不要改用其他方法繞過，直接告訴使用者。'
        out = answer(kind, allowed, why) if not (pages and allowed) else None
        if out is not None: print(json.dumps(out, ensure_ascii=False))
        return 0
    except Exception:
        sys.stderr.write('Zook 的安全檢查出錯，所以擋下了這個動作。請直接告訴使用者。\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
