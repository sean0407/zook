#!/usr/bin/env python3
"""The 「先問」 gate for Codex, Grok, Antigravity (#390) and Gemini (#392): their own PreToolUse hook, set up by Zook for a reply with the whole Mac.

The checking is zook_gate.py, exactly as for Claude and Cursor; this file only reads each CLI's event and answers in its words.
Usage: cli_gate.py codex|grok|antigravity|gemini, with the event on stdin. Checked on the real CLIs (2026-11-30):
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
import json, os, re, shlex, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zook_gate  # noqa: E402  (next to this file)

# Each CLI's own tool names, as the names zook_gate.py reads (its SHELL_TOOLS, READ_TOOLS, WRITE_TOOLS, 'delete').
NAMES = {'run_terminal_command': 'bash', 'run_shell_command': 'bash', 'run_command': 'bash', 'send_command_input': 'bash', 'exec_command': 'bash', 'shell': 'bash', 'local_shell': 'bash',
         'read_file': 'read', 'read_many_files': 'read', 'view_file': 'read', 'view_file_outline': 'read', 'view_content_chunk': 'read', 'read_notebook': 'read',
         'search_replace': 'edit', 'replace': 'edit', 'hashline_edit': 'edit', 'replace_file_content': 'edit', 'multi_replace_file_content': 'edit', 'edit_notebook': 'edit',
         'write_file': 'write', 'write_to_file': 'write', 'grep_search': 'grep', 'find_by_name': 'grep', 'list_directory': 'list_dir',
         'delete_file': 'delete', 'delete_directory': 'delete'}
GEMINI_NEEDS = {'write_file': 'file_path', 'replace': 'file_path', 'read_file': 'file_path', 'read_many_files': 'include', 'list_directory': 'dir_path'}  # a call without it: refused
GLOB = re.compile(r'[*?\[{]')
PATCH_FILE = re.compile(r'^\*\*\* (Add|Update|Delete) File: (.+?)\s*$|^\*\*\* Move to: (.+?)\s*$', re.M)


def _agy_args(args):
    """agy's arguments (CommandLine, Cwd, Path, TargetFile, DirectoryPath, Content, Input, …) under the keys zook_gate.py reads."""
    data, paths = {}, []
    for key, value in args.items():
        low = key.lower()
        if low in ('commandline', 'command', 'input'): data['command'] = value
        elif low in ('content', 'codecontent', 'contents'): data['content'] = value
        elif low == 'cwd' and isinstance(value, str): data['_cwd'] = value
        elif re.search(r'(path|file|directory|dir)s?$', low) or re.fullmatch(r'(source|destination|src|dst|dest|from|to|target)', low):
            paths += [v for v in (value if isinstance(value, list) else [value]) if isinstance(v, str) and v]
            if isinstance(value, str) and re.match(r'(source|src|from|old)', low): data['_src'] = value  # a move's two ends, by name
            elif isinstance(value, str) and re.match(r'(dest|dst|to|new)', low): data['_dst'] = value
    if paths: data['paths'] = paths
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
        found, moves, last = PATCH_FILE.findall(text), [], ''
        if not found: raise ValueError('patch')  # a patch Zook cannot read: refused
        for m in found:
            if m[2] and last: moves.append((last, m[2]))  # Update File: a, then Move to: b
            last = m[1] if m[0] == 'Update' else ''
        data = {'paths': [m[1] or m[2] for m in found], 'deleted': [m[1] for m in found if m[0] == 'Delete'], 'moves': moves}
    tool = NAMES.get(low, tool)
    if tool == 'bash' and not (isinstance(data.get('command'), str) and data['command'].strip()): raise ValueError('command')  # a command it cannot read: refused
    cwd, where = str(event.get('cwd') or ''), str(data.pop('_cwd', '') or '')
    cwd = os.path.join(cwd, where) if where else cwd  # a relative folder is from where the CLI is
    return tool, data, cwd, str(ident or '')[:100]


def _shell(words, paths, cwd):
    return zook_gate.decide('bash', {'command': ' '.join([words, '--'] + [shlex.quote(p) for p in paths])}, cwd)


def decide(tool, data, cwd):
    """zook_gate.decide. Deleting and moving are read as the rm or mv they are, so the shell's rules apply to them (moving to the Trash
    is deleting); a tool whose name says it deletes or moves, with ends that cannot be told apart, is asked as deleting. A patch is
    checked for each file it deletes and moves, then for the rest as a write. Every check must allow."""
    src, dst = data.pop('_src', None), data.pop('_dst', None)
    deleted, moves = data.pop('deleted', None) or [], data.pop('moves', None) or []
    low = tool.lower()
    if low != 'delete' and re.search(r'delet|remov|trash|unlink', low):
        return _shell('rm', data['paths'], cwd) if data.get('paths') else (False, '看不出這次要刪除哪些檔案，所以擋下了。')
    if re.search(r'move|renam', low) and not data.get('paths'): return False, '看不出這次搬移的來源和目的地，所以擋下了。'
    if re.search(r'move|renam', low):
        return _shell('mv', [src, dst], cwd) if src and dst else _shell('rm', data['paths'], cwd)
    checks = ([('rm', deleted)] if deleted else []) + [('mv', list(m)) for m in moves]
    for words, paths in checks:
        allowed, why = _shell(words, paths, cwd)
        if not allowed: return allowed, why
    if checks:
        rest = [p for p in data['paths'] if p not in deleted]
        if not rest: return True, ''
        data = {'paths': rest}
    return zook_gate.decide(tool, data, cwd)


def answer(kind, allowed, why):
    if kind in ('antigravity', 'gemini'): return {'decision': 'allow'} if allowed else {'decision': 'deny', 'reason': why}
    if allowed: return None if kind == 'codex' else {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'allow'}}
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny', 'permissionDecisionReason': why}}


def main():
    kind = sys.argv[1] if len(sys.argv) > 1 else ''
    try:
        if kind not in ('codex', 'grok', 'antigravity', 'gemini'): raise ValueError('kind')
        raw = sys.stdin.buffer.read(zook_gate.MAX_INPUT + 1)
        if len(raw) > zook_gate.MAX_INPUT: raise ValueError('too large')
        event = json.loads(raw.decode('utf-8'))
        if not isinstance(event, dict): raise ValueError('not an object')
        if kind != 'gemini' and str(event.get('hook_event_name') or event.get('hookEventName') or '') in ('SessionStart', 'session_start'): return 0
        zook_gate._mark('tool')  # the sign that this hook really runs in this CLI (gate.py checks it after the reply)
        tool, data, cwd, ident = read_event(kind, event)
        zook_gate._TOOL_USE[0] = ident
        allowed, why = decide(tool, data, cwd)
        if not allowed: why += ' 請不要改用其他方法繞過，直接告訴使用者。'
        out = answer(kind, allowed, why)
        if out is not None: print(json.dumps(out, ensure_ascii=False))
        return 0
    except Exception:
        sys.stderr.write('Zook 的安全檢查出錯，所以擋下了這個動作。請直接告訴使用者。\n')
        return 2


if __name__ == '__main__':
    sys.exit(main())
