# A card that outlives its reply (#404): zook_update_bot. A CLI does not wait long for an answer (Codex ends its reply within
# minutes), so the Bot is told the card is up and ends its reply; when the user presses 允許, Zook itself makes the change.
# Loaded by backend/server.py into one shared namespace, after teams.py.
KEPT_PER_BOT = 5


def kept_call(job, approval, status, **more):
    for call in job.get('toolCalls') or []:
        if call.get('id') == approval.get('toolCallId'): call.update(status=status, **more)


def kept_forget(store, bot_id='', chat_id='', group_id=''):
    """Lock held. A conversation, a Bot or a group is deleted: its cards go with it."""
    for job in store.data['jobs']:
        if group_id and job.get('groupId') != group_id or bot_id and job.get('botId') != bot_id: continue
        if chat_id and (job.get('groupId') or job.get('chatId') != chat_id): continue
        for a in open_approvals(job):
            if a.get('kept'): a['status'] = 'expired'; kept_call(job, a, 'denied')


def kept_more(approval):
    """The new persona and instructions in full, for the phone, whose card has no details to open."""
    out = ''
    for x in (approval.get('arguments') or {}).get('bots') or [] if approval.get('kept') else []:
        for key, word in (('persona', '新的人格'), ('instructions', '新的工作指示')):
            if str(x.get(key) or '').strip(): out += '\n\n「%s」%s：\n%s' % (x.get('bot_name') or '', word, visible(x[key]))
    text = approval.get('text') or ''
    if not text and approval.get('category') not in ('', None, 'internal') or '請看詳細內容' in text or '以及另外' in text: out += phone_details(approval.get('arguments'))
    return out


DETAIL_NAMES = dict(to='收件人', cc='副本', bcc='密件副本', attendees='與會者', subject='主旨', body='內文', text='文字', message='訊息', content='內容', title='標題', name='名稱',
                    description='說明', channel='頻道', url='網址', path='檔案', argv='執行', time='時間', date='日期')
MAC_HAS_ALL = '…（完整內容請在 Mac 看）'


def phone_details(arguments, most=12, limit=300):
    """What a card would do with what, a line for each: the phone has no details to open. The secrets are already taken out (runtime.py)."""
    def words(v, depth=0):
        if isinstance(v, dict): return '，'.join('%s：%s' % (named(k), words(x, depth + 1)) for k, x in v.items()) if depth < 4 else MAC_HAS_ALL
        if isinstance(v, list): return '、'.join(words(x, depth + 1) for x in v) if depth < 4 else MAC_HAS_ALL
        return '' if v is None else {True: '是', False: '否'}[v] if isinstance(v, bool) else str(v)
    named = lambda k: DETAIL_NAMES.get(str(k).lower()) or re.sub(r'[_-]+', ' ', str(k))[:40]
    rows = [(named(k), visible(words(v))) for k, v in (arguments if isinstance(arguments, dict) else {}).items() if k not in ('skill_id', 'schedule_id') and v not in (None, '', [], {})]
    lines = ['%s：%s' % (k, v if len(v) <= limit else v[:limit] + MAC_HAS_ALL) for k, v in rows[:most]]
    if len(rows) > most: lines.append('還有 %d 項%s' % (len(rows) - most, MAC_HAS_ALL))
    return ''.join('\n' + x for x in lines)


def visible(text):
    """Text with each character that cannot be seen (one that turns the direction of the words, a zero-width one) said in its place, so
    a card reads as what is really done. Line breaks, tabs and the joiner inside an emoji are ordinary."""
    ordinary = lambda i, c: c in '\n\r\t' or unicodedata.category(c) not in ('Cc', 'Cf') or c == '\u200d' and i and (text[i - 1] == '\ufe0f' or unicodedata.category(text[i - 1]) in ('So', 'Sk'))
    return ''.join(c if ordinary(i, c) else '〔看不見的字元〕' for i, c in enumerate(text))


def mark_hidden(approval):
    """An approval's words and details as shown, with such characters said. What is run is kept elsewhere, unchanged."""
    def shown(v): return visible(v) if isinstance(v, str) else [shown(x) for x in v] if isinstance(v, list) else {visible(str(k)): shown(x) for k, x in v.items()} if isinstance(v, dict) else v
    for key in ('text', 'label', 'sourceLabel', 'arguments'):
        if key in approval: approval[key] = shown(approval[key])


def open_approvals(job):
    """The cards still waiting for the user: a running reply's, and those that outlive their reply."""
    return [a for a in job.get('approvals') or [] if isinstance(a, dict) and a.get('status') == 'pending' and (job.get('status') == 'running' or a.get('kept') and job.get('status') != 'cancelled')]


def keep_card(app, job, approval, args):
    """Lock held. Puts the card up and returns 'later', or RuntimeError when it could not be done as the card would say."""
    store, items = app.store, approval['arguments']
    if items != args: raise RuntimeError('內容含有像是金鑰或密碼的文字，或太長，卡片無法完整顯示。這次沒有修改。')
    try: plans = update_bots_plan(store, args)
    except RuntimeError as exc: raise RuntimeError('%s（這次沒有修改，也沒有請使用者核准）' % exc)
    waiting = [a for j in store.data['jobs'] if j.get('botId') == job['botId'] for a in open_approvals(j) if a.get('kept')]
    if any(a['arguments'] == args and a.get('groupId') == job.get('groupId') and a.get('chatId') == job.get('chatId') for a in waiting):  # asked again: the same card
        kept_call(job, approval, 'completed'); return 'later'
    if len(waiting) >= KEPT_PER_BOT: raise RuntimeError('已經有 %d 張核准卡在等使用者，先請他決定。' % len(waiting))
    approval.update(kept=True, botIds=[t['id'] for t, _, _ in plans], was=kept_was(plans), chatId=job.get('chatId'), groupId=job.get('groupId'))
    job.setdefault('approvals', []).append(approval)
    return 'later'


