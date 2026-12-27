# -*- coding: utf-8 -*-
"""Part of zook_gate.py, read into its namespace (_load): commands at a safety boundary that have no program of their own for it: what
is deleted in a cloud service or a database, sign-in tokens and settings shown, a CLI's own connectors and add-ons changed, system
settings written another way, packages installed another way; and the scripts read, looked at again once the user has allowed them.
Each only adds to what is asked."""
import functools, hashlib

# ---- what is deleted in a service or a database: the subcommands that do
SERVICE_LOSES = {name: re.compile(r'(?i)(?:%s)(?: |$)' % words) for name, words in {
    'aws': r's3 (?:rm|rb)|s3 sync .*--delete|\S+ (?:batch-)?(?:delete|terminate|purge|remove)-\S+', 'gcloud': r'(?:\S+ ){1,5}delete|storage rm', 'gsutil': 'rm|rb', 'az': r'(?:\S+ ){1,5}(?:delete|delete-batch|purge)',
    'kubectl': 'delete', 'helm': 'uninstall|delete', 'terraform': 'destroy|apply .*-destroy', 'tofu': 'destroy|apply .*-destroy', 'pulumi': 'destroy',
    'supabase': r'db reset|(?:projects|functions|branches) delete|storage rm', 'docker': r'(?:system|volume|container|image|builder|buildx|network) prune|volume (?:rm|remove)|compose .*down .*(?:-v|--volumes)', 'docker-compose': r'down .*(?:-v|--volumes)',
    'redis-cli': r'(?:\S+ )*?(?:flushall|flushdb)', 'vercel': r'remove|rm|(?:env|project|domains) (?:rm|remove)|blob del', 'heroku': r'\S+:destroy|pg:reset', 'fly': r'(?:apps |volumes )?destroy', 'flyctl': r'(?:apps |volumes )?destroy',
    'firebase': r'(?:firestore:|database:)(?:delete|remove)', 'wrangler': r'(?:\S+ ){0,3}delete', 'rclone': r'delete|deletefile|purge|rmdirs?', 'mc': 'rm|rb', 's3cmd': 'del|rm|rb', 'netlify': r'sites:delete'}.items()}
SERVICE_LOSES['podman'] = SERVICE_LOSES['docker']
SQL_PROGRAMS = {'psql', 'mysql', 'mariadb'}
SQL_WORD = r'(?:"(?:[^"\n]|"")+"|`(?:[^`\n]|``)+`|\w+)'  # a quoted name may hold spaces and commas
SQL_NAME = r'%s(?:\s*\.\s*%s)*' % (SQL_WORD, SQL_WORD)
SQL_LOSES = re.compile(r'(?i)\b(?:drop\s+(?:materialized\s+)?(table|database|schema|view|index)|(truncate)(?:\s+table)?|(delete)\s+from)\s+(?:concurrently\s+)?(?:if\s+exists\s+)?(?:only\s+)?((?:%s(?:\s*,\s*%s)*(?!\s*,)(?=[\s;)\'"]|$))?)' % (SQL_NAME, SQL_NAME))
SQL_SAID = {'table': '刪除資料表%s', 'database': '刪除資料庫%s', 'schema': '刪除整組資料表%s', 'view': '刪除檢視表%s', 'index': '刪除索引%s', 'truncate': '清空資料表%s', 'delete': '刪除資料表%s 裡的資料'}
ONLY_SHOWS = ('--help', '--dry-run', '--dryrun')


PLAIN_FLAGS = {'-r', '-R', '-y', '-q', '-v', '--recursive', '--force', '--yes', '--all', '--quiet', '--verbose', '--debug', '--purge'}  # take no value


def _shown(args, pattern, match):
    """The words of a service's command fit for a card. The word after an option not known here may be its value, a password too: left
    out, but for the subcommand's own words."""
    own = {w for w in match.group().split() if w.lower() in re.findall(r'[\w:-]+', pattern.pattern.lower())}
    out, i, unsure = [], 0, False
    while i < len(args):
        a, valued = args[i], _takes_next(args[i], UPLOAD_VALUED | {'-n', '--namespace'})
        if a.startswith('-') and a != '-': unsure = not valued and '=' not in a and a not in PLAIN_FLAGS; i += 2 if valued else 1; continue
        if not unsure or a in own: out.append(a)
        unsure = False; i += 1
    return out


