# 自動配 (#359, 使用者 2026-11-27): when a Bot is made on 自動配, its model is matched once from what it is for (job title, name, persona,
# work instructions), never from the quota left, and stays on that CLI, account and model from then on. Zook never picks a model or an
# account for a message, and never switches to another account of the same CLI (#358): only the backup list the user set, other CLIs
# on subscriptions only. Also the sign-in checks that keep anything Zook chose off API billing (#132). Loaded by backend/server.py into
# one shared namespace.
AUTO = 'auto'  # what the Bot form sends for 自動配; a saved Bot is never left on it
AUTO_MODELS = ('codex', 'claude', 'grok', 'antigravity', 'cursor')
AUTO_DEFAULT_OFF = ('antigravity', 'cursor')  # never matched by 自動配: Antigravity carries an account risk the user accepts by choosing it; Cursor came later
AUTO_SUBSCRIPTIONS = ('Claude 訂閱帳號', 'ChatGPT 帳號', 'Grok 帳號', 'Google 帳號')
AUTO_MIN_LEFT = 10  # percent of quota a member must have left to take new work (tasks.py)
AUTO_TASKS = dict(image=('看圖', ('codex', 'claude', 'antigravity', 'grok')), code=('寫程式', ('codex', 'claude', 'grok', 'antigravity', 'cursor')),
                  analysis=('長篇分析', ('claude', 'codex', 'antigravity', 'grok', 'cursor')), quick=('簡短問答', ('claude', 'codex', 'antigravity', 'cursor', 'grok')))  # measured: Grok thinks for tens of seconds before a short answer
AUTO_LONG = 1500
_AUTO_CODE = re.compile(r'```|`[^`\n]+`|程式|代碼|除錯|函式|腳本|報錯|重構|編譯|正則|(?<![a-z])(?:bug|debug|python|javascript|typescript|swift|sql|html|css|api|json|regex|script|git|commit|refactor|traceback|function)(?![a-z])', re.I)
_AUTO_ANALYSIS = re.compile(r'分析|比較|評估|研究|報告|策略|總結|摘要|規劃|企劃|優缺點|深入|(?<![a-z])(?:analy[sz]e|analysis|compare|research|report|summari[sz]e)(?![a-z])', re.I)


# What a Bot is for, read from its job title first, then its name, then its persona. Work instructions come last (bot_work): a team
# often shares one text, which would make every member look alike.
_ROLE_CODE = re.compile(r'工程師|程式|軟體|前端|後端|開發者|資料庫|(?<![a-z])(?:engineer|developer|coder|devops|programmer)(?![a-z])', re.I)
_ROLE_ANALYSIS = re.compile(r'法規|法務|合規|品質|品管|財務|會計|稽核|營運|研發|研究|分析|策略|風險|審查|查核|數據|顧問|規劃|企劃|採購|供應鏈|(?<![a-z])(?:legal|compliance|quality|finance|accounting|audit|research|analyst|strategy|risk|planning)(?![a-z])', re.I)


def auto_role(bot):
    """'code', 'analysis' or None for a Bot whose role does not lean either way (design, marketing, sales, general help)."""
    for text in (bot.get('jobTitle'), bot.get('name'), (bot.get('persona') or '')[:300]):
        text = str(text or '')
        if _ROLE_CODE.search(text): return 'code'
        if _ROLE_ANALYSIS.search(text): return 'analysis'
    return None


_auto_checking = threading.Lock()


def auto_task(content, names=()):
    """The kind of work a text asks for, from the text and attached file names (a task's spec, a Bot's persona)."""
    suffixes = [pathlib.Path(str(n)).suffix.lower() for n in names]
    text = content if isinstance(content, str) else ''
    if any(s in IMAGE_TYPES for s in suffixes): return 'image'
    if _AUTO_CODE.search(text): return 'code'
    if suffixes or len(text) >= AUTO_LONG or _AUTO_ANALYSIS.search(text): return 'analysis'
    return 'quick'


def auto_status(provider):
    """What the CLI reports about its sign-in. Runs the CLI, so it is never called while a reply is being sent."""
    account = account_status(provider)
    return auto_state(provider, account['status'], account['method'])


