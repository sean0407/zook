# The 「先問」 gate for a CLI's own tools, as Zook sets it up for each reply. Loaded by backend/server.py into one shared namespace.
# The checking itself is backend/zook_gate.py (run by Claude as a PreToolUse hook, and by cursor_guard.py for Cursor); what it asks
# arrives at the reply's worker as method 'gate' (handler.py) and becomes an approval card (RuntimeSession.gate in runtime.py).
# Every built-in tool that touches files or runs commands; reads too, because keys and passwords are a boundary.
CLAUDE_GATED_TOOLS = 'Bash|Read|Write|Edit|MultiEdit|NotebookEdit|Glob|Grep|Task|Agent'
GATE_NOTE = ('\n安全邊界：刪除檔案、對外送出（寄信、發文、付款、上傳、git push）、動到金鑰密碼帳號、安裝軟體或改系統設定、改動 Zook 或 CLI 的設定與掛鉤時，'
             'Zook 會先問使用者，其他動作直接做，不必先問。看不懂的指令（例如用變數當指令、內嵌程式碼刪檔或連網）也會先問。'
             '被拒絕就停下來告訴使用者，不要改用別的方法做同一件事，也不要把這類動作寫進腳本檔再執行來避開詢問。')
# Where an administrator's policy for Claude Code lives on a Mac. A policy that keeps only its own hooks, or turns hooks off, would
# silently drop Zook's gate, so Zook then gives Claude no built-in tool (checked at each reply; Zook's own tools still work).
CLAUDE_MANAGED = pathlib.Path('/Library/Application Support/ClaudeCode')


def gate_module():
    """backend/zook_gate.py, for the summaries the activity record keeps of a CLI's commands."""
    if 'module' not in _GATE_MODULE:
        spec = importlib.util.spec_from_file_location('zook_gate_for_records', str(pathlib.Path(__file__).with_name('zook_gate.py')))
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); _GATE_MODULE['module'] = module
    return _GATE_MODULE['module']


_GATE_MODULE = {}


def gate_python():
    return GROK_PYTHON if os.path.exists(GROK_PYTHON) else sys.executable


CLAUDE_MDM = ('/Library/Managed Preferences/%s/com.anthropic.claudecode.plist', '/Library/Managed Preferences/com.anthropic.claudecode.plist')


def _policy_blocks_hooks(policy):
    """A policy that keeps only its own hooks, or turns hooks off. A configuration profile may hold the settings as JSON text."""
    if isinstance(policy, dict) and isinstance(policy.get('Settings'), str):
        try: policy = dict(policy, **json.loads(policy['Settings']))
        except ValueError: return True
    elif isinstance(policy, dict) and isinstance(policy.get('Settings'), dict): policy = dict(policy, **policy['Settings'])
    return not isinstance(policy, dict) or policy.get('disableAllHooks') is True or policy.get('allowManagedHooksOnly') is True


def claude_hooks_allowed(folder=None, env=None):
    """Whether Claude will run the hook Zook passes with --settings, as far as this Mac can tell. Checked: the policy files in
    /Library/Application Support/ClaudeCode, a configuration profile (device or user) for com.anthropic.claudecode, and the copy of
    the organization's server policy Claude keeps in its settings folder. A policy that cannot be read counts as one that blocks.
    A server policy Claude has not saved yet (its very first start) cannot be seen beforehand."""
    folder = pathlib.Path(os.environ.get('ZOOK_CLAUDE_MANAGED_DIR') or folder or CLAUDE_MANAGED)
    files = ([folder / 'managed-settings.json'] if (folder / 'managed-settings.json').exists() else []) + (sorted((folder / 'managed-settings.d').glob('*.json')) if (folder / 'managed-settings.d').is_dir() else [])
    config = pathlib.Path((env or {}).get('CLAUDE_CONFIG_DIR') or os.environ.get('ZOOK_CLAUDE_CONFIG_DIR') or pathlib.Path.home() / '.claude')
    files += [f for f in (config / 'remote-settings.json', config / 'policy-limits.json') if f.exists()]
    for f in files:
        try: policy = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError): return False
        if _policy_blocks_hooks(policy): return False
    mdm = os.environ.get('ZOOK_CLAUDE_MDM')
    plists = [pathlib.Path(p) for p in (json.loads(mdm) if mdm else [CLAUDE_MDM[0] % getpass.getuser(), CLAUDE_MDM[1]])]
    for plist in plists:
        if not plist.exists(): continue
        try: policy = json.loads(subprocess.run(['/usr/bin/plutil', '-convert', 'json', '-o', '-', '--', str(plist)], capture_output=True, timeout=5, check=True).stdout)
        except (OSError, ValueError, subprocess.SubprocessError): return False
        if _policy_blocks_hooks(policy): return False
    return True


def gate_command(name, *more):
    """How a check is started. -s: without the user's own Python folder, whose files would run before the check itself."""
    return ' '.join([shlex.quote(gate_python()), '-s', shlex.quote(str(pathlib.Path(__file__).with_name(name)))] + list(more))  # __file__ is backend/server.py in this namespace


