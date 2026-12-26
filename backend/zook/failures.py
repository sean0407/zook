# What a failure means for the rest of Zook, next to the words in errors.py: the code a CLI gave for it, which of several failed models
# the user is told about, whether the messages in line should wait, and taking back a message that could not be saved.
# Loaded by backend/server.py into one shared namespace.
#
# A code is compared whole, and read only from the events a CLI writes about its own failure: never from the reply or from what a tool
# printed. A code not listed here says nothing, and the CLI's words decide as before (classify_error).
ERROR_CODES = {
    'authentication_failed': 'auth', 'authentication_error': 'auth', 'invalid_api_key': 'auth', 'token_expired': 'auth', 'unauthorized': 'auth', '401': 'auth',
    'permission_error': 'denied', '403': 'denied',
    'billing_error': 'quota', 'insufficient_quota': 'quota', 'usage_limit_reached': 'quota', 'usage_limit_exceeded': 'quota', 'usagelimitexceeded': 'quota',
    'rate_limit': 'rate', 'rate_limit_error': 'rate', 'rate_limit_exceeded': 'rate', '429': 'rate',
    'overloaded_error': 'busy', 'server_overloaded': 'busy', 'serveroverloaded': 'busy', '503': 'busy', '529': 'busy',
    'context_length_exceeded': 'context', 'contextwindowexceeded': 'context',
    'model_not_found': 'model'}
CODE_FIELDS = ('code', 'type', 'codexErrorInfo', 'error', 'status', 'api_error_status')


def reported_kind(kind, output, words):
    """The kind of failure in the codes this CLI gave, or ''. words: what it said, for the one code that is not enough by itself."""
    if kind not in PLAN_KINDS: return ''  # its output is the reply itself
    found, refused = '', False
    def look(d, depth=0):
        for key in CODE_FIELDS:
            value = d.get(key)
            if isinstance(value, dict) and key == 'error' and depth < 3: yield from look(value, depth + 1)
            elif isinstance(value, (str, int)) and str(value).lower() in ERROR_CODES: yield ERROR_CODES[str(value).lower()]
        text = d.get('message')
        if isinstance(text, str) and text.lstrip().startswith('{') and depth < 3:  # Codex passes the service's own answer on as text
            try: inner = whole_json(text)
            except ValueError: return
            if isinstance(inner, dict): yield from look(inner, depth + 1)
    for line in output.splitlines():
        if not line.lstrip().startswith('{'): continue
        try: d = whole_json(line.strip())
        except ValueError: continue
        if not isinstance(d, dict): continue
        if d.get('type') == 'rate_limit_event' and isinstance(d.get('rate_limit_info'), dict): refused = d['rate_limit_info'].get('status') == 'rejected'
        if d.get('type') in ('error', 'turn.failed', 'assistant') or d.get('type') == 'result' and d.get('is_error'): found = next(look(d), found if d['type'] == 'result' else '')  # a result only adds to what came before it
    # Claude has one code for too many requests and for a used-up plan: its own limit event, then its words, tell them apart.
    if found == 'rate' and (refused or classify_error(words) == 'quota'): return 'quota'
    return found or ('quota' if refused and classify_error(words) == 'unknown' else '')


# Every fixed reason a try can end with (fallback_why, run_problem, the checks before a try) as the kind its card shows.
FAILURE_OF_REASON = dict({ERROR_REASONS[k]: v for k, v in FAILURE_OF_KIND.items()}, **{
    '尚未安裝': 'install', '用量預算已用完': 'quota', '回應逾時': 'timeout', '找不到 API 金鑰': 'auth', '最近沒能確認是訂閱帳號': 'auth', '還沒確認是訂閱帳號': 'auth',
    'API 計費的帳號不會自動換上': 'model', '帳號已移除': 'model'})


def failed_before(store, bot, job, tries):
    """Lock held. Kept on the job while its last model runs: what was wrong with each one before it. tries: (CLI, model, account, reason),
    the Bot's own model first. Only fixed reasons, never what a CLI said."""
    job.pop('failedBefore', None); job.pop('quotaResetAt', None)  # each try notes its own time
    if not tries: return
    account = lambda p, a: a if a is not None else (bot_account(bot, p) or {}).get('id', '')
    p, m, a, why = tries[0]; a = account(p, a)
    job['failedBefore'] = dict(text='；'.join('%s %s' % (auto_choice_name(x[0], account(x[0], x[2])), x[3]) for x in tries) + '。', kind=FAILURE_OF_REASON.get(why, ''),
                               card=p + ('::' + a if a else ''), resetAt=quota_reset_at(store, p, a, m))