def auto_state(provider, status, method, account=None):
    """Only a sign-in known to be a subscription counts as free to use; anything else is treated as billed."""
    signed = True if status == 'logged_in' else False if status == 'not_logged_in' else None
    if account and account.get('type') == 'key': return dict(signedIn=signed, billed=True)
    return dict(signedIn=signed, billed=method not in AUTO_SUBSCRIPTIONS or any(provider_env(provider, account).get(k) for k in ACCOUNT_KEYS.get(provider, ())))


# Extra accounts are keyed 'provider@account' in autoStatus and quota.
def auto_accounts(store, provider=None):
    return [a for a in store.data.get('accounts') or [] if isinstance(a, dict) and a.get('provider') in AUTO_MODELS and (provider is None or a['provider'] == provider)]


def auto_account_key(account): return account['provider'] + '@' + account['id']


def auto_account_status(account):
    """What the CLI reports about one extra account's sign-in. Runs the CLI."""
    view = account_view(account)
    return auto_state(account['provider'], view['status'], view['method'], account)


def auto_account_name(account_id): return (find_account(account_id) or {}).get('name', '')


def auto_choice_name(provider, account_id=''):
    """'Codex', or 'Codex（Waifdance）' for an extra account."""
    short = provider_label(provider).split('（')[0]
    return '%s（%s）' % (short, auto_account_name(account_id)) if account_id else short


def merge_auto_status(old, new):
    """A check that could not finish keeps what was known before."""
    return {p: (old[p] if s.get('signedIn') is None and p in old else s) for p, s in new.items()}


def auto_known_billed(state):
    return bool(state) and state.get('signedIn') is True and bool(state.get('billed'))


AUTO_FRESH = 600  # seconds a sign-in check counts as current, for a Bot whose fixed model must not run on API billing


def refresh_auto_status(store, wait=False):
    if not _auto_checking.acquire(blocking=wait): return  # one check at a time; wait=True waits for the one under way
    try:
        found = {p: sign_in_checked(p, lambda p=p: auto_status(p)) for p in AUTO_MODELS if P.spec(store.data, p) and find_cli(p)}
        with store.lock: extras = [dict(a) for a in auto_accounts(store) if P.spec(store.data, a['provider'])]
        for account in extras:
            if find_cli(account['provider']): found[auto_account_key(account)] = sign_in_checked(auto_account_key(account), lambda a=account: auto_account_status(a))
        with store.lock:
            store.data['autoStatus'] = merge_auto_status(store.data.get('autoStatus') or {}, found)
            try: store.save()
            except OSError: pass  # kept in memory; the next save writes it
    finally: _auto_checking.release()


def _window_open(window, snap, now):
    reset = window.get('resetsAt')
    try:
        if isinstance(reset, (int, float)): at = reset / 1000 if reset > 1e12 else reset
        else: at = datetime.datetime.fromisoformat(str(reset).replace('Z', '+00:00')).timestamp()
    except (ValueError, TypeError):
        try: at = datetime.datetime.fromisoformat(snap['updatedAt']).timestamp() + 5 * 3600
        except (KeyError, ValueError, TypeError): return False
    return at > now


BACKUP_MIN_LEFT = 20  # a backup with less left than this is used only when every backup is that low


def backup_low(store, provider, account_id='', model=''):
    """True when less than BACKUP_MIN_LEFT% is left in a limit that has not reset yet (quota_low, the shared reading, #323)."""
    return quota_low(store, provider, account_id, BACKUP_MIN_LEFT, model)


def backups_with_room(store, bot, backups):
    """The backups in order, those with less than 20% left moved after the rest: a nearly used-up account answers only when nothing else can."""
    def low(x):
        own = None if x[2] is not None else bot_account(bot, x[0])
        account = x[2] or (own or {}).get('id') or ''
        return backup_low(store, x[0], account, x[1])
    marks = [low(x) for x in backups]
    return [x for x, m in zip(backups, marks) if not m] + [x for x, m in zip(backups, marks) if m]


def auto_quota_low(store, provider, account_id='', model=''):
    """True when less than AUTO_MIN_LEFT% is left in a limit that has not reset yet (quota_low, the shared reading, #323)."""
    return quota_low(store, provider, account_id, AUTO_MIN_LEFT, model)


