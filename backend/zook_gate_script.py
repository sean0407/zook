# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load): a script file a command runs (bash x.sh, python3 x.py, ./x.sh) is read
as the line would be, since what it does is in the file, not the line (review of PR #164)."""

SYSTEM_PROGRAMS = ('/bin/', '/sbin/', '/usr/bin/', '/usr/sbin/', '/usr/libexec/', '/System/')  # macOS's own, sealed: not written by a Bot
BINARY_MAGIC = (b'\x7fELF', b'\xcf\xfa\xed\xfe', b'\xce\xfa\xed\xfe', b'\xca\xfe\xba\xbe', b'\xfe\xed\xfa')
SHELL_VALUED = {'-o', '+o', '-O', '+O'}  # bash -o pipefail: an option's name, never a file

SCRIPT_RUNNERS = {'cProfile', 'profile', 'pdb', 'trace', 'runpy'}  # python3 -m NAME x.py: runs the script named after it


def _script_bytes(place):
    """What is in a script file; None when it is too big to read. Only a plain file: a pipe could keep the check waiting."""
    with os.fdopen(os.open(place, os.O_RDONLY | os.O_NONBLOCK), 'rb') as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode): raise OSError('not a plain file')
        data = f.read(512 * 1024 + 1)
    return data if len(data) <= 512 * 1024 else None


def _script_file(name, word, args, whole, depth):
    """A script file the command runs (bash x.sh, source x.sh, python3 x.py, deno run x.ts, ./x.sh): what it does is in the file, not
    the line, so the file is read as the line would be. The script is the first word that is a file there (options, their values and
    subcommands such as run are not); a file named twice in the line (it may be written by this same line before it runs), one Zook
    cannot read, or one too big, is asked."""
    shell, found = name in SHELLS or name in ('source', '.'), []
    if name in SHELLS | INTERPRETERS | {'source', '.'} or re.fullmatch(r'python[23]?(\.\d+)?', name):
        after = args[args.index('--') + 1:] if '--' in args else []  # after --, every word is a name, even one starting with -
        args = args[:args.index('--')] if '--' in args else args
        own = args if shell else _own_words(name, args)
        local = _python_file(name, own, _line_folders(whole) or _folders()) if name.startswith('python') else ''
        if local: found += _script_file(name, word, [local], '', depth)  # -m NAME, FOLDER
        if not shell and (any(a in INLINE_FLAGS and (a != '-r' or name == 'php') for a in own) or '-m' in own and own[-1] not in SCRIPT_RUNNERS): return found  # node -r loads a file
        if name in SHELLS and any(re.fullmatch(r'-[a-zA-Z]*c[a-zA-Z]*', a) for a in args): return []
        if name in SHELLS and any(re.fullmatch(r'-[a-zA-Z]*n[a-zA-Z]*', a) for a in args): return []  # bash -n: read, never run
        if shell:  # the script is the first word that is a file; what follows it are its arguments
            words, skip = [], False
            for a in args:
                if skip: skip = False; continue
                if a in SHELL_VALUED: skip = True; continue
                if a != '--' and not a.startswith(('-', '+')): words.append(a)
        else:  # every word that is a file: the script, and what --require, --import, -r … load and run with it (a data file is read too)
            if any(a in INLINE_FLAGS and (a != '-r' or name == 'php') for a in args) or '-m' in args: args = args[:len(own) + ('-m' in own)]  # x.py -p 80: its own options, main read none of it
            words = [a.split('=', 1)[1] if a.startswith('-') else a for a in args if not a.startswith(('-', '+')) or a.startswith('-') and '=' in a]
        words += after
    elif '/' in word and not _expand(word).startswith(SYSTEM_PROGRAMS): words = [word]  # ./x.sh, ~/bin/tool, /usr/local/bin/tool
    else: return []
    folders = _line_folders(whole)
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
            try: data = _script_bytes(place)
            except OSError: found.append(_hit('unclear', '（腳本 %s 讀不到）' % _word(path))); continue
            if data is None: found.append(_hit('unclear', '（腳本 %s 太大，讀不完）' % _word(path))); continue
            if data.startswith(BINARY_MAGIC) and not shell and name not in INTERPRETERS: continue  # a built program: not readable as a script
            _script_read(place, data)  # looked at again once the user has allowed it
            text = data.decode('utf-8', 'replace')
            first = text.split('\n', 1)[0]
            if shell or first.startswith('#!') and re.search(r'\b(?:ba|z|k|da|fi)?sh\b', first) and not re.search(r'python|node|perl|ruby|php|osascript|deno|bun', first):
                found += command_boundaries(text, depth + 1)
            else: found += ([_hit('unclear', '（腳本 %s 的程式碼可能刪檔、對外送出或讀取金鑰）' % _word(path))] if code_hints(text) else []) + _code_places(text)
        if shell or '/' in word and name not in INTERPRETERS: return found  # a shell runs the first file; the rest are its arguments
    return found