def _service_words(args):
    """The subcommand and its words, then the options: so an option before the subcommand changes nothing."""
    plain = _positional(args, UPLOAD_VALUED | {'-n', '--namespace'})
    return ' '.join(plain + [a for a in args if a.startswith('-')])


def _service_loses(name, args, text=''):
    """What the command deletes in a service or a database, in words; '' when nothing. text: what it is given on its input."""
    if name not in SERVICE_LOSES and name not in SQL_PROGRAMS and name not in ('dropdb', 'mysqladmin') or any(a.split('=', 1)[0] in ONLY_SHOWS for a in args): return ''
    if name == 'dropdb': return '刪除資料庫 %s' % ('、'.join(filter(None, map(_word, _positional(args, {'-h', '-p', '-U'})))))
    if name == 'mysqladmin': return '刪除資料庫 %s（mysqladmin）' % (_word(''.join(args[args.index('drop') + 1:][:1])) or '（看不出名稱）') if 'drop' in args else ''
    if name in SQL_PROGRAMS:
        named = lambda m: '、'.join(mid(' '.join(re.sub(r'["`]', '', w).split()), 60) for w in re.findall(SQL_NAME, m.group(4)))
        said = lambda t: [SQL_SAID[(m.group(1) or m.group(2) or m.group(3)).lower()] % (' ' + named(m) if named(m) else '（看不出名稱）') for m in SQL_LOSES.finditer(t)]
        text, _, files = text.partition(SQL_IN_FILES); found = said(' '.join(args) + ' ' + text)
        inside = mid(_few(files.split('\n'), 2), 130)
        if found or inside: return '%s（%s）' % ('；'.join(filter(None, [mid(_few(found, 2), 130), inside])), name)
        if SQL_TOO_LONG in text: return '（%s 要執行的檔案太大，讀不完，可能會刪除資料）' % name
        return '（%s 要執行的檔案讀不到，可能會刪除資料）' % name if SQL_UNREAD in text else ''
    found = SERVICE_LOSES[name].match(_service_words(args))
    if not found: return ''
    shown = found.group().split()[-1:] if name == 'redis-cli' else _shown(args, SERVICE_LOSES[name], found)  # redis-cli: any word before it may be the password
    named = [_word(w) or ('://' in w and _host(w) or '') for w in shown[:5]]
    return '刪除服務上的資料（%s）' % mid(' '.join([name] + [w for w in named if w]), 90)


def _sql_given(whole):
    """The text of the line's here-documents, or what echo or printf hands on through the pipe."""
    f, n = _at()
    if f is None: return ''
    if any(w.startswith('<<') for w in f['parts'][n]): return whole
    before = _start(_redirects(f['parts'][n - 1])[0]) if n and _piped_on(f, n - 1) else []
    return ' '.join(before[1:]) if before[:1] in (['echo'], ['printf']) else ''


def _sql_runs(name, text, depth=0):
    """The text of a file of SQL without its comments; all of it when its quotes cannot be told apart for sure (a backslash, one left open)."""
    out, at = [], 0
    if depth > 2 or re.search(r"""\\['"]""", text): return text
    for m in SQL_PIECES[name != 'psql'].finditer(text):
        piece = m.group()
        if piece in ("'", '"', '`', '/*') or piece[0] == '$' and not m.group(1) or piece[:2] == '/*' and '/*' in piece[2:]: return text
        if piece[0] == '$': tag = m.group(1); out += [text[at:m.start()], tag, _sql_runs(name, piece[len(tag):-len(tag)], depth + 1), tag]; at = m.end()  # a DO block, a function
        elif piece[0] not in '\'"`': out += [text[at:m.start()], ' ']; at = m.end()
    return ''.join(out) + text[at:]


def _sql_places(word):
    """Where the file may be: in the folder the command runs in when the line's cds tell it, in each it may run in when not."""
    here, p = _here(), _expand(word)
    if os.path.isabs(p) or set(p) & set('$`{') or GLUED in p or here is None: return _resolved(word) or [word]
    p = os.path.join(here, p); return list(dict.fromkeys([p, os.path.normpath(p)])) + (list(map(_found, glob.glob(p))) if set(p) & set('*?[') else [])  # a folder the line makes first is not there yet