def match_choices(store, task):
    """Lock held. What 自動配 may give a new Bot for this kind of work, best fit first: (CLI, account id; '' its own sign-in) on a
    sign-in known to be a subscription. Never API billing, never Antigravity or Cursor, never by the quota left. [] when none."""
    status, out = store.data.get('autoStatus') or {}, []
    sub = lambda key: isinstance(status.get(key), dict) and status[key].get('signedIn') is True and status[key].get('billed') is False and match_fresh(status[key], key)
    for p in AUTO_TASKS[task][1]:
        if p in AUTO_DEFAULT_OFF or not (P.spec(store.data, p) and find_cli(p)): continue
        if task == 'image' and not ability_on(store, p, 'images'): continue
        chosen = default_account(p)  # the 預設 the user set (#386) comes first; one not confirmed a subscription is skipped
        extra = [(p, a['id']) for a in auto_accounts(store, p) if a.get('type') != 'key' and sub(auto_account_key(a))]
        if chosen: out += sorted(extra, key=lambda x: x[1] != chosen['id'])  # '' would run on it too: it is not listed again
        else: out += ([(p, '')] if sub(p) else []) + extra
    return out


def match_fresh(state, key):
    """Checked within AUTO_FRESH, and its sign-in files unchanged since (a sign-in switched outside Zook is checked again first)."""
    if not isinstance(state.get('checkedAt'), (int, float)) or time.time() - state['checkedAt'] > AUTO_FRESH: return False
    return 'signIn' in state and state['signIn'] == auth_fingerprint(key)  # a state with no fingerprint (an old copy) is checked again


def match_stale(store):
    """Lock held. Whether 自動配 should have the sign-ins checked before a Bot is made: never checked, or no subscription checked lately."""
    status = store.data.get('autoStatus')
    if not isinstance(status, dict): return True
    return not any(isinstance(s, dict) and s.get('signedIn') is True and s.get('billed') is False and match_fresh(s, k) for k, s in status.items())


AUTO_WORK = dict(code='寫程式多', analysis='分析和寫報告多', image='常要看圖', quick='一般問答和文書為主')


def bot_work(bot, instructions=True):
    """'code', 'analysis' or 'quick': what a Bot is for, from its job title, name and persona, then its work instructions."""
    role = auto_role(bot)
    if role: return role
    text = str(bot.get('instructions') or '')[:3000] if instructions else ''
    if _ROLE_CODE.search(text): return 'code'
    if _ROLE_ANALYSIS.search(text): return 'analysis'
    found = auto_task(' '.join([str(bot.get('persona') or '')[:3000], text]))
    return found if found in ('code', 'analysis') else 'quick'


def auto_assign(store, bot, instructions=True, grant=False):
    """Lock held. Fix a model for the Bot from what it is for. Returns the reason (「寫程式多，配 Codex」), or '' when none could be picked.
    grant: the user is making this Bot on this Mac right now. Anything else (a Bot made by another Bot, on the phone) never widens what
    it may reach (set_access_after_match in core.py)."""
    task = bot_work(bot, instructions)
    found = match_choices(store, task)
    if not found: return ''
    provider, account = found[0]
    return _auto_fix(store, bot, provider, account, auto_known_model(store, provider, account), '%s，配 %s' % (AUTO_WORK[task], auto_choice_name(provider, account)), grant)


def _auto_fix(store, bot, provider, account, model, reason, grant):
    """Lock held. The Bot stays on this CLI, account and model. It is marked as Zook's match, so it never runs on API billing (#132)."""
    was = _bot_provider(bot, store.data)
    bot.update(provider=provider, account=account, model=model, autoAssigned=True, autoReason=reason)
    for key in AUTO_OLD_MARKS: bot.pop(key, None)
    if model: bot.pop('autoModelPending', None)
    else: bot['autoModelPending'] = True  # the CLI's own default is not known yet: the model of its first reply is kept (app.py)
    set_access_after_match(bot, grant, was)
    return reason