def claude_gate_settings(wait, web=False):
    """Claude's --settings: a PreToolUse hook on its own tools. onFailure "block" (Claude Code 2.1.330 and later) makes a hook that
    crashes, times out or is cut off a refusal; a crash of the check also exits 2. The hook waits longer than the check itself
    (which gives up after `wait` seconds and refuses), and the check answers allow or deny for every call.
    web: WebFetch may be used, and an address that carries data is asked (cli_gate.py)."""
    command = gate_command('zook_gate.py') + ' || exit 2'
    hook = {'type': 'command', 'command': command, 'timeout': int(wait) + 60, 'onFailure': 'block'}
    start = {'type': 'command', 'command': command, 'timeout': 30}  # only leaves the sign that the hooks run (claude_gate_seen)
    pages = [{'matcher': 'WebFetch', 'hooks': [dict(hook, command=gate_command('cli_gate.py', 'claude') + ' || exit 2')]}] if web else []
    return json.dumps({'hooks': {'PreToolUse': [{'matcher': CLAUDE_GATED_TOOLS, 'hooks': [hook]}] + pages, 'SessionStart': [{'hooks': [start]}]}}, ensure_ascii=False)


# The whole Mac only after the hook was seen running in this Claude setup (its settings folder): the hook leaves a mark (ZOOK_GATE_MARK)
# with a random word only this CLI was given (word:start when Claude starts, word:tool before each tool; only the latter counts). Until then, and again whenever Claude used a tool without leaving it, a Claude Bot works in
# its workspace. A policy that turns hooks off for the first time in the very reply that starts cannot be seen in advance.
def claude_gate_key(env):
    return str((env or {}).get('CLAUDE_CONFIG_DIR') or pathlib.Path.home() / '.claude')


def claude_gate_seen(store, env):
    """Lock held. Whether Zook has seen its hook run in this Claude setup, and not seen a tool run without it since."""
    seen, key = store.data.get('claudeGate'), claude_gate_key(env)
    return isinstance(seen, dict) and seen.get(key) is True and key not in store.__dict__.get('claude_gate_shut', ())


def claude_gate_taken(store, env):
    """Lock held. How many times the whole Mac was taken back in this Claude setup since Zook started. A reply keeps the number it started
    with: one that started before the last time cannot give it back when it ends later."""
    return store.__dict__.setdefault('claude_gate_takes', {}).get(claude_gate_key(env), 0)


def claude_gate_moved(store, env, job):
    """Lock held, just before the reply is sent. The whole Mac was taken back since its access was decided: decided again (app.py)."""
    return job.get('gateTaken') != claude_gate_taken(store, env)


def claude_scope(store, provider, bot, scope, root, workspace, job=None):
    """(scope, folder) for a Claude reply: the whole Mac only once its hook was seen checking a tool in this Claude setup. Until then
    the reply keeps every built-in tool, Bash too (job['gateProbe']), held to its workspace by the gate: the first tool it uses
    leaves the mark, and the next reply has the whole Mac."""
    with store.lock:
        env = provider_env(provider, bot_account(bot, provider)); seen = claude_gate_seen(store, env)
        if job is not None: job['gateTaken'] = claude_gate_taken(store, env)  # what this was decided on; the reply keeps it to its end
    if scope != 'full' or seen: return scope, root
    if job is not None: job['gateProbe'] = True
    return 'workspace', workspace


def held_reason(job, scope, tools=True):
    """Why a reply does not have the whole Mac, for the words of a refusal (zook_gate.HELD). The same for a Bot as host or member."""
    if not tools: return 'plan' if job.get('plan') else 'careful'
    if job.get('gateProbe'): return 'probe'
    return 'folder' if scope == 'folder' else 'workspace'


def held_save_folder(store, job, bot_id, scope, root, workspace):
    """Where a held reply saves instead: the group's files, this conversation's folder (#241), or the Bot's chosen folder. Always
    inside what the reply may reach already."""
    if job.get('groupFiles'): return group_copy_folder(store, bot_id)
    if scope == 'folder': return pathlib.Path(root)
    if job.get('chatId'): return chat_folder(store, bot_id, job['chatId'], make=False)
    return pathlib.Path(workspace)


def scope_save_note(scope, root, save, job, kind):
    """For a reply without the whole Mac: where it can save, and what to say when the user asks for a place outside (#86 #88)."""
    if scope == 'full': return ''
    reason, then = gate_module().HELD.get(held_reason(job, scope), ('這一則只能動到 Zook 允許的資料夾', '使用者可以在「編輯 Bot」查看存取範圍'))
    temp = '暫存檔也放在可以存的資料夾裡（例如在裡面建 tmp 子資料夾），指令裡寫完整路徑，不要用 mktemp、/tmp 或 $變數，這些會被擋下。' if kind in GATED_KINDS else ''
    return ('\n存檔範圍：%s。使用者要你存到範圍以外（例如 /tmp、桌面、下載）時，不要只回做不到：先存到 %s 並寫出實際位置，'
            '再白話說明擋在哪裡、為什麼，以及：%s。%s' % (reason, save, then, temp))