def failed_after(job, message):
    """Lock held. The error of a reply no model could give: what was wrong with each, then the last one's own sentence. The card is about
    the last one when it said something definite, else about the Bot's own model, which is what the user has to put right."""
    before = job.pop('failedBefore', None)
    if not before: return message
    own = failure_info(dict(status='failed', error=message, errorKind=job.get('errorKind')))['kind']
    if own == 'other' and before['kind']:
        job.update(failureKind=before['kind'], failureCard=before['card'])
        if before['kind'] == 'quota': job['quotaResetAt'] = before['resetAt']
    else: job['failureKind'] = own
    return before['text'] + message


def refused_try(store, bot, first, why, provider, account, problem):
    """Lock held. error and failureKind of a reply whose last model must not run (run_problem)."""
    if (provider, account) != (first[0], first[2]):
        mine = first[2] if first[2] is not None else (bot_account(bot, first[0]) or {}).get('id', '')
        return dict(error=backup_skip_error(store, bot, first, why, provider, account, problem), failureKind=FAILURE_OF_REASON.get(why, ''), failureCard=first[0] + ('::' + mine if mine else ''))
    if not find_cli(provider): return dict(error='找不到所選 CLI，請先安裝並登入。', failureKind='install')
    return dict(error='自動配的 %s 現在不能用（%s）。Zook 只用訂閱額度，請到「各模型使用量」確認，或在編輯 Bot 換模型。' % (auto_choice_name(provider, (bot_account(bot, provider) or {}).get('id', '')), problem),
                failureKind=FAILURE_OF_REASON.get(problem, ''))


def queue_waits(store, job):
    """Lock held. The reply that just ended failed for a sign-in or a used-up limit, and the next message in line belongs to the same
    conversation: it would fail the same way, so the line stays until the user answers again or sends something new."""
    if not job or job.get('groupId'): return False
    line = (store.find('bots', job.get('botId')) or {}).get('queue') or []
    return bool(line) and line[0].get('chatId') == job.get('chatId') and (failure_info(job) or {}).get('kind') in ('auth', 'quota')


def queue_note(store, bot):
    """Lock held. What the phone says under a message in line."""
    last = next((j for j in reversed(store.data['jobs']) if j.get('botId') == bot['id'] and j.get('chatId') == bot.get('chatId') and not j.get('groupId')), None)
    return '排隊中，上一則重試成功後就會送出' if queue_waits(store, last) else '排隊中，Bot 回覆完就會送出'


def failure_for_phone(message_id):
    """Lock held. Why this reply failed and what to do, for the phone; '' when its record is gone."""
    job = next((j for j in _active['data'].get('jobs') or [] if j.get('messageId') == message_id and j.get('status') == 'failed'), None)
    if not job or not job.get('error'): return ''
    return '%s\n\n下一步（在 Mac 上）：%s' % (job['error'], failure_info(job)['next'])


NOT_SAVED_REPLY = '存不進這台 Mac，這則回覆已停止。請確認磁碟還有空間，再試一次。'


def cut_words(exc):
    """What a reply that an OSError ended says: that it could not be saved only when that is what happened (Store.save marks it)."""
    return NOT_SAVED_REPLY if getattr(exc, 'unsaved', False) else '無法啟動 CLI。'


class NotSaved(OSError):
    """A message that could not be written to the disk: nothing of it is kept, so it can simply be sent again."""


def save_or_undo(app, bot, chat_id, place):
    """Lock held, before a message is put in its conversation. The save to call once it is, with its job: when that fails, the message,
    its reply and its job are taken back (nobody would ever answer them) and NotSaved is raised."""
    store, messages = app.store, chat_messages(bot, chat_id)
    count, chat = len(messages), next(c for c in bot['chats'] if c['id'] == chat_id)
    kept, reply = {k: v for k, v in chat.items() if k != 'messages'}, dict(place[2]) if place else None
    def save(job):
        try: store.save()
        except OSError as exc:
            if place: place[2].clear(); place[2].update(reply)
            else: del messages[count:]
            for key in [k for k in chat if k != 'messages']: del chat[key]
            chat.update(kept); store.data['jobs'].remove(job)
            for name in ('prompt_builders', 'brief_prompts', 'short_prompts', 'latest_asks'): app.__dict__.get(name, {}).pop(job['id'], None)
            raise NotSaved('存不進這台 Mac，這則沒有送出。請確認磁碟還有空間，再傳一次。') from exc
    return save


def quota_forget(store, key):
    """Another account may be signed in from now on: the limits read for the one before say nothing about it."""
    with store.lock:
        if (store.data.get('quota') or {}).pop(key, None) is None: return
        try: store.save()
        except OSError: pass  # gone from memory; the next save writes it