def auto_default_fix(store, bot, grant, why):
    """Lock held. Nothing could be matched: the default CLI in 設定, fixed as it is now. Returns what to say."""
    settings = store.data['settings']
    provider = settings.get('provider') or 'codex'
    if not P.spec(store.data, provider): provider = 'codex'
    model = settings.get('model', '') if provider == settings.get('provider') else ''
    return _auto_fix(store, bot, provider, '', clean_model(model) or '', '%s，先用設定的預設模型 %s' % (why, auto_choice_name(provider)), grant)


def auto_known_model(store, provider, account=''):
    """Lock held. The CLI's default model, as this Mac sets it: the default model in 設定 for the default CLI, or Codex's own setting.
    '' when it is not written anywhere (Claude, Cursor, Grok, Antigravity): then the model of the Bot's own first reply is kept. Never
    a model another Bot or an earlier reply used."""
    settings = store.data['settings']
    if provider == settings.get('provider', 'codex') and clean_model(settings.get('model')): return settings['model']
    if provider_kind(provider) == 'codex':
        return clean_model(codex_default_model(provider_env(provider, find_account(account, provider) if account else None))) or ''
    return ''


def auto_pin_model(store, bot_id, provider, usage):
    """Lock held. A Bot matched automatically whose model was not known keeps the model its first reply reported."""
    bot = store.find('bots', bot_id)
    if not bot or not bot.get('autoModelPending') or bot.get('provider') != provider or not clean_model((usage or {}).get('model')): return
    bot['model'] = usage['model']; bot.pop('autoModelPending', None)


def auto_billing_problem(store, provider, account_id):
    """Lock held. For a Bot matched automatically: why the account it really runs on may cost money now, or ''. Checked before
    its model and each backup run, since an account can be removed, signed out or switched to API billing after the match."""
    if account_id:
        account = find_account(account_id, provider)
        if not account: return '帳號已移除'
        if account.get('type') == 'key': return 'API 計費的帳號不會自動換上'
        key = auto_account_key(account)
    else: key = provider
    state = (store.data.get('autoStatus') or {}).get(key) or {}
    if auto_known_billed(state): return 'API 計費的帳號不會自動換上'
    if _auto_stale(state, key): return '最近沒能確認是訂閱帳號'
    return '' if state.get('signedIn') is True and state.get('billed') is False else '還沒確認是訂閱帳號'


def auto_status_forget(store, provider):
    """A sign-in of this CLI (its own or an extra account) is being changed in Zook: its billing is checked again before the next use."""
    with store.lock:
        for key, state in (store.data.get('autoStatus') or {}).items():
            if (key == provider or key.startswith(provider + '@')) and isinstance(state, dict): state.pop('checkedAt', None)


def auto_recheck(store, keys, job_id=None):
    """Ask each CLI now which sign-in (and so which billing) these keys use. Runs the CLIs: never with the lock held. A key whose CLI
    cannot say is left unchecked, so it is not used. Asked for a reply (job_id): no further one once it was stopped."""
    for key in dict.fromkeys(keys):
        provider, _, account_id = key.partition('@')
        with store.lock:
            if job_id and (store.find('jobs', job_id) or {}).get('status', 'running') != 'running': return
            account = dict(find_account(account_id, provider) or {}) if account_id else None
        state = sign_in_checked(key, lambda: auto_account_status(account) if account else auto_status(provider) if not account_id else dict(signedIn=None, billed=True))
        with store.lock:
            status = store.data.setdefault('autoStatus', {})
            if state.get('signedIn') is None: (status.get(key) or {}).pop('checkedAt', None)  # could not say: not used until it can
            else: status[key] = state


def auto_billing_keys(store, bot, chain):
    """Lock held. The sign-ins a fixed Bot's tries really use, as autoStatus keys."""
    keys = []
    for p, _, a, _ in chain:
        acct = a if a is not None else (bot_account(bot, p) or {}).get('id', '')
        account = find_account(acct, p) if acct else None
        keys.append(auto_account_key(account) if account else p)
    return keys


def auto_billing_stale(store, keys):
    """Lock held. Whether any of these sign-ins was not checked recently."""
    status = store.data.get('autoStatus') or {}
    return any(_auto_stale(status.get(k) or {}, k) for k in keys)