def claude_gate_env(store, env, tools, scope, root, workspace, files=(), group_bot=None, job=None):
    """The hook's environment for this reply: a new random word and a new file for its mark (claude_gate_after), and, without the whole
    Mac, what it may reach (ZOOK_GATE_ROOTS). A reply that only reads what was attached gets this reply's own files, one by one (and
    its group's shared files), never the whole attachments folder, and never an allow (ZOOK_GATE_DEFER). Returns the mark to check.
    With the job, a refusal can also say why and where to save instead (ZOOK_GATE_WHY, ZOOK_GATE_SAVE); neither changes what is reached.
    The word is made from Zook's key and the file's name (bg_secret), so for a reply taken up after a restart (background.py) both are its
    CLI's own again. Without its record, its file or the key, nothing its hook left is found: its tools count as not checked."""
    folder = store.dir / 'tools' / 'claude-gate'; folder.mkdir(parents=True, exist_ok=True, mode=0o700); known = bg_gate_known(store, job, env)
    if known:
        try: os.utime(str(folder / known[0]))  # not cleared away just below
        except OSError: pass
    for old in folder.iterdir():  # marks of replies long done
        try:
            if time.time() - old.stat().st_mtime > 86400: old.unlink()
        except OSError: pass
    name, start, first = known[:3] if known else (secrets.token_hex(12), 0, False)
    word = bg_secret(store, 'gate', name, '')  # outside the lock: the first time, Zook's key is read from the Keychain
    with store.lock:
        taken = (job or {}).get('gateTaken', claude_gate_taken(store, env))
    if known: taken = None  # maybe taken back after this reply started: it never gives it
    gate = [str(folder / name), word, start, dict(taken=taken, first=first, again=bool(known))]
    env['ZOOK_GATE_MARK'], env['ZOOK_GATE_NONCE'] = gate[0], gate[1]
    if tools and scope != 'full': env['ZOOK_GATE_ROOTS'] = json.dumps([str(root), str(workspace)])
    if 'Bash' in tools and scope != 'full': env['ZOOK_GATE_SHELL'] = '1'  # commands too, with every path in them inside those folders
    if not tools:
        env['ZOOK_GATE_ROOTS'] = json.dumps([str(f) for f in files] + ([str(group_copy_folder(store, group_bot))] if group_bot else []))
        env['ZOOK_GATE_DEFER'] = '1'
    if job is not None and 'ZOOK_GATE_ROOTS' in env:
        env['ZOOK_GATE_WHY'] = held_reason(job, scope, bool(tools))
        if tools: env['ZOOK_GATE_SAVE'] = str(held_save_folder(store, job, job.get('botId') or group_bot or '', scope, root, workspace))
    return gate


def gate_lines(gate):
    """(the whole lines with this CLI's own word added since gate[2], without the word; how much was read)."""
    try:
        with open(gate[0], 'rb') as f: f.seek(gate[2] or 0); new = f.read(1 << 24)
    except OSError: new = b''
    word = (gate[1] + ':').encode()
    return [l[len(word):].decode('ascii', 'replace') for l in new.split(b'\n')[:-1] if l.startswith(word)], len(new)


def gate_ran(gate, stopped=False):
    """gate is [mark file, this CLI's word, how much of the file was read before]: only new lines with this CLI's own word prove its
    hook checked a tool since (the start of a CLI alone proves nothing). 'did' when Gemini's hook let more than reading through.
    A kept Claude's reply (live.py) also has [3]['calls']. Then every call that may have reached the hook has to have its own check: a line
    with its name, or, from a Claude whose hook is not told the name, as many lines as such calls (only while no earlier reply of that CLI
    used a tool). Whatever cannot be matched counts as not checked. None: the user stopped the reply, and only calls that had not come
    back are without a check while others have theirs; that neither takes the whole Mac back nor gives it."""
    if gate[2] is None: return False  # where this reply's lines start is not known
    lines, size = gate_lines(gate); gate[2] += size; info = gate[3] if len(gate) > 3 else {}
    if 'unread' in lines: info['unread'] = True; return False
    named = {l[5:] for l in lines if l.startswith('tool:')}; unnamed = lines.count('tool')
    if 'calls' not in info: return 'did' if 'did' in lines else bool(named or unnamed)
    calls = dict(info['calls']); left = [ran for c, ran in calls.items() if ran is not False and c not in named]; unnamed = unnamed if info['first'] else 0
    if '' in calls or not (unnamed or named & set(calls)): return False
    return True if len(left) == unnamed else None if stopped and left.count(True) <= unnamed else False


def claude_gate_after(store, env, gate, used_tools, stopped=False):
    """After a Claude reply: a built-in tool that ran without its hook leaving the mark means the hook did not run: the whole Mac is taken
    back, and only a reply that started after that gives it again (claude_gate_taken)."""
    info = gate[3] if len(gate) > 3 else {}
    ran = gate_ran(gate, stopped); used_tools = used_tools or info.get('unread') or any(ran is not False for ran in dict(info.get('calls') or {}).values())
    if ran is None: return False
    with store.lock:
        seen = store.data.setdefault('claudeGate', {}); key = claude_gate_key(env)
        taken = claude_gate_taken(store, env)
        if ran:
            if info.get('taken', taken) == taken: seen[key] = True; store.__dict__.get('claude_gate_shut', set()).discard(key)
        elif used_tools:
            was = seen.get(key) is True; seen[key] = False; store.claude_gate_takes[key] = info['taken'] = taken + 1  # looked at again, it counts from here, as gate_ran does
            log_activity(store, 'tool', 'Claude 用了內建工具，但這一次 Zook 的安全檢查沒有執行（可能被管理政策關掉）。之後 Claude 的 Bot 先只在工作資料夾裡做事，直到再看到安全檢查生效。', by='Zook')
            if was:  # only when it changes: the Bots that had the whole Mac in this Claude setup
                try: names = [b.get('name') for b in store.data['bots'] if gated_bot(b, None, store.data) and provider_kind(_bot_provider(b, store.data)) == 'claude'
                              and claude_gate_key(provider_env(_bot_provider(b, store.data), bot_account(b, _bot_provider(b, store.data)))) == key]
                except Exception: names = ['Claude 的 Bot']  # telling never stops the reply
                held_tell(store, names, 'Claude 這一次沒有執行 Zook 的安全檢查（可能被管理政策關掉）', '只限工作資料夾', '下次看到安全檢查生效時會自動恢復整台 Mac，不用另外設定。')
    return ran