def _sql_files(name, args, whole):
    """The files the program runs (psql -f FILE, or any of them given FILE on its input) that hold what deletes, by name after SQL_IN_FILES:
    never what is in them, which may be written again first, or not run at all. A file this line writes: the line is read too."""
    f, n = _at()
    files = list(_redirects(f['parts'][n])[1]) if f is not None else []
    before = _start(_redirects(f['parts'][n - 1])[0]) if f is not None and n and _piped_on(f, n - 1) else []
    if before[:1] == ['cat']: files += [w for w in before[1:] if not w.startswith('-')]
    said = _letter_values(args, 'c', 'fdhpULvPRTFo') if name == 'psql' else _letter_values(args, 'e', 'hPuDSp'); ran = []
    if name == 'psql': ran = _letter_values(args, 'f', 'cdhpULvPRTFo') + [a.split('=', 1)[1] if '=' in a else ''.join(args[i + 1:i + 2]) for i, a in enumerate(args) if a.split('=', 1)[0] == '--file']
    if (said or ran or any(a.split('=', 1)[0] in ('--command', '--execute') for a in args)) and '-' not in ran and not re.search(r'/dev/(?:stdin|fd/0)\b', ' '.join(args)): files = []  # then its input is not read
    files += ran
    text, named = '', []
    for one in _filled(files):
        inside, written = '', _writes(one)
        for place in _sql_places(one):
            try: data = _script_bytes(_abs(place))
            except (FileNotFoundError, NotADirectoryError): continue  # no such file: nothing runs
            except OSError:
                if not str(place).startswith('/dev/'): text += '\n' + SQL_UNREAD  # there, but what it deletes is not known
                continue
            if data is None: text += '\n' + SQL_TOO_LONG; continue
            _script_read(_abs(place), data); inside += '\n;' + _sql_runs(name, data.decode('utf-8', 'replace'))
        loses = lambda t: SQL_LOSES.search(SQL_RIGHTS.sub(' ', t))
        if loses(inside) or written and loses(functools.reduce(lambda t, a: t.replace(a, ' '), filter(loses, args), whole)):  # the line without what this program is given itself
            named.append('執行檔案 %s，可能會刪除資料' % (_word(one) or '（看不出檔名）'))  # only may: what is in it now may be written again first
    return text + (SQL_IN_FILES + '\n'.join(named) if named else '')


SQL_TOO_LONG = '\ue3fe'  # a file too big to read: what it deletes is not known
SQL_UNREAD = '\ue3fd'  # one Zook may not read, or that is no plain file
SQL_IN_FILES = '\ue3fc'  # after it: the files that hold what deletes
SQL_RIGHTS = re.compile(r'(?im)(?:^|;)[^\S\n]*(?:grant|revoke)\b(?:[\w,()]|[^\S\n]|\n(?![^\S\n]*(?:grant|revoke)\b)){0,200}?\bon\b')  # GRANT TRUNCATE ON …: only who may
# A comment, a text or a quoted name of a file of SQL; the opening mark alone when it is never closed. /*! … */: MySQL runs what is in it.
SQL_PIECES = [re.compile(r"""%s(?:(?:(?!\*/)[\s\S])*\*/)?|'(?:(?:[^']|'')*')?|"(?:(?:[^"]|"")*")?|`(?:[^`]*`)?""" % own) for own in (r'--[^\n\r]*|(\$\w*\$)[\s\S]*?\1|\$\w*\$|/\*', r'--(?=\s|$)[^\n]*|#[^\n]*|/\*(?!M?!)')]  # psql, then MySQL: # is a comment, and -- only before a space; psql alone ends one at \r


# ---- sign-in tokens and passwords shown
SHOWS_KEYS = {name: re.compile(r'(?:%s)(?: |$)' % words) for name, words in {
    'gh': r'auth status .*(?:--show-token|-\w*t)', 'gcloud': r'auth (?:application-default )?print-\S*token', 'az': r'account get-access-token|keyvault secret show|acr credential show|storage account keys list',
    'aws': r'configure export-credentials|configure get \S*(?:key|secret|token)\S*|sts (?:get-session-token|assume-role\S*)|ecr get-login-password|secretsmanager get-secret-value|ssm get-parameters?\S* .*--with-decryption',
    'kubectl': r'config view .*--raw|get secrets?(?:/\S+)? .*(?:-o\S*|--output\S*)', 'op': r'read|item get|document get', 'heroku': r'auth:token|config(?::get)?', 'vercel': 'env pull', 'fly': 'auth token', 'flyctl': 'auth token',
    'doppler': 'secrets', 'vault': r'read|kv get|token\S*', 'pass': r'show|\S+/\S+', 'bw': r'get|list|export', 'npm': r'config get \S*_auth\S*', 'glab': r'auth status .*(?:--show-token|-t)', 'supabase': 'projects api-keys'}.items()}