# CLIs whose sign-in Zook cannot watch on disk (Claude keeps it in the Keychain; Cursor and Antigravity in their own stores): their
# billing is asked of the CLI itself right before each request (auto_recheck_live), so only a check from these last seconds counts:
# no cached answer is used. Asking takes about 0.1 s for Claude and 1 s for Cursor (measured 2026-11-22).
UNWATCHED = ('claude', 'cursor', 'antigravity')
AUTO_LIVE = 10


def auto_unwatched(key): return provider_kind(str(key).partition('@')[0]) in UNWATCHED


def auto_recheck_live(store, bot, provider, account, job_id=None):
    """Right before a request of a Bot whose model must not run on API billing: ask a CLI Zook cannot watch which sign-in it uses now,
    and any other whose check is old (a backup taking over 15 minutes into a reply, #132), instead of skipping it as unconfirmed."""
    with store.lock: key = auto_billing_keys(store, bot, [(provider, '', account, False)])[0]; stale = auto_billing_stale(store, [key])
    if auto_unwatched(key) or stale: auto_recheck(store, [key], job_id)


def sign_in_checked(key, ask, tries=3):
    """Runs ask() (the CLI says which sign-in it uses) between two readings of the sign-in files. Only an answer with the files unchanged
    meanwhile is kept, with that fingerprint, so a sign-in switched during the check is never recorded as the one checked (#132)."""
    for _ in range(tries):
        before = auth_fingerprint(key)
        try: state = ask()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError): return dict(signedIn=None, billed=True)
        if auth_fingerprint(key) == before:
            if state.get('signedIn') is not None: state.update(checkedAt=time.time(), signIn=before)
            return state
    return dict(signedIn=None, billed=True)  # it kept changing: not known


def _auto_stale(state, key):
    """Not checked recently enough, or its sign-in files changed since (a sign-in switched outside Zook)."""
    limit = AUTO_LIVE if provider_kind(str(key).partition('@')[0]) in UNWATCHED else AUTO_FRESH
    if not isinstance(state.get('checkedAt'), (int, float)) or time.time() - state['checkedAt'] > limit: return True
    return 'signIn' in state and state['signIn'] != auth_fingerprint(key)


def auth_fingerprint(key):
    """When the files a CLI keeps its sign-in in last changed, for a sign-in Zook can see on disk (Claude keeps its own in the Keychain)."""
    provider, _, account_id = str(key).partition('@')
    account = find_account(account_id, provider) if account_id else None
    if account_id:  # an extra account signs in inside its own folder; a key account has nothing on disk to watch
        try: files = [account_dir(account['id'])] if account and account.get('type') == 'login' and provider in ACCOUNT_HOME else []
        except ValueError: files = []
    elif provider_kind(provider) == 'codex' and provider_env(provider).get('CODEX_HOME'): files = [pathlib.Path(provider_env(provider)['CODEX_HOME']).expanduser() / 'auth.json']  # where the CLI really keeps it (#132)
    else: files = [pathlib.Path(os.path.expanduser(p)) for p in AUTH_FILES.get(provider_kind(provider) or '', ())]
    out = []
    for f in files:
        try: out.append([str(f), max([f.stat().st_mtime] + [c.lstat().st_mtime for c in f.iterdir()] if f.is_dir() else [f.stat().st_mtime])])
        except OSError: out.append([str(f), 0])
    return out


AUTH_FILES = {'codex': ('~/.codex/auth.json',), 'grok': ('~/.grok',), 'generic': ('~/.gemini/oauth_creds.json',), 'claude': ('~/.claude/.credentials.json',)}


def auto_on_create(store, bot, instructions=True, grant=False):
    """Lock held. A new Bot on 自動配 gets its model now, once; when none can be matched it gets the default in 設定. Never left on 自動配."""
    for key in AUTO_MARKERS + AUTO_OLD_MARKS: bot.pop(key, None)
    if bot.get('provider') != AUTO: return ''
    return auto_assign(store, bot, instructions, grant) or auto_default_fix(store, bot, grant, '還沒能確認哪個訂閱帳號可用')