def gate_end(store, job_id, due, pipes=None, output=None, parsed=None, code=None):
    """claude_gate_after or cli_gate_after, once for a CLI that was started (due: [(env, gate, kind)], emptied here), however its reply ends.
    output, parsed: its whole output, as it came and read. Without them (out of time, too long, an error) what was read so far is looked at; what cannot be read counts
    as used. code: what it ended with. Only a reply that ended well (a whole answer, no error said, code 0, not stopped by the user) can give the
    whole Mac; any other is only looked at for a tool without its check, and a failure alone takes nothing back. Never raises: when the look itself fails, it counts as not checked and the
    reply ends as it would have. Returns what the look saw."""
    if not due: return None
    env, gate, kind = due.pop()
    try:
        more, whole = False, parsed is not None; info = gate[3] if len(gate) > 3 else {}
        try:
            if not whole: output = b''; output = pipes.result()[0] if pipes else b''
            more = len(output) > MAX_CLI_OUTPUT and kind in PLAN_KINDS and 'calls' not in info  # a kept one's calls were noted as they came, past the limit too
            if not whole: parsed = parse_cli_output(kind if kind in PLAN_KINDS else 'plain', output.decode('utf-8', 'replace'))
        except Exception: more = True
        web = (parsed or {}).get('web') or []
        if kind != 'claude':
            text = output.decode('utf-8', 'replace')
            began = kind == 'codex' and re.search(r'"type":\s*"(?:command_execution|file_change)"', text)  # one that had not come back too, however it ended
            return cli_gate_after(store, kind, gate, bool(more or began or cli_used_tools(kind, text) or any(str(w.get('name') or '').startswith('native_') for w in web)))
        with store.lock: stopped = (store.find('jobs', job_id) or {}).get('status') == 'cancelled'
        well = whole and code == 0 and not parsed['isError'] and not parsed['unparsable'] and not stopped
        if not well: info['taken'] = None
        if 'calls' not in info and (not well or info.get('again')):  # started for this one reply: each call has to have its own check, as with a kept one
            info.update(calls={'': True} if more else {}, tools={}, first=True)
            for line in output.split(b'\n'): gate_calls(info, line)
        return claude_gate_after(store, env, gate, more or any(w.get('_ref') for w in web), stopped=stopped)
    except Exception as exc:
        print('%s 的安全檢查紀錄讀取失敗，當作沒有執行：%r' % (kind, exc), file=sys.stderr, flush=True)
        try: claude_gate_shut(store, env) if kind == 'claude' else cli_gate_missed(store, kind)
        except Exception: pass
        return False


def claude_gate_shut(store, env):
    """The whole Mac is taken back in this Claude setup because it could not be told whether its hook ran. Kept in memory first, so it holds even
    when the saved data cannot be changed; a later reply seen checking gives it again (claude_gate_after). Never raises."""
    try:
        with store.lock:
            key, takes = claude_gate_key(env), store.__dict__.setdefault('claude_gate_takes', {})
            store.__dict__.setdefault('claude_gate_shut', set()).add(key); takes[key] = takes.get(key, 0) + 1
            if not isinstance(store.data.get('claudeGate'), dict): store.data['claudeGate'] = {}
            store.data['claudeGate'][key] = False
    except Exception as exc: print('收回 Claude 的整台 Mac 權限時沒能存檔：%r' % exc, file=sys.stderr, flush=True)
    try: log_activity(store, 'tool', 'Zook 確認時出錯，當作這一次 Claude 的安全檢查沒有執行。之後 Claude 的 Bot 先只在工作資料夾裡做事，直到再看到安全檢查生效。', by='Zook')
    except Exception: pass


# #390: Codex, Grok and Antigravity with the whole Mac ask at the same boundaries, through their own PreToolUse hook (backend/cli_gate.py).
# Their access is not narrowed: the hook only asks. Gemini (#392) runs without Zook's tools, so it is set up apart (gemini_gate_*).
CLI_GATE_KINDS = ('codex', 'grok', 'antigravity')


def cli_gate_hook(kind, wait):
    """The hook handler for one of CLI_GATE_KINDS: it waits a minute longer than the check itself, and anything but an answer refuses."""
    return {'type': 'command', 'command': gate_command('cli_gate.py', kind) + ' || exit 2', 'timeout': int(wait) + 60}


def codex_gate_args(wait):
    """Codex runs hooks given on its command line only when told not to wait for the user to review them (they are Zook's own).
    onFailure "block": it otherwise runs the tool when its hook fails or runs out of time (in Codex 0.179.0)."""
    hook = cli_gate_hook('codex', wait)
    return ['--dangerously-bypass-hook-trust', '-c', 'hooks.PreToolUse=[{hooks=[{type="command",command=%s,timeout=%d,onFailure="block"}]}]' % (json.dumps(hook['command']), hook['timeout'])]


# Runs the check from one file, only when it is exactly what Zook wrote: read once, compared, and run from memory. -I: no folder but
# Python's own is looked in for modules. Whatever fails ends in a refusal.
HELD_GATE = """import hashlib, json, sys, types
with open(sys.argv[1], 'rb') as f: data = f.read()
if hashlib.sha256(data).hexdigest() != sys.argv[2]: sys.exit(2)
parts = json.loads(data.decode('utf-8'))
gate = sys.modules['zook_gate'] = types.ModuleType('zook_gate'); gate.__file__, gate._PARTS = sys.argv[1], parts
exec(compile(parts['zook_gate.py'], 'zook_gate.py', 'exec'), gate.__dict__)
sys.argv = ['cli_gate.py'] + sys.argv[3:]
exec(compile(parts['cli_gate.py'], 'cli_gate.py', 'exec'), {'__name__': '__main__', '__file__': gate.__file__})"""