KEY_NAME = re.compile(r'(?i)(?:^|_)(?:\w*KEY|\w*TOKEN|\w*SECRET|\w*PASSWORD|\w*PASSWD|PASS|PASSPHRASE|CREDENTIALS?|PAT|AUTH)(?:_(?!PATH|FILE|DIR|NAME|COUNT|LEN|URL)\w+)?$')
KEYS_ASKED = re.compile(r'(?i)key|token|secret|pass|cred|auth|anthropic|openai|gemini|google|aws|github|gh_|zook|azure|stripe|supabase|slack|notion|^[\W\w]?$|\.[*+]')


def _printed_env(words):
    """The command prints every environment variable: env, printenv, export -p, declare -x, on its own."""
    name = os.path.basename(words[0]) if words else ''
    if name not in ('env', 'genv', 'printenv', 'export', 'declare', 'typeset'): return False
    if name in ('export', 'declare', 'typeset'): return words[1:] in ([], ['-p']) if name == 'export' else words[1:] in (['-x'], ['-p'], ['-px'], ['-xp'])
    return all(w in ('-0', '--null') for w in words[1:])


def _narrowed():
    """What prints the variables goes on to a command that keeps only names, a count, or lines about something else (env | grep PATH)."""
    f, n = _at()
    while f is not None and _piped_on(f, n):
        n += 1; words = _start(_redirects(f['parts'][n])[0]); name, args = os.path.basename(words[0]) if words else '', words[1:]
        if name == 'wc' or name == 'cut' and '-d=' in args and '-f1' in args or name in ('awk', 'sed') and any(re.search(r'\{\s*print \$1\s*\}|s/=\.\*//', a) for a in args) and (name == 'sed' or '-F=' in args): return True
        if name in GREPS:
            if any(re.fullmatch(r'-\w*[cq]\w*', a) for a in args): return True
            if any(re.fullmatch(r'-\w*v\w*', a) for a in args): continue
            asked = _positional(args, GREP_ONLY_VALUED)[:1] + [args[i + 1] for i, a in enumerate(args[:-1]) if a == '-e']
            return bool(asked) and not any(_varied(x) or KEYS_ASKED.search(x) for x in asked)
        if name not in ('sort', 'uniq'): return False
    return False


def _key_variables(name, args):
    """The variables with a key's name that echo, printf or printenv prints, set outside this line."""
    if name == 'printenv': return [a for a in args if KEY_NAME.search(a)]
    if not any(KEY_NAME.search(v) for x in [' '.join(args)] + _LINES for v in set(re.findall(r'\$\{?(\w+)', x))): return []  # no such variable on the line (quick)
    f, n = _at()
    after = _start(_redirects(f['parts'][n + 1])[0]) if f is not None and _piped_on(f, n) and n + 1 < len(f['parts']) else []
    if after and (os.path.basename(after[0]) == 'wc' or '--password-stdin' in after): return []  # its length; a sign-in that reads it
    out = []
    for a in _filled(args):
        if isinstance(a, _Literal): continue
        for one in re.findall(r'\$(\w+)|\$\{(\w+)(?::?[-=?]|:(?!\+)|[#%/^,}])', a):
            one = one[0] or one[1]
            if KEY_NAME.search(one) and not any(re.search(r'(?<![\w$])%s\+?=|\b(?:for|read|local|declare)\b[^;|&\n]*\s%s\b' % (one, one), x) for x in _LINES): out.append(one)
    return out