def auto_on_edit(store, before, after, body):
    """Lock held. Saving a Bot: choosing 自動配 matches it once, as when it is made; a model chosen by hand ends the match. Editing its
    work never matches it again (#359). Returns what to tell the user, or ''."""
    if after.get('localLimit') and not before.get('localLimit'): held_tell(store, [after.get('name')], '在手機上換了這個 Bot 的模型')  # local_choice(local=False)
    if after.get('provider') == AUTO:
        if after.get('preparing') and 'provider' not in body: return ''  # still being prepared (prepare.py): matched when that ends
        if body.get('provider') != AUTO: auto_fix_old(store, after); return ''  # left on 自動選擇 from before, and the user did not choose it now
        return '已自動配好：' + auto_on_create(store, after, grant=True)  # the user chose 自動配 here, now
    if not before.get('autoAssigned'): return ''
    if not after.get('model') and after.get('provider') == before.get('provider'): after['model'] = before.get('model') or ''  # 「預設」 in the form: the model it was matched with
    if any((after.get(k) or '') != (before.get(k) or '') for k in ('provider', 'account', 'model')):
        for key in AUTO_MARKERS: after.pop(key, None)
    return ''  # the user picked a model, or only its work changed: it stays


AUTO_MARKERS = ('autoAssigned', 'autoReason', 'autoModelPending')  # this Mac's own automatic match
AUTO_OLD_MARKS = ('autoRematch', 'autoOldReason', 'autoMovedFrom', 'autoPending', 'autoPendingTold')  # left by versions that matched again later


def auto_last_used(store, bot):
    """Lock held. (CLI, model, account id) of the Bot's latest finished reply that this Mac can still run, or None."""
    jobs = [j for j in store.data['jobs'] if j.get('botId') == bot.get('id') and j.get('status') == 'completed']
    for job in sorted(jobs, key=lambda j: str(j.get('finishedAt') or j.get('createdAt') or ''), reverse=True):
        ran, u = job.get('ran'), job.get('usage') if isinstance(job.get('usage'), dict) else {}
        p, m, a = (ran[0], ran[1], ran[2]) if isinstance(ran, list) and len(ran) > 2 else (u.get('provider'), u.get('model'), u.get('account'))
        if not isinstance(p, str) or p == AUTO or p in REMOVED_PROVIDERS or not P.spec(store.data, p): continue
        a = a if isinstance(a, str) and a and find_account(a, p) else ''
        return p, clean_model(m) or '', a
    return None


def auto_fix_old(store, bot):
    """Lock held. A Bot left on 自動選擇 by an older version (or another Mac): fixed on the model of its latest reply, else the default
    in 設定, and the activity log says so. Never widens what it may reach."""
    last = auto_last_used(store, bot)
    if last:
        reason = '原本每則訊息自動挑模型，改固定用最近一次回覆用的 %s' % auto_choice_name(last[0], last[2])
        _auto_fix(store, bot, last[0], last[2], last[1] or auto_known_model(store, last[0], last[2]), reason, False)
    else: reason = auto_default_fix(store, bot, False, '原本每則訊息自動挑模型，沒有回覆紀錄')
    log_activity(store, 'bot', 'Bot「%s」%s。可以在編輯 Bot 改。' % (bot.get('name', ''), reason), by='Zook')


def auto_migrate(store, tell=True):
    """At start: every Bot still on 自動選擇 gets a fixed model (auto_fix_old), and the old 自動選用 switches and re-match marks are
    dropped. Runs no CLI: the sign-ins 自動配 needs are checked when the first Bot is made (handler.py)."""
    with store.lock:
        settings, changed, held = store.data['settings'], False, held_marks(store)
        for key in ('autoModels', 'autoAccounts', 'autoFixed', 'autoByWork'):
            if key in settings: settings.pop(key); changed = True
        for state in (store.data.get('autoStatus') or {}).values():  # a check with no sign-in fingerprint (an old copy) is not trusted: asked again
            if isinstance(state, dict) and 'signIn' not in state and state.pop('checkedAt', None) is not None: changed = True
        for bot in store.data['bots'] + [b for b in store.data.get('deletedBots') or [] if isinstance(b, dict)]:
            if any(k in bot for k in AUTO_OLD_MARKS):
                for k in AUTO_OLD_MARKS: bot.pop(k, None)
                changed = True
            if bot.get('provider') == AUTO: auto_fix_old(store, bot); changed = True
        if tell: held_told(store, held, '原本用自動選擇的 Bot 改成固定模型')
        if changed: store.save()
