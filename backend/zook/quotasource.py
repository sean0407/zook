# One source for what is left of an account's limits (#323). The usage page cards, the sidebar and Bot detail rings, the Bot form's
# 已用完／快用完 line and the models a reply tries all read it here, so they never say different things. A figure Zook cannot trust
# is 無法確定 ('unknown'), never a number: one without a reset time read long ago, or one that says used up while the account went on
# answering. Also a reply's backups (the user's own list, #358) and the report of 偵測使用量 (#321 #207).
# Loaded by backend/server.py into one shared namespace.
QUOTA_NO_RESET_FRESH = 5 * 3600  # a figure without a reset time (Grok) counts this long after it was read, as _window_open has it
QUOTA_DOUBT_AFTER_REPLY = 3600  # such a figure saying used up while the account answered within this long is not trusted
BACKUP_CLAUDE_MODEL = 'sonnet'  # #425: a Claude backup with no model chosen (the user's choice; its own default costs far more)
QUOTA_SAME_REPLY = 120  # a reply ending this soon after a reading is the one that brought it (a CLI reports its limits with the reply)


def _quota_time(value):
    """Seconds since the epoch from an ISO time or a number (seconds or milliseconds), or None."""
    if isinstance(value, (int, float)) and not isinstance(value, bool): return value / 1000 if value > 1e12 else float(value)
    try: return datetime.datetime.fromisoformat(str(value).replace('Z', '+00:00')).timestamp()
    except (ValueError, TypeError): return None


def quota_last_answer(store, provider, account_id=''):
    """Lock held. When this account ('' is the CLI's own sign-in) last finished a reply in Zook, or None."""
    last = None
    for job in store.data['jobs']:
        if job.get('status') != 'completed': continue
        ran, u = job.get('ran'), job.get('usage') if isinstance(job.get('usage'), dict) else {}
        p, a = (ran[0], ran[2] or '') if isinstance(ran, list) and len(ran) > 2 else (u.get('provider'), u.get('account') or '')
        if a:
            known = find_account(a)
            if not known: continue  # an account removed since: its replies say nothing about any other sign-in
            if known.get('provider') != p: a = ''  # a backup of another CLI ran on that CLI's own sign-in, not on the Bot's account
        if p != provider or a != account_id: continue
        at = _quota_time(job.get('finishedAt'))
        if at and (last is None or at > last): last = at
    return last


def _quota_clock(at): return datetime.datetime.fromtimestamp(at).strftime('%H:%M')


def model_windows(provider, windows, model=''):
    """The limits that count for this model: Claude has a weekly one each for Opus and Sonnet. All of them when the model is not known."""
    family = re.search(r'(?<![a-z])(opus|sonnet|haiku)(?![a-z])', str(model or '').lower()) if provider == 'claude' else None
    other = [x for x in ('（Opus）', '（Sonnet）') if family and family.group(1) not in x.lower()]
    return [w for w in windows or [] if not (isinstance(w, dict) and any(x in str(w.get('label') or '') for x in other))]


def quota_view(store, provider, account_id='', now=None, model=''):
    """Lock held. What is left of one account's limits, the one reading every screen and every reply goes by.
    level: 'ok', 'low' (under 20%), 'out' (cannot be used now), 'unknown' (無法確定: note says why) or '' (no figures).
    windows: each limit with left in percent (None when not known), as the cards draw them. model: only the limits it is held to."""
    snap = (store.data.get('quota') or {}).get(provider + '@' + account_id if account_id else provider)
    snap = snap if isinstance(snap, dict) else {}
    now = time.time() if now is None else now
    read, limit_now, stale, rows = _quota_time(snap.get('updatedAt')), limit_reached_now(snap), False, []
    for w in model_windows(provider, snap.get('windows'), model):
        used = w.get('usedPercent') if isinstance(w, dict) else None
        if not isinstance(used, (int, float)) or isinstance(used, bool): continue
        left = round(max(0.0, min(100.0, 100 - used)), 1)
        if w.get('resetsAt') not in (None, ''):
            if not _window_open(w, snap, now): left = 100.0  # reset since it was read
        elif read is None or now - read > QUOTA_NO_RESET_FRESH: left = None; stale = True  # no reset time, read long ago
        rows.append(dict(label=str(w.get('label') or ''), left=left, resetsAt=w.get('resetsAt')))
    empty = [r for r in rows if r['left'] is not None and r['left'] <= 0]
    if limit_now and not empty: rows = [dict(r, left=0.0 if r['left'] is not None else None) for r in rows]  # the CLI just said it is reached: no bar says otherwise (#184②), unless one that is used up explains it: then the others keep what they have
    known = [r for r in rows if r['left'] is not None]
    view = dict(level='', note='', windows=rows, left=min(r['left'] for r in known) if known else None, limitNow=limit_now, limitCode=str(snap.get('limitReached') or '') if limit_now else '',
                outGroup='', outReset=None, readAt=snap.get('updatedAt'))
    if limit_now or empty:
        view.update(level='out', outGroup=empty[0]['label'].split(' · ')[0] if empty and ' · ' in empty[0]['label'] else '')
        times = [r['resetsAt'] for r in empty]
        view['outReset'] = max(times, key=_quota_time) if times and all(_quota_time(t) for t in times) else None
        last = quota_last_answer(store, provider, account_id)
        unsure = bool(empty) and snap.get('source') != 'reply' and any(r['resetsAt'] in (None, '') for r in empty) and now - last < QUOTA_DOUBT_AFTER_REPLY if last else False
        if last and provider != 'antigravity' and (read is None or last > read + QUOTA_SAME_REPLY or unsure):  # Antigravity: a reply proves only the group it ran on
            view.update(level='unknown', left=None, note='顯示已用完，但 %s 仍正常回覆，額度無法確定' % _quota_clock(last))
    elif known: view['level'] = 'low' if view['left'] < 20 else 'ok'
    elif stale: view.update(level='unknown', note='上次讀到額度已超過 5 小時，這家沒有說何時重置，額度無法確定')
    return view