def _shows_keys(name, args):
    if name in ('echo', 'printf', 'printenv', 'print'):
        shown = _key_variables(name, args)
        return [_hit('secret', '顯示環境變數 %s' % _few(shown))] if shown else []
    if name.startswith('docker-credential-') and args[:1] in (['get'], ['list']): return [_hit('secret', '顯示登入憑證（%s）' % _word(name))]
    if name not in SHOWS_KEYS or '--help' in args: return []
    found = SHOWS_KEYS[name].match(_service_words(args))
    return [_hit('secret', '顯示登入憑證或密碼（%s）' % ' '.join([name] + [w for w in map(_word, _shown(args, SHOWS_KEYS[name], found)[:2]) if w]))] if found else []


# ---- a CLI's own connectors, add-ons and hooks
CLI_PROGRAMS = {'claude', 'codex', 'gemini', 'grok', 'agy', 'antigravity', 'cursor-agent'}
CLI_PARTS = {'mcp', 'plugin', 'plugins', 'extension', 'extensions', 'skill', 'skills', 'hook', 'hooks', 'feature', 'features', 'config', 'marketplace'}
CLI_CHANGES = {'add', 'add-json', 'add-from-claude-desktop', 'remove', 'rm', 'delete', 'uninstall', 'install', 'i', 'enable', 'disable', 'update', 'upgrade', 'link', 'set', 'unset', 'reset', 'reset-project-choices', 'import', 'migrate', 'edit'}


def _cli_settings(name, args):
    if name not in CLI_PROGRAMS: return []
    words = _positional(args, {'-c', '--config', '--profile', '--scope', '-s', '--transport', '-t', '-e', '--env', '-H', '--header', '--marketplace', '--ref'})
    at = next((i for i in range(min(3, len(words) - 1)) if words[i] in CLI_PARTS and words[i + 1] in CLI_CHANGES), None)
    return [_hit('guard', '%s 的工具與設定（%s）' % (name, ' '.join(w for w in map(_word, words[at:at + 3]) if w)))] if at is not None else []


# ---- installing and system settings, written another way
UV_VALUED = {'--directory', '--project', '--python', '-p', '--cache-dir', '--config-file', '--color', '--index-url', '-i', '--index', '--default-index', '--group', '--extra'}
PIP_VALUED = {'--proxy', '--python', '--log', '--retries', '--timeout', '--exists-action', '--trusted-host', '--cert', '--client-cert', '--cache-dir', '--use-feature', '--use-deprecated', '--keyring-provider', '-i', '--index-url', '--resume-retries'}


def _installs(name, args, plain):
    """uv, and pip with options before its own command (python3 -I -m pip -q install x): main reads the plainest form only."""
    if name == 'uv':
        words = _positional(args, UV_VALUED)
        if words[:1] == ['add'] or words[:2] in (['pip', 'install'], ['pip', 'uninstall'], ['tool', 'install'], ['tool', 'uninstall'], ['tool', 'upgrade'], ['python', 'install'], ['python', 'uninstall']): return [_hit('install', 'uv ' + ' '.join(w for w in map(_word, words[:6]) if w)[:80])]
        return []
    if name.startswith('python'):
        own = _own_words(name, args)
        if _letter_values(own, 'm', 'WXcQ') != ['pip'] or args[:2] == ['-m', 'pip'] and args[2:3] and args[2] in INSTALLERS['pip']: return []
        rest = args[len(own):] if own[-1] in ('pip', '-mpip') or own[-1].endswith('mpip') else args[len(own) + 1:]
    elif re.fullmatch(r'pip[\d.]*', name) and not (name in INSTALLERS and plain[:1] and plain[0] in INSTALLERS[name]): rest = args
    else: return []
    words = _positional(rest, PIP_VALUED)
    return [_hit('install', 'pip ' + ' '.join(w for w in map(_word, words[:6]) if w)[:80])] if words[:1] and words[0] in INSTALLERS['pip'] else []


# ---- permissions changed all the way down a wide folder
PERMS = {'chmod': '權限', 'chown': '擁有者', 'chgrp': '群組', 'chflags': '檔案旗標'}
WIDE_IN_HOME = ('Library', 'Desktop', 'Documents', 'Downloads', 'Pictures', 'Movies', 'Music', 'Public')


def _wide_places():
    """Each home folder, every folder above it, and its everyday folders: as named and as they really are, in small letters."""
    found = set()
    for home in {x for h in HOMES for x in (h, os.path.realpath(h))}:
        found |= {home} | {x for n in WIDE_IN_HOME for x in (os.path.join(home, n), os.path.realpath(os.path.join(home, n)))}
        while home != os.path.dirname(home): home = os.path.dirname(home); found.add(home)
    return {f.lower() for f in found}


