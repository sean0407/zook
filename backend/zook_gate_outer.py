# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load), queues #443 and #444: a ' or " inside a here-document's text or a # comment
is no quote to the shell, but main's reading (shlex over the whole line) takes it as one, and the commands after it became quoted
text: not on the card, or allowed without asking. The line is also read as the shell reads it, with every here-document's text and
every comment left out ($'…' written as plain '…'), and what that reading finds and main's does not is added to main's: the card
only ever gains items, never loses one. Linear: one pass over the line, read again only when what is left out holds a quote."""

_OUTER_READ = [False]  # reading the shell's own lines now: never once more inside it
_HIDDEN = [False]  # within one decide(): something was found only by reading the shell's own lines: never 「總是同意」
HIDE_CHARS = set('\'"`\\')  # in a here-document's text or a comment, what may make main's reading take later lines as quoted text
OUTER_MARK = re.compile(r'''<<(-?)[ \t]*((?:[^\s;&|<>()'"\\]|\\.|'[^'\n]*'|"[^"\n]*")+)''')  # a here-document's marker, quotes and all


def _ansi(text):
    """What $'…' holds, with its escapes read (\\' \\n \\x41 \\101), written again inside plain '…'."""
    out = re.sub(r'''\\(x[0-9a-fA-F]{1,2}|[0-7]{1,3}|.)''', lambda m: chr(int(m.group(1)[1:], 16)) if m.group(1)[0] == 'x' and len(m.group(1)) > 1
                 else chr(int(m.group(1), 8)) if m.group(1)[0] in '01234567' else {'n': '\n', 't': '\t', 'r': '\r', 'e': '\x1b', 'a': '\a', 'b': '\b',
                 'f': '\f', 'v': '\v'}.get(m.group(1), m.group(1)), text, flags=re.S)
    return "'" + out.replace("'", "'\\''") + "'"


def shell_lines(command):
    """(the line as the shell runs it: here-documents' text and the lines ending them, and # comments left out, $'…' as '…';
    whether something left out holds a quote, backslash or backtick, or a $'…' was rewritten). Arithmetic $(( … )) and (( … )) is
    no here-document (1<<2). In one pass."""
    out, i, n, stack, pending, tricky, start = [], 0, len(command), [''], [], False, 0
    while i < n:
        c, top = command[i], stack[-1]
        if top == "'":
            if c == "'": stack.pop()
        elif top == '`' and c == '`': stack.pop()
        elif top in '"`' and c == '\\': i += 1
        elif top == '"':
            if c == '"': stack.pop()
            elif command.startswith('$(', i): stack.append('('); i += 1
        elif top == '))':  # arithmetic: no here-document, no comment; its << written as * (main takes 1<<2 for a here-document)
            if command.startswith('))', i): stack.pop(); i += 1
            elif command.startswith('<<', i): out.append(command[start:i] + '*'); i = start = i + 2; tricky = True; continue
            elif c == '(': stack.append(')')
        else:  # the shell's own words: '' (the line), '(' ($( … ) or a subshell), ')' (a parenthesis inside arithmetic)
            if top == ')':
                if c == ')': stack.pop()
                elif c == '(': stack.append(')')
            elif c == '\\': i += 1
            elif c == "'" or c == '`' or c == '"': stack.append(c)
            elif command.startswith("$'", i):  # ANSI-C quotes: \' does not end them
                j = i + 2
                while j < n and command[j] != "'": j += 2 if command[j] == '\\' else 1
                out.append(command[start:i] + _ansi(command[i + 2:j])); tricky, i = True, j + 1; start = i; continue
            elif command.startswith('$((', i) or command.startswith('((', i) and (i == 0 or command[i - 1] in ' \t\n;&|('): stack.append('))'); i += 2 + (c == '$'); continue
            elif command.startswith('$(', i): stack.append('('); i += 1
            elif c == '(': stack.append('(')
            elif c == ')' and top == '(': stack.pop()
            elif c == '#' and (i == 0 or command[i - 1] in ' \t\n;&|()'):  # a comment, to the end of its line
                end = command.find('\n', i); end = n if end < 0 else end
                out.append(command[start:i]); tricky = tricky or bool(set(command[i:end]) & HIDE_CHARS); i = start = end; continue
            elif command.startswith('<<', i) and not command.startswith('<<<', i) and command[i - 1:i] != '<':
                m = OUTER_MARK.match(command, i)
                if m: pending.append((re.sub(r'''\\(.)|['"]''', lambda x: x.group(1) or '', m.group(2)), bool(m.group(1)))); i = m.end(); continue
            elif c == '\n' and pending:  # each here-document's text, from the next line to the line holding only its marker
                out.append(command[start:i + 1]); j = i + 1
                for word, tabs in pending:
                    while j < n:
                        end = command.find('\n', j); end = n if end < 0 else end
                        line, j = command[j:end], end + 1
                        tricky = tricky or bool(set(line) & HIDE_CHARS)
                        if (line.lstrip('\t') if tabs else line) == word: break
                pending, i = [], j; start = i; continue
        i += 1
    out.append(command[start:])
    return ''.join(out), tricky


def _unhidden(command, depth, found):
    """main's hits, and after them what the shell's own lines (shell_lines) hold that main's reading missed: each action not already on
    the card, and one 「無法判讀」 when main has none. Only when something left out could have hidden lines from main's reading."""
    if _OUTER_READ[0] or not isinstance(command, str) or not set(command) & set('#<$'): return found
    outer, tricky = shell_lines(command)
    if not tricky or outer == command: return found
    _OUTER_READ[0] = True
    try: more = _command_boundaries(outer, depth)
    finally: _OUTER_READ[0] = False
    have, add = set(found), []
    for hit in more:
        if hit in have or hit in add or hit[0] == 'unclear' and any(k == 'unclear' for k, _ in found + add): continue
        add.append(hit)
    _HIDDEN[0] = _HIDDEN[0] or bool(add)
    return found + add
