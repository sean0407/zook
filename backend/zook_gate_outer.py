# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load), queues #443 and #444: a ' or " inside a here-document's text or a # comment
is no quote to the shell, but main's reading (shlex over the whole line) takes it as one, and the commands after it became quoted
text: not on the card, or allowed without asking. The line is also read as the shell reads it, with every here-document's text and
every comment left out ($'…' written as plain '…'), and what that reading finds and main's does not is added to main's: the card
only ever gains items, never loses one. Linear: one pass over the line, read again only when what is left out holds a quote."""

_OUTER_READ = [False]  # reading the shell's own lines now: never once more inside it
_HIDDEN = [False]  # within one decide(): something was found only by reading the shell's own lines: never 「總是同意」
HIDE_CHARS = set('\'"`\\')  # in a here-document's text or a comment, what may make main's reading take later lines as quoted text
MARK_WORD = re.compile(r'''(?:[^ \t\n;&|<>()'"\\$]|\\.|\$(?!['"])|\$?'[^'\n]*'|\$?"[^"\n]*")+''')  # a marker as written: shells split words on space and tab only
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


def _ansi(text):
    """$'…' written again as plain '…'."""
    return "'" + _ansi_text(text).replace("'", "'\\''") + "'"


def _marker(word):
    """The word that ends a here-document, from its marker as written: quotes taken away ('E\\OF' keeps its \\, $'…' read)."""
    out = ''
    for m in re.finditer(r'''\$'([^']*)'|\$?'([^']*)'|\$?"([^"]*)"|\\(.)|(.)''', word, flags=re.S):
        out += _ansi_text(m.group(1)) if m.group(1) is not None else next(g for g in m.groups()[1:] if g is not None)
    return out


def shell_lines(command):
    """(the line as the shell runs it: here-documents' text and the lines ending them, and # comments left out, $'…' as '…';
    whether something left out holds a quote, backslash or backtick, or was rewritten; whether a part could not be read for sure).
    Arithmetic ($(( … )), (( … )), $[ … ]) and ${ … } hold no here-document nor comment; a here-document whose end is not found is
    not taken as one (the lines after it stay). One pass, but for an arithmetic that turns out to be $( ( … ) … ), read again once."""
    out, i, n, stack, pending, tricky, start, esc, unsure = [], 0, len(command), [''], [], False, 0, -1, False
    while i < n:
        c, top = command[i], stack[-1]
        if top == "'":
            if c == "'": stack.pop()
        elif top == '`' and c == '`': stack.pop()
        elif top in ('"', '`', '}') and c == '\\': i += 1
        elif top == '"':
            if c == '"': stack.pop()
            elif command.startswith('$(', i): stack.append('('); i += 1
            elif command.startswith('${', i): stack.append('}'); i += 1
        elif top == '}':  # ${ … }: quotes inside, never a here-document nor a comment
            if c == '}': stack.pop()
            elif c in '\'"`': stack.append(c)
            elif command.startswith('${', i): stack.append('}'); i += 1
        elif isinstance(top, tuple):  # arithmetic; its << written as * (main takes 1<<2 for a here-document)
            if command.startswith(top[0], i): stack.pop(); i += len(top[0]); continue  # top: (its end, where to read again, out so far)
            if c == ')' and top[0] == '))':  # $((echo a) | cat), ((a); b): no arithmetic, but $( or ( holding a ( … ): read it again so
                stack[-1:] = ['(', '(']; del out[top[2]:]; start = i = top[1]; tricky = True; continue
            if command.startswith('<<', i): out.append(command[start:i] + '*'); i = start = i + 2; tricky = True; continue
            if c in '([': stack.append(')' if c == '(' else ']')
        elif top in (')', ']'):  # a parenthesis or bracket inside arithmetic
            if c == top: stack.pop()
            elif command.startswith('<<', i): out.append(command[start:i] + '*'); i = start = i + 2; tricky = True; continue
            elif c in '([': stack.append(')' if c == '(' else ']')
        else:  # the shell's own words: '' (the line) or '(' ($( … ) or a subshell)
            if c == '\\': esc = i + 1; i += 1
            elif c == "'" or c == '`' or c == '"': stack.append(c)
            elif command.startswith("$'", i):  # ANSI-C quotes: \' does not end them
                j = i + 2
                while j < n and command[j] != "'": j += 2 if command[j] == '\\' else 1
                out.append(command[start:i] + _ansi(command[i + 2:j])); tricky, i = True, j + 1; start = i; continue
            elif command.startswith('$((', i) or command.startswith('$[', i) or command.startswith('((', i) and (i == 0 or command[i - 1] in ' \t\n;&|('):
                end = ']' if command.startswith('$[', i) else '))'; skip = 2 if end == ']' else 2 + (c == '$')
                out.append(command[start:i + skip]); start = i + skip
                stack.append((end, i + skip, len(out))); i += skip; continue
            elif command.startswith('${', i): stack.append('}'); i += 1
            elif command.startswith('$(', i): stack.append('('); i += 1
            elif c == '(': stack.append('(')
            elif c == ')' and top == '(': stack.pop()
            elif c == '#' and (i == 0 or command[i - 1] in ' \t\n;&|()' and esc != i - 1):  # a comment, to the end of its line
                end = command.find('\n', i); end = n if end < 0 else end
                out.append(command[start:i]); tricky = tricky or bool(set(command[i:end]) & HIDE_CHARS); i = start = end; continue
            elif command.startswith('<<', i) and not command.startswith('<<<', i) and command[i - 1:i] != '<':
                m = re.compile(r'<<(-?)[ \t]*').match(command, i); w = MARK_WORD.match(command, m.end())
                if w: pending.append((_marker(w.group()), bool(m.group(1)), w.end())); i = w.end(); continue
            elif c == '\n' and pending:  # each here-document's text, from the next line to the line holding only its marker
                j, found = i + 1, True
                for word, tabs, _ in pending:
                    while j < n:
                        end = command.find('\n', j); end = n if end < 0 else end
                        line, j = command[j:end], end + 1
                        if (line.lstrip('\t') if tabs else line) == word: break
                    else: found = False
                if not found:  # an end not found: read on as shell lines, never dropped (a marker read otherwise than the shell does)
                    pending, unsure = [], True; i += 1; continue
                tricky = tricky or bool(set(command[i + 1:j]) & HIDE_CHARS)
                out.append(command[start:i + 1]); pending, i = [], j; start = i; continue
        i += 1
    if pending: unsure = True  # the last line's here-document never ended
    out.append(command[start:])
    return ''.join(out), tricky or unsure, unsure


def _covered(hit, found):
    """The same kind is on the card already naming all this one names (main's 「刪除檔案 ~/a、~/b、…/#」 holds 「刪除檔案 ~/a、~/b」)."""
    names = set(hit[1].split('、'))
    return any(k == hit[0] and names <= set(t.split('、')) for k, t in found)


def _unhidden(command, depth, found):
    """main's hits, and after them what the shell's own lines (shell_lines) hold that main's reading missed: each action not already on
    the card, and one 「無法判讀」 when main has none and that reading has one, or a here-document's end was not found. Only when
    something left out could have hidden lines from main's reading."""
    if _OUTER_READ[0] or not isinstance(command, str) or not set(command) & set('#<$'): return found
    outer, tricky, unsure = shell_lines(command)
    if not tricky or outer == command and not unsure: return found
    _OUTER_READ[0] = True
    try: more = _command_boundaries(outer, depth) + ([_hit('unclear', '（here-document 的結尾找不到）')] if unsure else [])
    finally: _OUTER_READ[0] = False
    add = []
    for hit in more:
        if hit in found or hit in add or _covered(hit, found + add) or hit[0] == 'unclear' and any(k == 'unclear' for k, _ in found + add): continue
        add.append(hit)
    _HIDDEN[0] = _HIDDEN[0] or bool(add) or unsure  # not read for sure: never 總是同意 either
    return found + add