def grok_gate_file(grok_dir, wait, held=False):
    """Grok reads hooks from the trusted workspace's .grok/hooks (a folder of Zook's, removed after the reply); failClosed: a crash refuses.
    held: its strict sandbox reads its own folder only, so the pages it opens are looked at by a copy of the check kept there; no other
    tool is asked or answered for. The Bot may write in that folder, but not to this hook file (Grok write-denies the hook files that are
    there when it starts), so the hook itself holds what the copy must be (HELD_GATE): a copy changed or gone refuses."""
    folder = pathlib.Path(grok_dir) / 'hooks'; folder.mkdir(mode=0o700, exist_ok=True)
    hook = dict(cli_gate_hook('grok', wait), failClosed=True); group = {'hooks': [hook]}
    if held:
        here = pathlib.Path(__file__).parent; copy = pathlib.Path(grok_dir) / 'zook-gate-copy.json'
        data = json.dumps({p.name: p.read_text(encoding='utf-8') for p in [here / 'cli_gate.py'] + sorted(here.glob('zook_gate*.py'))}).encode('utf-8')
        copy.write_bytes(data)
        hook['command'] = ' '.join(map(shlex.quote, [gate_python(), '-I', '-c', HELD_GATE, str(copy), hashlib.sha256(data).hexdigest(), 'grok', 'web'])) + ' || exit 2'
        group['matcher'] = 'WebFetch|web_fetch'
    (folder / 'zook-gate.json').write_text(json.dumps({'hooks': {'PreToolUse': [group]}}), encoding='utf-8')


def gemini_gate_file(workspace, wait, env):
    """Gemini reads hooks from the .gemini of the folder it starts in: the Bot's workspace (guard_gemini_folder clears it first), never
    the home folder's, which is the user's own. Gemini runs the tool when its hook fails, times out or gives no answer, so the hook's
    command says no itself whenever the check does not end well, and Gemini's own limit is past Zook's for the whole reply and past the
    longest wait for the user's answer (a hook that hangs ends with the reply). hooksConfig.enabled here outranks the user's settings;
    a user's hooksConfig.disabled naming this hook would still drop it, so then Gemini does not run at all."""
    refuse = json.dumps({'decision': 'deny', 'reason': 'Zook 的安全檢查沒有完成，所以擋下了這個動作。請直接告訴使用者。'})  # ASCII only
    command = '%s || { printf %%s %s; exit 2; }' % (gate_command('cli_gate.py', 'gemini'), shlex.quote(refuse))
    system = pathlib.Path(env.get('GEMINI_CLI_SYSTEM_SETTINGS_PATH') or '/Library/Application Support/GeminiCli/settings.json')
    # Read only, never changed: the user's settings may name the hook in hooksConfig.disabled; the system ones outrank the workspace's
    # hooksConfig too. Either way, or when a file cannot be read, Gemini is not run.
    for path, words in ((pathlib.Path(env.get('GEMINI_CLI_HOME') or pathlib.Path.home()) / '.gemini' / 'settings.json', ('zook-gate',)),
                        (system, ('zook-gate', 'hooksConfig')), (pathlib.Path(env.get('GEMINI_CLI_SYSTEM_DEFAULTS_PATH') or system.with_name('system-defaults.json')), ('zook-gate',))):
        try: text = path.read_text(encoding='utf-8', errors='replace')
        except FileNotFoundError:
            if not os.path.lexists(str(path)): continue
            text = 'zook-gate'  # a link to nothing: cannot tell
        except OSError: text = 'zook-gate'  # cannot tell
        text = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), text)  # JSON may spell a letter as \u0041
        if any(w.lower() in text.lower() for w in words): raise RuntimeError('Gemini 的設定（%s）可能關掉 Zook 的安全檢查，所以這次沒有執行 Gemini。請移除其中的 zook-gate 或 hooksConfig 後再試。' % path)
    limit = min((max(LONG_JOB_TIMEOUT, int(wait)) + 3600) * 1000, 2 ** 31 - 1)  # milliseconds; Node takes a longer one as 1 ms
    hook = {'name': 'zook-gate', 'type': 'command', 'command': command, 'timeout': limit}
    folder = pathlib.Path(workspace) / '.gemini'; folder.mkdir(mode=0o700, exist_ok=True)
    (folder / 'settings.json').write_text(json.dumps({'hooksConfig': {'enabled': True}, 'hooks': {'BeforeTool': [{'hooks': [hook]}]}}), encoding='utf-8')


def gemini_gate_worker(app, job_id, bot, workspace, inventory, env):
    """Gemini has no Zook tools, so its hook asks through a worker of its own: a session with no tools, only the approval card
    (RuntimeSession.gate). Returns the session to close when the reply ends, or None when the reply is no longer running."""
    store = app.store
    session = runtime_module().RuntimeSession([], [], bot['allowCommands'], workspace, lambda *a: app.approve(job_id, *a), lambda event: app.record_event(job_id, event),
                                              inventory=inventory or inventory_for(store), permission_mode=lambda: app.live_permission(bot['id'], job_id))
    with store.lock:
        job = store.find('jobs', job_id)
        if not job or job['status'] != 'running': session.close(); return None
        token = bg_token(app, job) or secrets.token_urlsafe(32)
        app.workers[job_id] = {'token': token, 'session': session, 'tools': []}
        wait = tool_wait(app.schedule_run_for(job) is not None)
    env.update(ZOOK_WORKER_TOKEN=token, ZOOK_TOOL_WAIT=str(wait), ZOOK_WORKER_URL='http://127.0.0.1:%d/api/worker/%s' % (app.server_address[1], job_id))
    return session