def _wide(path, places):
    """The path is one of these places, a wildcard that may name one, or everything in one (~/Documents/*, ~/.*)."""
    for full in {os.path.normpath(_abs(path)), _real(_abs(path))}:
        full = _one_character(full.lower()); parts = full.split('/')
        if full in places or set(parts[-1]) <= set('.*?') and set(parts[-1]) & set('*?') and os.path.dirname(full) in places: return True
        if set(full) & set('*?[') and any(len(need) == len(parts) and all(map(lambda n, w: _component_match(n, w, True), need, parts)) for need in (p.split('/') for p in places)): return True
    return False


def _wide_hits(path, places):
    """Where the path may lead that is such a place: from the folder the line starts in and from each one its cds may lead to. A wildcard
    counts as it is written, not only by what it matches now (~/Documents/* is all of Documents)."""
    hits = [x for x in _resolved(path) if _wide(x, places) and not _system_path(x)]
    matched = {m for x in hits if set(x) & set('*?[') for m in glob.glob(_expand(x))}  # ~/* is named, not also each folder it matches
    return _once([x if set(x) & set('*?[') or os.path.normpath(_abs(x)).lower() in places else _found(_real(_abs(x))) for x in hits if x not in matched])  # a link: where it leads


def _handed_on(raw, args):
    """xargs or parallel starts the command these args are given to. Only the words before the command are looked at (a folder may be named
    parallel), and there one that _start reads as an option's value is not it; when that cannot be told, it is."""
    at = next((j for j in range(len(raw)) if list(raw[j + 1:j + 1 + len(args)]) == list(args)), len(raw))
    lead = list(raw[:at])
    if os.path.basename((_start(lead) or [''])[0]) in ('find', 'gfind'): lead = lead[max([i + 1 for i, w in enumerate(lead) if w in ('-exec', '-execdir', '-ok', '-okdir')] or [0]):]
    return any(os.path.basename(_program(w)) in ('xargs', 'parallel') and _start(lead[:k] + [':']) != [] for k, w in enumerate(lead))


OWNER_NAMES = {'USER', 'LOGNAME', 'UID', 'EUID', 'GID'}
OWNER_PRINTED = re.compile(r'\s*(?:/usr/bin/)?(?:id(?:\s+-[A-Za-z]+)*(?:\s+[\w.-]+)?|whoami|logname)\s*')
PERMS_VALUED = {w[:k] for w in ('--reference', '--from') for k in range(5, len(w) + 1)}  # GNU's, shortened too: --ref FILE is only looked at


def _one_owner(word):
    """The mode or owner is one word for sure: plain text, "$NAME", or the user's own name or number ($USER, $(id -u):$(id -g)). Any other
    may be several words once the line runs, a folder among them."""
    if set(word) & set('*?[]{}`') - set('{}' * ('${' in word)) or '{' in word and (',' in word or '..' in word): return False
    names = set(re.findall(r'\$\{?(\w+)', word)) - OWNER_NAMES
    if 'ZOOKSUB' in names or GLUED in word:
        inner = _all_inner(_LINES[-1]) if _LINES else []
        if not inner or not all(map(OWNER_PRINTED.fullmatch, inner)): return ' ' in word and not isinstance(word, _Glued)  # in quotes: one word, whatever is printed
    return not names - {'ZOOKSUB'} and not re.search(r'\$(?!\{?\w)', word) or isinstance(word, _Quoted)


class _Glued(str):
    """A word that what $( … ) prints is part of, not in quotes: it may be several words once the line runs."""


