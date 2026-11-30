#!/usr/bin/env python3
"""The 「先問」 gate for Codex, Grok and Antigravity (#390): their own PreToolUse hook, set up by Zook for a reply with the whole Mac.

The checking is zook_gate.py, exactly as for Claude and Cursor; this file only reads each CLI's event and answers in its words.
Usage: cli_gate.py codex|grok|antigravity, with the event on stdin. Checked on the real CLIs (2026-11-30):
  codex 0.172   hooks given with -c hooks.PreToolUse=… run only with --dangerously-bypass-hook-trust; the event is Claude's
                (tool_name, tool_input, cwd, tool_use_id). It refuses an "allow" answer, so an allowed call gets no answer at all.
  grok 1.0.92   hooks in the workspace's .grok/hooks/ (the folder is trusted with --trust); the event carries Claude's names too
                (tool_name run_terminal_command, read_file, write, search_replace). failClosed makes a crash a refusal.
  agy 1.5.20    hooks in the workspace's .agents/hooks.json; the event is {toolCall: {id, name, args: {CommandLine, Path, …}}, cwd};
                the answer is {decision: allow|deny, reason}. A hook that fails stops the tool.
Anything unexpected is a refusal: exit 2, which every one of them treats as "do not run it".
"""
import json, os, re, shlex, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import zook_gate  # noqa: E402  (next to this file)

# Each CLI's own tool names, as the names zook_gate.py reads (its SHELL_TOOLS, READ_TOOLS, WRITE_TOOLS, 'delete').
NAMES = {'run_terminal_command': 'bash', 'run_command': 'bash', 'send_command_input': 'bash', 'exec_command': 'bash', 'shell': 'bash', 'local_shell': 'bash',
         'read_file': 'read', 'view_file': 'read', 'view_file_outline': 'read', 'view_content_chunk': 'read', 'read_notebook': 'read',
         'search_replace': 'edit', 'hashline_edit': 'edit', 'replace_file_content': 'edit', 'multi_replace_file_content': 'edit', 'edit_notebook': 'edit',
         'write_file': 'write', 'write_to_file': 'write', 'grep_search': 'grep', 'find_by_name': 'grep', 'list_directory': 'list_dir',
         'delete_file': 'delete', 'delete_directory': 'delete'}
PATCH_FILE = re.compile(r'^\*\*\* (Add|Update|Delete) File: (.+?)\s*$|^\*\*\* Move to: (.+?)\s*$', re.M)


def _agy_args(args):
    """agy's arguments (CommandLine, Cwd, Path, TargetFile, DirectoryPath, Content, Input, …) under the keys zook_gate.py reads."""
    data, paths = {}, []
    for key, value in args.items():
        low = key.lower()
        if low in ('commandline', 'command', 'input') and isinstance(value, str): data['command'] = value
        elif low in ('content', 'codecontent', 'contents'): data['content'] = value
        elif low == 'cwd' and isinstance(value, str): data['_cwd'] = value
        elif re.search(r'(path|file|directory|dir)s?$', low):
            paths += [v for v in (value if isinstance(value, list) else [value]) if isinstance(v, str) and v]
    if paths: data['paths'] = paths
    return data


def read_event(kind, event):
    """(tool, data, cwd, tool_use_id) as zook_gate.decide reads them."""
    if kind == 'antigravity':
        call = event.get('toolCall') if isinstance(event.get('toolCall'), dict) else {}
        tool, data = str(call.get('name') or ''), _agy_args(call.get('args') if isinstance(call.get('args'), dict) else {})
        ident = call.get('id')
    else:
        tool = str(event.get('tool_name') or event.get('toolName') or '')
        data = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else event.get('toolInput') if isinstance(event.get('toolInput'), dict) else {}
        data, ident = dict(data), event.get('tool_use_id') or event.get('toolUseId')
        if event.get('toolInputTruncated') is True: raise ValueError('truncated')  # a command cut short cannot be read
        if not isinstance(data.get('command'), str) and isinstance(data.get('cmd'), str): data['command'] = data['cmd']  # Codex's exec_command
        if isinstance(data.get('command'), list):  # an argv: ["bash", "-lc", "…"] is the line itself
            argv = [str(a) for a in data['command']]
            data['command'] = argv[2] if len(argv) == 3 and argv[1] in ('-c', '-lc') else shlex.join(argv)
        for key in ('workdir', 'dir_path', 'cwd'):
            if isinstance(data.get(key), str) and data[key]: data['_cwd'] = data[key]; break
    low = tool.lower()
    if low in ('apply_patch', 'applypatch'):  # Codex: the patch text names the files it adds, changes, moves and deletes
        text = next((data[k] for k in ('command', 'patch', 'input') if isinstance(data.get(k), str)), '')
        found = PATCH_FILE.findall(text)
        data = {'paths': [m[1] or m[2] for m in found], 'deleted': [m[1] for m in found if m[0] == 'Delete']}
    tool = NAMES.get(low, tool)
    cwd = str(data.pop('_cwd', '') or event.get('cwd') or '')
    return tool, data, cwd, str(ident or '')[:100]


def decide(tool, data, cwd):
    """zook_gate.decide. A patch's deleted files and a move are read as the rm or mv they are, so the shell's rules apply to them
    (moving to the Trash is deleting); a patch that also changes other files is then checked for those as a write."""
    deleted = data.pop('deleted', None)
    if deleted:
        allowed, why = zook_gate.decide('bash', {'command': 'rm -- ' + ' '.join(shlex.quote(p) for p in deleted)}, cwd)
        rest = [p for p in data['paths'] if p not in deleted]
        if not allowed or not rest: return allowed, why
        data = {'paths': rest}
    if tool == 'move' and data.get('paths'): tool, data = 'bash', {'command': 'mv -- ' + ' '.join(shlex.quote(p) for p in data['paths'])}
    return zook_gate.decide(tool, data, cwd)


def answer(kind, allowed, why):
    if kind == 'antigravity': return {'decision': 'allow'} if allowed else {'decision': 'deny', 'reason': why}
    if allowed: return None if kind == 'codex' else {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'allow'}}
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny', 'permissionDecisionReason': why}}


def main():
    kind = sys.argv[1] if len(sys.argv) > 1 else ''
    try:
        if kind not in ('codex', 'grok', 'antigravity'): raise ValueError('kind')
        raw = sys.stdin.buffer.read(zook_gate.MAX_INPUT + 1)
        if len(raw) > zook_gate.MAX_INPUT: raise ValueError('too large')
        event = json.loads(raw.decode('utf-8'))
        if not isinstance(event, dict): raise ValueError('not an object')
        if str(event.get('hook_event_name') or event.get('hookEventName') or '') in ('SessionStart', 'session_start'): return 0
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