def cli_gate_after(store, kind, gate, used_tools):
    """After a reply of one of CLI_GATE_KINDS: a built-in tool that ran without the hook's mark was not checked. Said in the activity record.
    Returns what gate_ran saw, the only sign of a tool from a CLI whose output does not show them (Gemini)."""
    try: ran = gate_ran(gate)
    except Exception: ran = False  # it cannot be told: said below as not checked, and the reply ends as it would have
    if not ran and used_tools: cli_gate_missed(store, kind)
    return ran


def cli_gate_missed(store, kind):
    name = {'codex': 'Codex', 'grok': 'Grok', 'antigravity': 'Antigravity'}.get(kind, kind)
    with store.lock:
        log_activity(store, 'tool', '%s 用了內建工具，但這一次 Zook 的安全檢查沒有執行（可能被管理政策或 CLI 的設定關掉），刪除、對外送出這類動作沒有先問。' % name, by='Zook')


def gate_access_note(note, kind, gated=False):
    """For a CLI that asks through the gate: the boundaries instead of 「ask before deleting」, so the card is the one question."""
    if kind not in GATED_KINDS and not gated: return note
    return note.replace('刪除或覆寫既有檔案前，先向使用者確認。', '') + GATE_NOTE.strip() + ' '


def local_migrate(store):
    """Once per data folder, at start:
    - Claude and Cursor Bots from before the gate get this Mac's permission to use the whole Mac behind it (gateFull, never synced);
    - local scripts are switched off for every Bot: the switch left the edit screen, so a Bot cannot stay open to scripts unseen.
      The zook-cli command itself stays; it reaches only a Bot whose scripts is turned on again on purpose."""
    with store.lock: _local_migrate(store)


def _local_migrate(store):
    settings = store.data['settings']; changed = False
    if not settings.get('gateFullSet'):
        for bot in store.data['bots']: set_gate_full(bot)
        settings['gateFullSet'] = True; changed = True
    if not settings.get('heldTold'):  # held in by a version that did not say so (0.23.1): said once now
        held_tell(store, [b.get('name') for b in store.data['bots'] if b.get('localLimit')], '之前的版本已自動收緊這些 Bot')
        settings['heldTold'] = True; changed = True
    before = held_marks(store)
    if held_in_migrate(store):
        changed = True; held_told(store, before, '升級時發現這些 Bot 是由其他 Bot 建立，或從另一台 Mac 同步來的')
    if not settings.get('scriptsOff'):
        for bot in store.data['bots'] + (store.data.get('deletedBots') or []):
            if bot.get('scripts') is not False: bot['scripts'] = False
        settings['scriptsOff'] = True; changed = True
    if changed: store.save()


# What this Mac allows a Bot. Never taken from a copy put back: a backup holds what was allowed then, maybe on another Mac.
LOCAL_GRANTS = ('access', 'accessFolder', 'permissionMode', 'isAdmin', 'scripts', 'gateFull', 'localLimit', 'alwaysAllow')
NOTHING_HERE = lambda: dict(settings={}, bots=[], deletedBots=[], customProviders=[], connectors=[])  # recover_data: nothing on this Mac to go by