def quota_exhausted(store, key, model=''):
    """True when the account ('codex' or 'codex@<id>') cannot be used now: the CLI said so lately, or a limit is used up and has not reset."""
    provider, _, account = str(key).partition('@')
    if provider == 'antigravity': return False  # its limits are per model group; a used-up group simply fails over
    return quota_view(store, provider, account, model=model)['level'] == 'out'


def quota_left(store, provider, account_id=''):
    """Percent left in the tightest limit; 0 when used up, 50 when nothing is known (or 無法確定)."""
    view = quota_view(store, provider, account_id)
    return 0 if view['level'] == 'out' else 50 if view['left'] is None or view['level'] == 'unknown' else view['left']


def provider_chain(store, bot, provider, model):
    """Models to try for one reply: the Bot's own model, then its backup list as the user set it (its own, or the one in 設定), other
    CLIs only, in that order. Never another account of the same CLI (#358), never a model Zook picks (#359). Each backup runs on the
    model chosen for it (fallbackModels, #425); none chosen: Sonnet for Claude (always, the user's choice), else the default model
    when it is the default CLI."""
    settings = store.data['settings']
    mine = isinstance(bot.get('fallbacks'), list)
    order = [p for p in (bot['fallbacks'] if mine else settings.get('fallbacks') or []) if isinstance(p, str)]  # an odd value left in old data is skipped, as before
    chosen = (bot if mine else settings).get('fallbackModels')
    chosen = chosen if isinstance(chosen, dict) else {}
    chain = [(provider, model)]
    for p in order:
        if p != provider and p not in [x[0] for x in chain] and P.spec(store.data, p):
            m = chosen.get(p) if isinstance(chosen.get(p), str) and clean_model(chosen.get(p)) else BACKUP_CLAUDE_MODEL if p == 'claude' else settings.get('model', '') if p == settings.get('provider', 'codex') else ''
            chain.append((p, m))
    return chain


def quota_attach_views(store, out):
    """Lock held. The quota answer gets each account's view and the last 偵測使用量 report."""
    for item in out['providers']:
        item['view'] = quota_view(store, item['id'])
        for a in item.get('profiles') or []: a['view'] = quota_view(store, item['id'], a['id'])
    out['lastDetect'] = store.data.get('usageDetectReport')
    return out


DETECT_MISSED = dict(claude='Claude 這次沒有帶回額度', grok='讀不到 Grok 畫面上的每週額度', codex='Codex 這次沒有回傳額度', antigravity='Antigravity 這次沒有回傳額度')


def detect_report(store, started, out):
    """Lock held. After 偵測使用量: how many accounts got a new reading, and each one that did not with why, kept for the page."""
    updated, failed = 0, []
    for item in out['providers']:
        for a in [None] + list(item.get('profiles') or []):
            who = a or item
            if who.get('status') != 'logged_in' or who.get('apiBilling') or who.get('noQuotaApi') or item['id'] not in DETECT_MISSED: continue
            if item['id'] == 'claude' and who.get('autoBilled'): continue  # not known to be a subscription: never asked (claude_probe_targets)
            name = provider_label(item['id']).split('（')[0] + '（' + (a['name'] if a else '預設') + '）'
            at = _quota_time((who.get('quota') or {}).get('updatedAt'))
            if at and at >= started - 1: updated += 1
            else: failed.append(dict(name=name, why=str(item.get('issue') or '').split('。')[0] if not a and item.get('issue') else DETECT_MISSED[item['id']]))
    report = dict(at=time.time(), updated=updated, failed=failed[:20])
    store.data['usageDetectReport'] = report; out['lastDetect'] = report
    return out