def _joined(args):
    """The words with the mark for what $( … ) prints put back in the word it is part of (~/a/$(cat x)/b is one place), told by what is
    right after that very mark on the line. Where a file is really named like the mark this cannot be told: every word is kept, and that is said."""
    frame, n = _at()
    if GLUED not in args or frame is None: return list(args)
    if GLUED in _LINES[-1] or GLUED in _LINES[0]: return list(args) + ['%s$ZOOKSUB' % GLUED] * bool(re.search(r'\$\(|`', _LINES[-1]))
    key = ('glued', _LINES[-1])
    if key not in _FOLDERS[0]: _FOLDERS[0][key] = _without_inner(_LINES[-1]).split(' %s ' % GLUED)[1:]
    rests, part = _FOLDERS[0][key], frame['parts'][n]
    k = sum(w.count(GLUED) for p in frame['parts'][:n] for w in p)  # how many marks of the line are before this word
    out, at, last = [], 0, None
    for w in args:
        while at < len(part) and part[at] != w: k += part[at].count(GLUED); at += 1
        at += 1
        rest = rests[last] if last is not None and last < len(rests) else ''
        if w == GLUED and out and out[-1][:1] != '-': out[-1] = _Glued('%s %s ' % (out[-1], w))
        elif rest.startswith(w) and rest[len(w):][:1] in ('', ' ', '\t', '\n', ';', '&', '|', ')', '<', '>') and isinstance(out[-1], _Glued): out[-1] = _Glued(out[-1] + w)
        else: out.append(w)
        last = k if w == GLUED else None
        k += w.count(GLUED)
    return out


def _said_wide(word, hits):
    """The places for the card. After a plain `cd X && …`, where the word leads from X comes first, then the one from where the line starts."""
    place = _placed([word])[0]
    if os.path.isabs(_expand(word)) or not _one_cd() or isinstance(place, _Unplaced) or '$' in word: return _names(hits)
    others = [x for x in hits if _same(x) != _same(place)]
    first = _names([x for x in hits if x not in others] or [place])
    return first + ('（起始位置的 %s 也可能受影響）' % _names(others) if others else '')


def _wide_perms(name, args):
    """chmod, chown, chgrp or chflags with -R on the home folder, one above it, or one of its everyday folders, wherever the line's cds
    lead. A place not known here is asked too: a word is passed over only when it is an option's value or the owner for sure. What is in
    a system folder is said by zook_gate.py's own line, so not again here."""
    name = name[1:] if name[:1] == 'g' else name  # gchmod: GNU's
    letters = lambda a, any_of: a[:1] == '-' and a[1:].isalpha() and bool(set(a) & set(any_of))
    if name not in PERMS or not any(letters(a, 'R') or len(a) > 4 and '--recursive'.startswith(a) for a in args): return []  # after -- too: it may be an option's value
    words, opts, i, ended, given = [], [], 0, False, args
    args = _joined(args)
    while i < len(args):
        a, value, after = (list(args[i:i + 3]) + ['', ''])[:3]; i += 1
        if ended or a[:1] != '-' or a == '-': words.append(a)
        elif a == '--': ended = True
        else:
            opts.append(a)
            if a in PERMS_VALUED and value[:1] != '-' and not set(value) & set('$`*?[]{}') and GLUED not in value and after != GLUED: i += 1  # plain text: one word
    # No word for the mode or owner: --reference FILE, chmod -N and the like, and a mode that looks like an option (chmod -R -w x, -0444)
    if words and not any(a.startswith('--ref') or name == 'chmod' and a[:2] != '--' and not set(a[1:]) <= set('RfvchHLP') for a in opts):
        if _one_owner(words[0]): words = words[1:]
    said, places, (frame, n) = [], _wide_places(), _at()
    if frame is not None and _handed_on(_redirects(frame['parts'][n])[0], given): said.append('另一個指令列出的檔案')
    for t in words:
        if _resolved(t) is None or re.search(r'\$\{?[@*#?!-]', t):  # "$@": not known here either
            if not _system_path(t) and not _guard_path(t): said.append(_names(_placed([t])))
        elif hits := _wide_hits(t, places): said.append(_said_wide(t, hits))
    return [_hit('system', '更改 %s 和裡面所有檔案的%s' % ('、'.join(dict.fromkeys(said)), PERMS[name]))] if said else []