def restore_keep_access(old, new):
    """A copy put back (backup_restore, recover_data). Nothing in it widens what this Mac allows or starts a program this Mac has not
    set up: the defaults in 設定, each Bot's 存取範圍, 主動性, 管理員 and local scripts, the custom CLIs, the connectors that are on and
    Claude's checked hook are what this Mac has now. A Bot this Mac has never had keeps to its workspace and 謹慎 (hold_in) until the
    user changes it here; a Bot whose model in the copy is another CLI than here loses the whole-Mac permission (limit_locally), and
    every schedule in the copy is off until the user turns it on here. Runs again on the loaded data, after the upgrades a file gets."""
    settings, here_settings = new['settings'], old.get('settings') or {}
    for key in ('access', 'accessFolder', 'permissionMode', 'sharedMcp'):
        if key in here_settings: settings[key] = copy.deepcopy(here_settings[key])
        else: settings.pop(key, None)
    settings.setdefault('sharedMcp', []); settings['abilitiesV2'] = True  # nor does an upgrade pick a 管理員 by name (core.py)
    new['customProviders'] = copy.deepcopy(P.custom_list(old))
    custom = lambda p: isinstance(p, str) and p.startswith(P.CUSTOM_PREFIX)
    # A custom CLI runs with no sandbox of Zook's: only where this Mac itself set it, never because the copy names one.
    if custom(settings.get('provider')) and settings.get('provider') != here_settings.get('provider'):
        if here_settings.get('provider'): settings['provider'] = here_settings['provider']
        else: settings.pop('provider', None); settings.pop('model', None)  # the built-in default
    own_order = lambda d: d.get('fallbacks') if isinstance(d.get('fallbacks'), list) else []
    if isinstance(settings.get('fallbacks'), list): settings['fallbacks'] = [x for x in settings['fallbacks'] if not custom(x) or x in own_order(here_settings)]
    clean_fallback_models(settings)  # #425
    for key in ('google', 'googleOthers', 'gmail'):  # sign-ins in this Mac's Keychain are used only as this Mac set them up
        if key in here_settings: settings[key] = copy.deepcopy(here_settings[key])
        else: settings.pop(key, None)
    local_connectors = [c for c in old.get('connectors') or [] if isinstance(c, dict)]
    known = {c.get('id') for c in local_connectors}
    brought = [copy.deepcopy(c) for c in new.get('connectors') or [] if isinstance(c, dict) and c.get('id') not in known]  # off: not in sharedMcp
    for c in brought:  # and with no sign-in or key of this Mac's: it is signed in again once the user turns it on here
        for key in ('oauth', 'otherAccounts', 'secretId', 'private'): c.pop(key, None)
        if isinstance(c.get('moreSecrets'), dict): c['moreSecrets'] = {k: '' for k in c['moreSecrets']}
    new['connectors'] = copy.deepcopy(local_connectors) + brought
    if isinstance(old.get('claudeGate'), dict): new['claudeGate'] = copy.deepcopy(old['claudeGate'])
    else: new.pop('claudeGate', None)
    for item in new.get('schedules') or []:
        if isinstance(item, dict): item['on'] = False
    listed = lambda data: [b for b in (data.get('bots') or []) + (data.get('deletedBots') or []) if isinstance(b, dict)]
    here = {b.get('id'): b for b in listed(old)}
    kind = lambda bot, data: provider_kind(bot.get('provider') or (data.get('settings') or {}).get('provider', 'codex'))
    for bot in listed(new):
        was = here.get(bot.get('id')) or {}
        if custom(bot.get('provider')) and bot['provider'] != was.get('provider'): bot.update(provider='', model='')
        if isinstance(bot.get('fallbacks'), list): bot['fallbacks'] = [x for x in bot['fallbacks'] if not custom(x) or x in own_order(was)]
        clean_fallback_models(bot)  # #425
        was = here.get(bot.get('id'))
        if was is None or was.get('recovered'): hold_in(bot); continue  # found in an old copy by an earlier version: never allowed here
        for key in LOCAL_GRANTS:
            if key in was: bot[key] = copy.deepcopy(was[key])
            else: bot.pop(key, None)
        if kind(bot, new) != kind(was, old):
            had = bot.pop('gateFull', None); bot.pop('alwaysAllow', None)  # #411: another CLI in the copy than here
            if had or kind(bot, new) in GATED_KINDS: hold_scope(bot)
    # One 管理員, the one this Mac has: a Bot back from the copy that was 管理員 when it was set aside here steps down.
    admins = [b for b in new.get('bots') or [] if isinstance(b, dict) and b.get('isAdmin')]
    if len(admins) > 1:
        now = {b.get('id') for b in old.get('bots') or [] if isinstance(b, dict) and b.get('isAdmin')}
        chosen = next((b for b in admins if b['id'] in now), admins[0])
        for b in admins:
            if b is not chosen: b['isAdmin'] = False


def held_in_migrate(store):
    """Once per data folder: Bots from before the hold that the user did not set up here, made by another Bot (its 新增 Bot call is
    still in a reply's record) or arrived from another Mac (this Mac's sync record says its version here was written elsewhere, not
    changed here since), keep to their workspace and 謹慎. A Bot of this Mac's own that has not changed since joining is held in too."""
    settings = store.data['settings']
    if settings.get('heldInSet'): return False
    stamps = sync_marks(store)['stamps'] if (store.dir / 'sync-marks.json').exists() else {}
    synced = {k for k, v in stamps.items() if isinstance(v, list) and len(v) > 2 and v[2] is False}
    made = {str((c.get('arguments') or {}).get('name') or '').strip().lower() for j in store.data.get('jobs') or [] for c in j.get('toolCalls') or []
            if str(c.get('name') or '').endswith('zook_create_bot')} - {''}
    for bot in store.data['bots']:
        if bot.get('localLimit'): continue
        if 'bots:' + str(bot.get('id')) in synced or str(bot.get('name') or '').strip().lower() in made: hold_in(bot)
    for bot in store.data.get('deletedBots') or []:  # found in an old copy by an earlier version, before it was held in there
        if isinstance(bot, dict) and bot.get('recovered') and not bot.get('localLimit'): hold_in(bot)
    settings['heldInSet'] = True
    return True


# ---- Zook itself held Bots in (queue #46): one plain line in the activity record and one Mac notification, naming the Bots, why and
# where to widen them again. Only telling: what is held in, and how, is decided by the rules above.
HELD_WHERE = '要放寬，請在 Mac 的 Zook 視窗打開該 Bot 的對話，按上方的「恢復整台 Mac」。'


def held_marks(store):
    """Lock held. Which Bots are held in now, by id, for held_told afterwards. Those set aside count too: one that comes back
    (a 取代 join in sync) as it was is not told again."""
    return {str(b.get('id')): bool(b.get('localLimit')) for b in store.data['bots'] + (store.data.get('deletedBots') or []) if isinstance(b, dict)}


def held_told(store, before, why, quiet=()):
    """Lock held. Tell about the Bots held in since held_marks gave `before`, and new ones that arrived held in. quiet: ids whose
    activity line was already written (only the notification is added)."""
    found = [b for b in store.data['bots'] if isinstance(b, dict) and b.get('localLimit') and not before.get(str(b.get('id')))]
    names = [b.get('name') for b in found]
    loud = [b.get('name') for b in found if b.get('id') not in quiet]
    if loud: held_tell(store, loud, why)
    if len(loud) < len(names): held_tell(store, [n for n in names if n not in loud], why, log=False)
    return names


