# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load), queues #443 and #444: a ' or " inside a here-document's text or a # comment
is no quote to the shell, but main's reading (shlex over the whole line) takes it as one, and the commands after it became quoted
text: not on the card, or allowed without asking. The line is also read as the shell reads it, with every here-document's text and
every comment left out ($'…' written as plain '…'), and what that reading finds and main's does not is added to main's: the card
only ever gains items, never loses one. Linear: one pass over the line, read again only when what is left out holds a quote."""

import bisect

_OUTER_READ = [False]  # reading the shell's own lines now: never once more inside it
_HIDDEN = [False]  # within one decide(): something was found only by reading the shell's own lines: never 「總是同意」
GLOB_COST = 20000  # #468: the glob reading is read through only while its length × (its ( + 1) stays within this (quick)
COMMENT = re.compile(r'(?:^|[\s;&|(])#')  # #469: where a comment may start, in a shell -c or eval text
GLOB_WHY = '括號裡的 # 是註解還是萬用字元，無法確定'  # #491: said on the card
HIDE_CHARS = set('\'"`\\$(){}')  # in a here-document's text or a comment, what may make main's reading take later lines as quoted text
MARK_WORD = re.compile(r'''(?:[^ \t\n;&|<>()'"\\$]|\\.|\$(?!['"])|\$?'[^'\n]*'|\$?"[^"\n]*")+''')  # a marker as written: shells split words on space and tab only
SHELL_RUNS = re.compile(r'''(?:^|[\s;&|(`=])(?:[^\s;&|()`<>=]*/)?(?:sh|bash|zsh|dash|ksh|fish|csh|tcsh|ash|mksh|busybox|eval|su|xargs|parallel|(?:source|\.)(?=[ \t]+[^\s;&|<>]))(?=[\s;&|()`<>]|$)''')  # #471 (a path's part never holds =: each start looks only to the next =)
AS_ROOT = re.compile(r'''(?:^|[\s;&|(`=])(?:[^\s;&|()`<>=]*/)?(?:sudo|doas)(?=[\s;&|()`<>]|$)''')  # sudo -s, doas -s: a shell reading what it is given
ROOT_SHELL = re.compile(r'''[ \t](?:-[A-Za-z]*[si]|--shell|--login)''')  # -s, -i, -sH, -nu root -s, --shell: any word so begun (no end looked for: linear)


def _shell_runs(text):
    """A shell may run a here-document's text on these lines (#471): a shell, eval, source, su, xargs named, or sudo or doas with
    -s, -i, --shell or --login anywhere after it on the lines (rather too many than one missed: sudo -p 'x;y' -s). Linear: one look each."""
    if SHELL_RUNS.search(text): return True
    m = AS_ROOT.search(text)  # the first sudo: every later word is after it
    return bool(m and ROOT_SHELL.search(text, m.end()))


ANSI = {'n': '\n', 't': '\t', 'r': '\r', 'e': '\x1b', 'E': '\x1b', 'a': '\a', 'b': '\b', 'f': '\f', 'v': '\v', '\\': '\\', "'": "'", '"': '"', '?': '?'}


def _ansi_text(text):
    """What $'…' holds, its escapes read as bash and zsh read them (\\' \\n \\x41 \\101 \\u0067 \\cA); an unknown one keeps its \\."""
    def one(m):
        e = m.group(1)
        if e[0] in 'xuU' and len(e) > 1: return chr(min(int(e[1:], 16), 0x10FFFF))
        if e[0] in '01234567': return chr(int(e, 8) & 0xFF)
        if e[0] == 'c' and len(e) > 1: return chr(ord(e[1]) & 0x1F)
        return ANSI.get(e, '\\' + e)
    return re.sub(r'''\\(x[0-9a-fA-F]{1,2}|u[0-9a-fA-F]{1,4}|U[0-9a-fA-F]{1,8}|[0-7]{1,3}|c.|.)''', one, text, flags=re.S)


def _ansi_end(command, i):
    """Where the $'…' at i ends (after its closing '): \\' does not end it."""
    j = i + 2
    while j < len(command) and command[j] != "'": j += 2 if command[j] == '\\' else 1
    return j + 1


def _ansi(text):
    """$'…' written again as plain '…'."""
    return "'" + _ansi_text(text).replace("'", "'\\''") + "'"


def _marker(word):
    """The word that ends a here-document, from its marker as written: quotes taken away ('E\\OF' keeps its \\, $'…' read)."""
    out = ''
    for m in re.finditer(r'''\$'([^']*)'|\$?'([^']*)'|\$?"([^"]*)"|\\(.)|(.)''', word, flags=re.S):
        out += _ansi_text(m.group(1)) if m.group(1) is not None else next(g for g in m.groups()[1:] if g is not None)
    return out


def shell_lines(command, glob=False, fed=None):
    """(the line as the shell runs it: here-documents' text and the lines ending them, and # comments left out, $'…' as '…';
    whether something left out holds a quote, backslash or backtick, or was rewritten; whether a part could not be read for sure).
    Arithmetic ($(( … )), (( … )), $[ … ]) and ${ … } hold no here-document nor comment; a here-document whose end is not found is
    not taken as one (the lines after it stay). One pass, but for an arithmetic that turns out to be $( ( … ) … ), read again once.
    glob: a # inside ( … ) or `…`, or right after its ), is a letter, not a comment, as in a pattern (#468: bash's extglob @(a|#b),
    zsh's *(#q.), (a|b)#); without it, a comment, as in a subshell.
    fed: a list given gets each here-document's text when a shell may run it (#471: a shell, source, ., eval, su, sudo, xargs named
    anywhere on the shell's own lines: bash <<'EOF', cat <<'EOF' | sh, cat > x.sh <<'EOF' … bash x.sh)."""
    out, i, n, stack, pending, tricky, start, esc, unsure = [], 0, len(command), [''], [], False, 0, -1, False
    closed, index, texts = -1, None, []  # closed: where a $( … ), $(( … )) or $[ … ] ended (a # right after it is a letter of the word)
    while i < n:
        c, top = command[i], stack[-1]
        if top == "'":
            if c == "'": stack.pop()
        elif top == '`':  # a comment in `…` ends at its closing `
            if c == '`': stack.pop()
            elif c == '\\': i += 1
            elif c == '#' and command[i - 1] in ' \t\n;&|(' and not glob:
                end = i
                while end < n and command[end] not in '`\n': end += 2 if command[end] == '\\' else 1
                out.append(command[start:i]); tricky = tricky or bool(set(command[i:end]) & HIDE_CHARS); i = start = min(end, n); continue
        elif top in ('"', '}', '"}') and c == '\\': i += 1
        elif top == '"':
            if c == '"': stack.pop()
            elif command.startswith('$(', i): stack.append('$('); i += 1
            elif command.startswith('${', i): stack.append('"}'); i += 1  # its ' is a letter in zsh (and bash 5.2), a quote in older bash
        elif top in ('}', '"}'):  # ${ … }: quotes inside, never a here-document nor a comment
            if c == '}': stack.pop()
            elif command.startswith("$'", i):
                j = _ansi_end(command, i); out.append(command[start:i] + _ansi(command[i + 2:j - 1])); tricky, i = True, j; start = i; continue
            elif c == "'" and top == '"}': unsure = True
            elif c in '\'"`': stack.append(c)
            elif command.startswith('${', i): stack.append(top); i += 1
            elif command.startswith('$(', i): stack.append('$('); i += 1
        elif isinstance(top, tuple):  # arithmetic; its << written as + (main takes 1<<2 for a here-document)
            if command.startswith(top[0], i): stack.pop(); i += len(top[0]); closed = i - 1 if top[3] else closed; continue  # top: (its end, where to read again, out so far, $)
            if c == ')' and top[0] == '))':  # $((echo a) | cat), ((a); b): no arithmetic, but $( or ( holding a ( … ): read it again so
                stack[-1:] = ['$(' if top[3] else '(', '(']; del out[top[2]:]; start = i = top[1]; tricky = True; continue
            if command.startswith('<<', i): out.append(command[start:i] + '+'); i = start = i + 2; tricky = True; continue
            if c in '([': stack.append(')' if c == '(' else ']')
        elif top in (')', ']'):  # a parenthesis or bracket inside arithmetic
            if c == top: stack.pop()
            elif command.startswith('<<', i): out.append(command[start:i] + '+'); i = start = i + 2; tricky = True; continue
            elif c in '([': stack.append(')' if c == '(' else ']')
        else:  # the shell's own words: '' (the line), '(' (a subshell) or '$(' ($( … ))
            if c == '\\': esc = i + 1; i += 1
            elif c == "'" or c == '`' or c == '"': stack.append(c)
            elif command.startswith("$'", i):  # ANSI-C quotes: \' does not end them
                j = _ansi_end(command, i)
                out.append(command[start:i] + _ansi(command[i + 2:j - 1])); tricky, i = True, j; start = i; continue
            elif command.startswith('$((', i) or command.startswith('$[', i) or command.startswith('((', i) and (i == 0 or command[i - 1] in ' \t\n;&|('):
                end = ']' if command.startswith('$[', i) else '))'; skip = 2 if end == ']' else 2 + (c == '$')
                out.append(command[start:i + skip]); start = i + skip
                stack.append((end, i + skip, len(out), c == '$')); i += skip; continue
            elif command.startswith('${', i): stack.append('}'); i += 1
            elif command.startswith('$(', i): stack.append('$('); i += 1
            elif c == '(': stack.append('$(' if command[i - 1:i] in ('<', '>', '=') else '(')  # <( … ), >( … ), zsh's =( … ): a word
            elif c == ')' and top in ('(', '$('): closed = i if stack.pop() == '$(' or glob else closed
            elif c == '#' and (i == 0 or command[i - 1] in ' \t\n;&|()' and (esc != i - 1 or command[i - 1] == '\n' and command[i - 3:i - 2] in ('', ' ', '\t', '\n', ';', '&', '|')) and closed != i - 1 and not (glob and top == '(')):  # a comment, to its line's end
                end = command.find('\n', i); end = n if end < 0 else end
                out.append(command[start:i]); tricky = tricky or bool(set(command[i:end]) & HIDE_CHARS); i = start = end; continue
            elif command.startswith('<<', i) and not command.startswith('<<<', i) and command[i - 1:i] != '<':
                m = re.compile(r'<<(-?)[ \t]*').match(command, i); w = MARK_WORD.match(command, m.end())
                word = _marker(w.group()) if w else ''
                if w and word and '\n' not in word and (set(w.group()) & set('\'"') or re.fullmatch(r'[\w.@%+:,!/~^\\\r-]+', word)): pending.append((word, bool(m.group(1)))); i = w.end(); continue
                if w: unsure = True  # a[1<<2]=3, <<'a b': not taken as a here-document, and not sure
        if c == '\n' and pending and top in ('', '(', '$('):  # each here-document's text, from the next line to the line holding only its marker
            j, ends = i + 1, []
            if index is None:  # where each line starts, by its text (and without its leading tabs, for <<-): built once (linear)
                index, k = {}, 0
                for line in command.split('\n'):
                    for key in ((False, line), (True, line.lstrip('\t'))): index.setdefault(key, []).append(k)
                    k += len(line) + 1
            for word, tabs in pending:
                places = index.get((tabs, word), []); p = bisect.bisect_left(places, j)
                if p == len(places): break  # never found from here
                ends.append((j, places[p])); j = places[p] + len(command[places[p]:].split('\n', 1)[0]) + 1
            if len(ends) < len(pending):  # an end not found: read on as shell lines, never dropped (a marker read otherwise than the shell does)
                pending, unsure = [], True; i += 1; continue
            out.append(command[start:i + 1])  # each text left out, its end line kept: the line around reads as a here-document with no text
            for k, (a, b) in enumerate(ends):
                tricky = tricky or bool(set(command[a:b]) & HIDE_CHARS); texts.append(command[a:b])
                stop = ends[k + 1][0] if k + 1 < len(ends) else j
                out.append(command[b:stop])
            pending, i = [], j; start = i; continue
        i += 1
    if pending: unsure = True  # the last line's here-document never ended
    out.append(command[start:])
    if fed is not None and texts and _shell_runs(re.sub(r'''['"\\]''', '', ''.join(out))): fed += texts  # 'bash', b\ash: bash
    return ''.join(out), tricky or unsure, unsure


def _covered(hit, left):
    """Which of main's hits not yet answered names all this one names, of the same kind (main's 「刪除檔案 ~/a、~/b、…/#」 holds
    「刪除檔案 ~/a、~/b」); None when none does."""
    names = set(hit[1].split('、'))
    if len(names) < 2: return None  # one name: only the same hit is the same (two variables read alike in plain words are two)
    return next((x for x in left if x[0] == hit[0] and names <= set(x[1].split('、'))), None)


def _unhidden(command, depth, found):
    """main's hits, and after them what the shell's own lines (shell_lines) hold that main's reading missed: each action not already on
    the card, and one 「無法判讀」 when main has none and that reading has one, or a here-document's end was not found. Only when
    something left out could have hidden lines from main's reading."""
    if _OUTER_READ[0] or not isinstance(command, str) or not set(command) & set('#<$'): return found
    fed = []
    outer, tricky, unsure = shell_lines(command, fed=fed)
    if not tricky or outer == command and not unsure: return found
    _OUTER_READ[0] = True
    try: more, other, unsure = _own_lines(command, outer, unsure, fed, depth)
    finally: _OUTER_READ[0] = False
    add = _added(found, more)  # each of main's hits answers one of this reading's, once: the same count in both wordings of a card
    add += _added(found + add, other)  # the glob reading: each hit already on the card answers one of its, once
    _HIDDEN[0] = _HIDDEN[0] or bool(add) or unsure or bool(other)  # not read for sure: never 總是同意 either
    return found + add


def _own_lines(command, outer, unsure, fed, depth):
    """(what the shell's own lines hold, what the glob reading holds, whether a here-document's end was not found): outer is the line
    read so (shell_lines). Each text a shell runs (fed, #471) is read the same way, as that shell's own lines, where the line's cd leads."""
    glob = shell_lines(command, True)[0] if '(' in command or '`' in command else outer  # #468: a # in a pattern is a letter
    more = _command_boundaries(outer, depth) + ([_hit('unclear', '（here-document 的結尾找不到）')] if unsure else [])
    other = [] if glob == outer else [_hit('unclear', '（%s）' % GLOB_WHY)]
    if other and len(glob) * (glob.count('(') + 1) <= GLOB_COST: other = _command_boundaries(glob, depth) + other  # more: 無法判讀 alone (quick)
    if fed and depth >= 4: more.append(_hit('unclear', '（指令包了太多層）')); fed = []
    far, held = _far_host(command) if fed else None, _REMOTE[0]  # ssh host bash -s <<EOF: run on that computer
    if far and not re.search(r'''['"\\]''', re.search(HEREDOC, command).group()) and not any(re.search(r'\\[$`]', text) for text in fed):  # <<EOF: its $( … ) run on this Mac
        here = _inner(command)
        fed = [_without_inner(text) if all(x in here for x in _inner(text)) else text for text in fed]  # read there with the line itself
    _LINES.append(outer)
    try:
        for text in fed:
            inner = []
            lines, _, end = shell_lines(text, fed=inner)
            _REMOTE[0] = far[0] if far else held
            m, o, end = _own_lines(text, lines, end, inner, depth + 1)
            more += _far(m, far[0]) if far else m; other += o; unsure = unsure or end
    finally: _LINES.pop(); _REMOTE[0] = held
    return more, other, unsure


def _added(found, more):
    """What of more is not on the card yet: each hit already on it answers one of more's, once; one 「無法判讀」 at most, and the glob
    reading's own reason once (#491: the card says it, from a text read inside too)."""
    add, left = [], list(found)
    for hit in more:
        same = hit if hit in left else _covered(hit, left)
        if same: left.remove(same); continue
        less = next((x for x in left if hit[0] == x[0] == 'send' and hit[1].startswith((x[1] + '，', x[1] + '（'))), None)  # the same sending, said closer (ssh host, and what it runs there)
        if less: left.remove(less); found[found.index(less)] = hit; continue
        if hit[0] == 'unclear' and any(k == 'unclear' for k, _ in found + add) and not (GLOB_WHY in hit[1] and not any(GLOB_WHY in t for _, t in found + add)): continue
        add.append(hit)
    return add


def _script_lines(script, depth):
    """#469: what a shell -c or eval runs (bash -c "…", eval '…'). main's _split read its newlines as ' ; ', so a # comment with a quote
    in it took every line after it: read once more with each ' ; ' a new line, and what only that finds is added (never 總是同意)."""
    found = command_boundaries(script, depth)
    start = COMMENT.search(script)  # the first comment: what follows it holds every later one's text (one look, linear)
    rest = script[start.end():] if start else ''
    hiding = bool(set(rest) & set('\'"`')) or '$(' in rest
    if ' ; ' not in script or depth > 4 or not (hiding or '<<' in script or "$'" in script): return found  # nothing to hide lines
    was, _OUTER_READ[0] = _OUTER_READ[0], False
    try: add = _added(found, command_boundaries(script.replace(' ; ', '\n'), depth))
    finally: _OUTER_READ[0] = was
    if hiding and ' ; ' in rest:  # a comment holding ' ; ' and a quote: which ' ; ' was a new line is not known
        add += _added(found + add, [_hit('unclear', '（shell -c 或 eval 的內容換行位置無法確定）')]); _HIDDEN[0] = True
    _HIDDEN[0] = _HIDDEN[0] or bool(add)
    return found + add