def quota_low(store, provider, account_id, under, model=''):
    """Lock held. Less than under% left in a limit by the shared reading, or the CLI said the limit is reached; 無法確定 is not low.
    Antigravity goes by its Gemini limits, the model Zook runs by default."""
    view = quota_view(store, provider, account_id, model=model)
    if view['level'] == 'unknown': return False
    if view['limitNow']: return True
    rows = [r for r in view['windows'] if r['left'] is not None]
    if provider == 'antigravity': rows = [r for r in rows if 'gemini' in r['label'].lower()] or rows
    return any(r['left'] < under for r in rows)


def run_problem(store, bot, provider, account):
    """Lock held. #132: why one try of a reply must not run now, or ''. The model of a Bot matched by 自動配 and every backup runs
    only on a sign-in checked lately (time and sign-in files, auto_billing_problem) to be a subscription; API billing or one not
    confirmed is skipped. Only the model the user chose for a Bot is not held to this. account None: that CLI's own sign-in, unless
    the Bot's account is one of it."""
    return auto_billing_problem(store, provider, account if account is not None else (bot_account(bot, provider) or {}).get('id', ''))


def backup_skip_error(store, bot, first, why, provider, account, problem):
    """Lock held. The reply's error when the last backup could not be used: what failed first, and why the backup was not used."""
    mine = first[2] if first[2] is not None else (bot_account(bot, first[0]) or {}).get('id', '')
    named = lambda p, a: auto_choice_name(p, a if a is not None else (bot_account(bot, p) or {}).get('id', ''))
    return '%s 沒有回覆（%s）；備用的 %s 沒有改用：%s。Zook 只用訂閱額度，不用 API 計費。' % (auto_choice_name(first[0], mine), why or '無法回覆', named(provider, account), problem)


def clean_fallback_models(owner):
    """#425: fallbackModels in settings or a Bot read back from a file (a backup put back, an old data file): each one a backup in
    the same list (fallbacks) with a model name Zook accepts (clean_model), at most 10; anything else is dropped."""
    if not isinstance(owner, dict) or 'fallbackModels' not in owner: return
    value, order = owner['fallbackModels'], owner.get('fallbacks') if isinstance(owner.get('fallbacks'), list) else []
    kept = dict(list((k, v) for k, v in value.items() if isinstance(k, str) and k in order and isinstance(v, str) and clean_model(v))[:10]) if isinstance(value, dict) else {}
    if kept: owner['fallbackModels'] = kept
    else: owner.pop('fallbackModels')


def backup_name(provider, account_id, model):
    """'Claude · sonnet': the backup and the model it runs on (#425), as 備用模型 and the reply's note say it."""
    return auto_choice_name(provider, account_id) + (' · ' + model if model else '')


def next_backup(store, bot):
    """Lock held. #132: the model a reply of this Bot would really try first when its own model cannot answer, by name ('' when none):
    the same chain, filters and order as _run_job (installed, not used up or over budget, a known subscription, nearly used-up ones
    last). A check that is only old counts, since the reply asks again first. Runs no CLI."""
    provider = bot.get('provider') or store.data['settings'].get('provider', 'codex')
    if provider == AUTO: return ''
    first = (provider, bot.get('model') or '', None, False)
    chain = [x for x in held_backups(bot, provider, [first] + [(x[0], x[1], None, False) for x in provider_chain(store, bot, provider, first[1])[1:]]) if x != first]
    status, kept = store.data.get('autoStatus') or {}, [first] + chain
    for p, m, a, check in [first] + chain:  # as _run_job: one that cannot be used is dropped, but the last one left is still tried
        own = None if a is not None else bot_account(bot, p)
        if (not find_cli(p) or quota_exhausted(store, p + '@' + (a or own['id']) if a or own else p, m) or budget_blocks(store, p)) and len(kept) > 1: kept.remove((p, m, a, check))
    rest = backups_with_room(store, bot, kept[1:] if kept[0] == first else kept)
    for p, m, a, check in rest:  # the first that passes the check right before it runs (run_problem); a check that is only old counts, as it is asked again then
        known = status.get(auto_billing_keys(store, bot, [(p, m, a, check)])[0]) or {}
        if known.get('signedIn') is True and known.get('billed') is False:
            return backup_name(p, a if a is not None else (bot_account(bot, p) or {}).get('id', ''), m)
    return ''


def bots_with_backup(store, bots):
    """Lock held. Copies of the Bots for the window, each with nextBackup (next_backup), so the page never works it out itself."""
    def safe(b):
        try: return next_backup(store, b)
        except Exception: return ''  # the window always loads, whatever is in an old Bot
    return [dict(b, nextBackup=safe(b)) for b in bots]