def held_tell(store, names, why, what='只限工作資料夾、先問', where=None, log=True):
    """Lock held. Nothing when no Bot is named. Before the service is up (a damaged data file is replaced while Zook starts), the
    notification waits on the store and is queued when the service starts (held_attach)."""
    names = [n for n in dict.fromkeys(' '.join(str(n or '').split())[:40] for n in names) if n]
    if not names: return
    shown = ''
    for name in names:
        more = '「%s」' % name
        if shown and len(shown) + len(more) > 80: shown += '等 %d 個 Bot' % len(names); break
        shown += ('、' if shown else '') + more
    if log: log_activity(store, 'bot', '%s：Zook 把 %s 設為%s。%s' % (why, shown, what, where or HELD_WHERE), by='Zook')
    note = ('Zook 收緊了 %d 個 Bot 的權限' % len(names), '%s：%s 設為%s。%s' % (why, shown, what, where or '要放寬請到 Mac 的 Zook 視窗，打開該 Bot 的對話，按上方的「恢復整台 Mac」。'))
    app = getattr(store, 'notice_app', None)
    if app is not None: app.notify(note[0], note[1], 'page', 'activity', '', always=True)
    else: store.__dict__.setdefault('held_waiting', []).append(note)


def held_attach(app):
    """When the service starts: notifications from now on go to it, and those that waited are queued."""
    app.store.notice_app = app
    for title, body in app.store.__dict__.pop('held_waiting', []): app.notify(title, body, 'page', 'activity', '', always=True)


def worker_gate(server, conn, worker, job_id, params):
    """The worker's 'gate' request (handler.py): ask on the approval card while the CLI's hook waits. When the hook stops waiting
    (its CLI gave up or ended it), the card is taken down rather than left for an answer that can no longer reach anything."""
    call_id, done = uuid.uuid4().hex, threading.Event()
    def watch():
        while not done.wait(1):
            try:
                readable = select.select([conn], [], [], 0)[0]
                gone = bool(readable) and not conn.recv(1, socket.MSG_PEEK)
            except (OSError, ValueError): gone = True
            if gone: server.withdraw(job_id, call_id); return
    threading.Thread(target=watch, daemon=True).start()
    try: return worker['session'].gate(params, call_id)
    finally: done.set()


def native_record(job, w):
    """Lock held. The activity record of one built-in tool call the CLI reported: who allowed it (the user on an approval card, or
    nobody had to) and whether it worked, as two separate things."""
    ref = w.get('_ref'); status = w.get('status', 'completed')
    by_user = bool(ref) and any(a.get('name') == 'zook_native_gate' and a.get('status') == 'approved' and (a.get('arguments') or {}).get('toolUseId') == ref for a in job.get('approvals') or [])
    out = dict(dict(category='external_read'), id=ID(), createdAt=NOW(), **{k: v for k, v in w.items() if k != '_ref'})
    refused = bool(ref) and any(a.get('name') == 'zook_native_gate' and a.get('status') == 'denied' and (a.get('arguments') or {}).get('toolUseId') == ref for a in job.get('approvals') or [])
    out.update(status=status, approvedBy='user' if by_user else 'auto', autoApproved=not by_user and status == 'completed')
    if refused: out['refused'] = True  # never ran: refused on its approval card (a result's words saying "denied" do not show that)
    return out


def pin_attempt(store, job_id, bot, provider, model):
    """Lock held. The one place a try fixes its account (#386): pinned_bot, and `ran` written at once so the account cannot be removed
    meanwhile. Every path that calls billing_still_ok or _run_attempt goes through it, so the check and the run use the same account."""
    run_bot = pinned_bot(bot, provider); job = store.find('jobs', job_id)
    if job is not None: job['ran'] = [provider, model, run_bot['account']]
    return run_bot


def billing_still_ok(store, job_id, bot, provider, account, fixed):
    """Before a reply is sent again (its conversation could not be continued, or it was too long): a Bot whose model must not run on API
    billing has its sign-in asked again, as before the first try. False, and the reply stops, when it is no longer a subscription."""
    if not fixed: return True
    stopped = lambda: (store.find('jobs', job_id) or {}).get('status', 'running') != 'running'
    with store.lock:
        if stopped(): return False  # no sign-in is asked for a stopped reply
    auto_recheck_live(store, bot, provider, account, job_id)
    with store.lock:
        if stopped(): return False
        key_account = account if account is not None else (bot_account(bot, provider) or {}).get('id', '')
        problem = auto_billing_problem(store, provider, key_account)
        if problem:
            stale = auto_billing_stale(store, auto_billing_keys(store, bot, [(provider, '', account, False)]))
        else: return True
    if stale:  # a watched sign-in not checked recently: checked now
        auto_recheck(store, auto_billing_keys(store, bot, [(provider, '', account, False)]), job_id)
        with store.lock:
            if stopped(): return False
            problem = auto_billing_problem(store, provider, key_account)
        if not problem: return True
    with store.lock:
        job = store.find('jobs', job_id) or {}
        if job.get('status') == 'running':
            job.update(status='failed', error='%s 現在不能用（%s），所以沒有重送。請到「各模型使用量」確認。' % (auto_choice_name(provider, key_account), problem), finishedAt=NOW())
            store.finish_message(job, '', 'failed'); store.save()
    return False