def kept_was(plans):
    """What the card would replace, as it was when the card went up."""
    return [{k: t.get(k) for k in sorted(set(change) | {'name', 'provider', 'model', 'account'})} for t, _, change in plans]


def kept_tell(store, job, text):
    """Lock held. What came of it, in the conversation the card was in."""
    line = dict(id=ID(), content=text, createdAt=NOW())
    if job.get('groupId'):
        group = store.find('groups', job['groupId'])
        if group: group['messages'].append(dict(line, role='system'))
        return
    bot = store.find('bots', job['botId'])
    if not bot: return
    try: chat_messages(bot, job.get('chatId')).append(dict(line, role='assistant', status='completed'))
    except ValueError: pass  # the conversation was deleted


def kept_decide(app, job, approval, approve):
    """Lock held. The user pressed 允許 or 不要: the change is made here, all of it or none. Returns why nothing was changed, or ''."""
    store, problem = app.store, ''
    if approve:
        asker = store.find('bots', job['botId'])
        try:
            if not asker or not asker.get('isAdmin'): raise RuntimeError('提出的 Bot 已不是管理員。')
            if kept_was(update_bots_plan(store, approval['arguments'])) != approval.get('was') or update_bot_card(store, approval['arguments'], approval['arguments']) != approval.get('text'): raise RuntimeError('Bot 的設定在這張卡片之後變了，和卡片上寫的不一樣。')
            approval['status'] = 'approved'; kept_call(job, approval, 'completed')  # saved together with the change: a crash right after never leaves the card up
            done = update_bots_apply(store, approval['arguments'], approval.get('botIds'), asker['name'])
        except (RuntimeError, OSError) as exc: problem = str(exc) if isinstance(exc, RuntimeError) else '存檔失敗。'
        if problem: kept_tell(store, job, '沒有修改任何 Bot：%s請再交代一次。' % (problem if problem.endswith('。') else problem + '。'))
        else: kept_tell(store, job, '已照你核准的卡片修改 %d 個 Bot：%s。' % (len(done), '、'.join(x['bot'] for x in done)))
    approval['status'] = 'expired' if problem else 'approved' if approve else 'denied'
    kept_call(job, approval, 'error' if problem else 'completed' if approve else 'denied', **({'error': problem} if problem else {}))
    return problem


def update_bots_apply(store, args, ids, by):
    """Makes the changes of zook_update_bot, every Bot or none. ids: the Bots the card named; a Bot made later under that name is not it."""
    with store.lock:
        plans = update_bots_plan(store, args)
        if ids is not None and [t['id'] for t, _, _ in plans] != ids: raise RuntimeError('有 Bot 在等你核准時換成了另一個同名的 Bot，這次都沒有修改。')
        before = [copy.deepcopy(t) for t, _, _ in plans]
        for t, after, _ in plans: t.clear(); t.update(after)
        try: store.save()
        except Exception:
            for (t, _, _), old in zip(plans, before): t.clear(); t.update(old)
            raise
        held = [a['name'] for (_, a, _), old in zip(plans, before) if a.get('localLimit') and not old.get('localLimit')]
        if held: held_tell(store, held, '管理員 Bot「%s」換了這個 Bot 的模型' % by)
    def shown(after, k): return (find_account(after.get('account')) or {}).get('name') or '預設帳號' if k == 'account' else '已更新' if k in ('persona', 'instructions') else after.get(k) or '預設'
    return [dict(bot=a['name'], applied=dict({k: shown(a, k) for k in change}, **({'access': HELD_WORDS} if a['name'] in held else {}))) for _, a, change in plans]


def keep_whole_mac(before, after, change):
    """#405: a Bot the user lets 管理員 move to another model (the card was approved, on the Mac or the phone) keeps the whole Mac it
    had, never more: one Zook held in, or one kept to less than the whole Mac, stays as local_choice(local=False) left it."""
    if 'provider' not in change or before.get('localLimit') or not after.get('localLimit') or bot_scope(before)[0] != 'full': return
    for k in ('access', 'accessFolder', 'permissionMode'): after.pop(k, None); after.update({k: before[k]} if k in before else {})
    after.pop('localLimit', None); set_gate_full(after)


def release_held(store, ids):
    """Lock held. #405 「恢復整台 Mac」 in this Mac's window: the held Bots the confirmation listed (ids) get back the whole Mac, as
    choosing 「整台 Mac」 in its 編輯 Bot does (local_choice); one held in after that is not. 管理員 and local scripts are not given
    back. Returns the names."""
    names, body, ids = [], {'access': 'full', 'accessFolder': ''}, {str(i) for i in ids}
    for bot in store.data['bots']:
        if not bot.get('localLimit') or str(bot.get('id')) not in ids: continue
        after = copy.deepcopy(bot); update(after, body, 'bot'); local_choice(bot, after, body, local=True)
        if after.get('localLimit'): continue
        bot.clear(); bot.update(after); names.append(bot['name'])
    return names