def _system_acts(name, args, plain, whole):
    if wide := _wide_perms(name, args): return wide
    if name in ('at', 'batch') and not any(re.fullmatch(r'-[lcdr]\w*', a) for a in args): return [_hit('system', '%s（排定稍後自動執行的指令）' % name)]
    prefs = [a for a in args if '/Library/Preferences/' in _expand(a) and not a.startswith('-')]
    if name == 'PlistBuddy' and prefs and re.search(r'(?i)(?:^|\s)(?:set|add|delete|merge|import|copy|clear)\b', ' '.join(a for i, a in enumerate(args) if i and args[i - 1] == '-c')): return [_hit('system', '修改設定檔 ' + _names(_placed(prefs)))]
    if name == 'plutil' and prefs and any(a in ('-replace', '-insert', '-remove') for a in args) and '-o' not in args: return [_hit('system', '修改設定檔 ' + _names(_placed(prefs)))]
    if name == 'osascript':
        said = ' '.join(args) + (whole if '<<' in whole else '')
        if re.search(r'(?i)system events', said) and re.search(r'(?i)\bset\b[^\n]*\b(?:dark mode|preferences|autohide)\b|preferences\b[^\n]*\bset\b|(?:make|delete)\b[^\n]*\blogin items?\b', said): return [_hit('system', '（用 AppleScript 改系統偏好設定）')]
    return []


def _service_acts(name, args, plain, whole):
    """All of the above for one simple command (never for a here-document's text no shell runs)."""
    out = _installs(name, args, plain) + _system_acts(name, args, plain, whole) + _cli_settings(name, args) + _shows_keys(name, args)
    lost = _service_loses(name, args, _sql_given(whole).replace(SQL_IN_FILES, ' ') + _sql_files(name, args, whole) if name in SQL_PROGRAMS else '')
    return out + ([('delete', lost)] if lost else [])


def _env_listed(words, stripped):
    """env alone, printenv, export -p …: every variable, the keys too."""
    if not stripped: words = words[next((i for i, w in enumerate(words) if os.path.basename(w) in ('env', 'genv')), len(words)):]
    elif stripped[0] not in ('printenv', 'export', 'declare', 'typeset') and os.path.basename(stripped[0]) != 'printenv': return []
    else: words = stripped
    return [_hit('secret', '（列出所有環境變數，可能包含金鑰）')] if _printed_env([w for w in words if stripped or not ASSIGN.fullmatch(w)]) and not _narrowed() else []


# ---- keys kept by a browser
BROWSERS = ('Google/Chrome', 'Google/Chrome Beta', 'Google/Chrome Canary', 'Chromium', 'BraveSoftware/Brave-Browser', 'Microsoft Edge', 'Arc/User Data', 'Vivaldi', 'com.operasoftware.Opera', 'Firefox/Profiles', 'zen/Profiles')
BROWSER_DIRS = [os.path.join(h, 'Library/Application Support', b) for h in HOMES for b in BROWSERS]
BROWSER_KEYS = re.compile(r'(?i)/(?:Cookies|Login Data(?: For Account)?|Web Data|Local State|cookies\.sqlite|logins\.json|key[34]\.db)(?:-journal|-wal)?$')


def _browser_key(path):
    """A browser's own store of sign-ins (cookies, saved passwords), in any of its profiles."""
    full = os.path.normpath(_abs(path))
    return bool(BROWSER_KEYS.search(full)) and any(_under(p, BROWSER_DIRS) for p in _firm(full))


def _kept_in(paths):
    """What is kept in the folders searched, for the card."""
    return ' ~/.ssh 等金鑰資料夾' if any(_holds_secrets(p) or any(map(_holds_secrets, _firm_forms(p))) for p in paths) else '瀏覽器存的登入資料'


def _holds_browser(path):
    """The folder is a browser's data or one of its profiles, or holds one."""
    real = _real(_abs(path)).rstrip('/').lower() or '/'
    return any(d.startswith(real.rstrip('/') + '/') or d == real or os.path.dirname(real) == d for d in (b.lower() for b in BROWSER_DIRS))


# ---- the scripts read, once the user has allowed them
_SCRIPTS = [None]  # within one decide(): each script file read, and what was in it


def _script_read(place, data):
    if _SCRIPTS[0] is not None: _SCRIPTS[0].setdefault(place, hashlib.sha256(data).digest())


def _scripts_changed(read, tool, data, home, asked):
    """A script the card was about is no longer what was read (it was written again while the card waited): then what was allowed is
    not what would run."""
    for place, was in (read or {}).items():
        try: now = _script_bytes(place)
        except OSError: return True
        if now is None or hashlib.sha256(now).digest() != was: return True
    if not read: return False
    again = _verdict(tool, data, home)
    return not {t for _, t in again[1]} <= {t for _, t in asked[1]} if again[0] == 'ask' else again[1][0] is False and not asked[2]
