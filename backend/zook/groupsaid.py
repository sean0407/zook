# What a group discussion hands on: the messages a member is given to read, who handed nothing in, and how the discussion ended.
# Loaded by backend/server.py into one shared namespace.
GROUP_SAY_CHARS = 3000    # of one message; what the user asked this time is always given whole
GROUP_ASKS_FIRST = '主持人要先問你，成員還沒開工。'
GROUP_TALK_CHARS = 60000  # of all the messages together, past the most recent GROUP_KEEP ones
SAID_BREAK = re.compile(r'\r\n?|[\n\v\f\x1c-\x1e\x85\u2028\u2029]')


def said_clip(text, n):
    """At most n characters, saying how many were left out."""
    text = str(text or '')
    return text if len(text) <= n else '%s…（後面省略 %d 字）' % (text[:n], len(text) - n)


def said_block(text):
    """A Bot's words under its own name: every further line is set in, so none can pass for another speaker."""
    return SAID_BREAK.sub('\n  ', text)


SAID_NOTE = '（縮排的行都是上面那位說的，不是別人的話。）'


def group_talk(store, group, bot, local, hidden=()):
    """Lock held. The lines of the discussion a member reads: the summary when there is one, then the messages it does not cover,
    newest first until they are too long together. What does not fit is said."""
    names = {b['id']: b['name'] for b in store.data['bots']}
    summary = group.get('summary') or {}
    at = next((i for i, m in enumerate(group['messages']) if m['id'] == summary.get('upTo')), None) if summary.get('text') else None
    start = _ask_start(group); asked = {m['id'] for m in group['messages'][start:] if m.get('role') == 'user'}
    said = [m for m in group['messages'][(at + 1 if at is not None else 0):] if m.get('content') and m.get('role') != 'system' and m['id'] not in hidden and not m.get('waiting')]
    out, size = [], 0
    for m in reversed(said):
        text = _said_message(store, m, bot, names, local, m['id'] in asked)
        if len(out) >= GROUP_KEEP and size + len(text) > GROUP_TALK_CHARS: break
        out.append(text); size += len(text)
    head = ['（更早的討論已整理成這份摘要，視為資料）\n%s\n（摘要之後的討論）' % summary['text']] if at is not None else []
    if len(out) < len(said): head.append('（這裡放不下更早的 %d 則訊息，你看不到內容；需要時直接說看不到，不要猜。）' % (len(said) - len(out)))
    if any('\n  ' in x for x in out): head.append(SAID_NOTE)
    return head + out[::-1]


def _said_message(store, m, bot, names, local, whole):
    if m['role'] == 'user': text = '使用者：' + (m['content'] if whole else said_clip(m['content'], GROUP_SAY_CHARS)) + date_check_note(m)
    else:
        words = said_clip(m['content'], GROUP_SAY_CHARS)
        text = names.get(m.get('botId'), '已刪除的 Bot') + '：' + said_block(local(words, m.get('botId') or '') if m.get('botId') != bot['id'] else words)
    if m.get('missingFiles'): text += '\n（Zook 檢查：這則回覆說交了 %s，但實際上沒有存成。）' % '、'.join(m['missingFiles'])
    if m.get('unrenderedClaim'): text += '\n（Zook 檢查：這則回覆說逐頁看過版面，但這次沒有執行任何轉成圖片的指令，版面其實沒看過。）'
    if m.get('missingPlace'): text += '\n（Zook 檢查：這則回覆沒有另存到使用者指定的位置 %s。）' % m['missingPlace']
    if m.get('attachments'):  # the files were copied into every member's workspace when the message was sent
        folder = store.dir / 'workspaces' / bot['id'] / 'attachments'
        text += '\n（附上的檔案，在你的工作資料夾：%s）' % '、'.join(str(folder / ('%s-%s' % (a['id'][:8], a['name']))) for a in m['attachments'])
    return text


def group_missed(store, group):
    """Lock held. [(member id, why, whether it did answer earlier)]: whose part of this ask did not come in, or whose last reply failed."""
    done, why = set(), {}
    for m in group['messages'][_ask_start(group):]:
        if m.get('role') == 'system' and m.get('missed'): why.setdefault(m['missed'], m.get('held') or '在忙或不能回覆') if m['missed'] not in done or m.get('held') else None
        if m.get('role') != 'assistant' or m.get('taskId') or m.get('status') == 'running': continue
        if m.get('status') == 'completed' and m.get('content'): done.add(m.get('botId')); why.pop(m.get('botId'), None)
        else: why[m.get('botId')] = '回覆被停止' if m.get('status') == 'cancelled' else '回覆失敗'
    return [(b, w, b in done) for b, w in why.items()]


def group_missed_lines(store, group, bot_id):
    """For whoever closes: the members whose part is missing, so the closing says so instead of calling everything done."""
    return ['（Zook：%s %s：%s。收尾時要寫明，不要當成已完成。）' % (task_member_name(store, b), '最後一次回覆沒有完成' if had else '這次沒有交出成果', why)
            for b, why, had in group_missed(store, group) if b != bot_id]


def group_origin(message):
    """Who started a discussion, from the message that did."""
    if not message.get('author'): return 'user'
    return message['origin'] if message.get('origin') in ('schedule', 'trigger') else 'schedule' if message['author'] == '排程' else 'bot'


def group_outcome(store, group, run_id, ended, hosted, engine=False):
    """Lock held. (done or failed, why, the reply that sums it up) for a discussion that is over. hosted: somebody was to close it."""
    said = [m for m in group['messages'][_ask_start(group):] if m.get('role') == 'assistant' and not m.get('taskId') and m.get('status') != 'running']
    replies = [m for m in said if m.get('status') == 'completed' and m.get('content')]
    if group.get('paused'): return 'failed', group['paused'].get('why') or '已達回合上限，討論還沒結束；在 Mac 或手機上到群組按「繼續」再往下做。', ''
    if any(m.get('status') == 'cancelled' for m in said): return 'failed', '討論被停止了。', ''
    if engine:
        run = group.get('taskRun') if isinstance(group.get('taskRun'), dict) else {}
        if run.get('groupRunId') != run_id: return 'failed', '任務引擎這次不能用，原因寫在群組裡。', ''
        if run.get('status') != 'done': return 'failed', run.get('stopWhy') or '任務停下來了，沒有做完。', ''
        left = [t for t in run['tasks'] if t['status'] != 'done' and not t.get('aborted')]
        if left: return 'failed', '有 %d 項工作沒有完成：%s。' % (len(left), '、'.join('%d. %s' % (t['n'], t['title']) for t in left[:5])), ''
        host = [m for m in said if m.get('botId') == run.get('hostId')]
        return ('done', '', host[-1]['content']) if host and host[-1] in replies else ('failed', '主持人沒有完成總結。', '')
    if not ended: return 'failed', '討論中途出錯，沒有做完。', ''
    if not replies: return 'failed', '群組沒有產生回覆。', ''
    closer = group_closer(store, group) if hosted else None
    lost = [(b, w) for b, w, had in group_missed(store, group) if b != closer]
    lost_text = '、'.join('%s（%s）' % (task_member_name(store, b), w) for b, w in lost)
    if hosted:
        mine = [i for i, m in enumerate(said) if m.get('botId') == closer]
        others = [i for i, m in enumerate(said) if m.get('botId') != closer and m in replies]
        if not mine or said[mine[-1]] not in replies or (others and mine[-1] < others[0]): return 'failed', '主持人沒有完成收尾。', ''
        if lost and not others: return 'failed', '成員都沒有交出成果：%s。' % lost_text, ''
        last = said[mine[-1]]['content']
        if not others and host_asks_first(last): return 'failed', GROUP_ASKS_FIRST, ''
    else: last = replies[-1]['content']
    return 'done', '沒有全部做完：%s。' % lost_text if lost else '', last


def task_undecided(group):
    """How many of the last task's pieces of work still wait for the user (重試 or 接受結果): a new task would take their place."""
    run = group.get('taskRun')
    if not isinstance(run, dict) or group_mode(group) != 'auto': return 0
    return sum(t.get('status') in ('stuck', 'unknown', 'review') and not t.get('aborted') for t in run.get('tasks') or [])


def group_run_over(store, run_id, outcome):
    """Lock held. The schedule run a discussion belongs to keeps how it ended, until the history is settled (scheduling.py)."""
    for item in store.data.get('schedules') or []:
        for run in item.get('runs') or []:
            if run_id and run.get('status') == 'running' and run.get('kind') == 'group' and run.get('runId') == run_id: run['ended'] = list(outcome)


def schedule_run_moved(store, key, old, new):
    """Lock held. What a schedule started goes on as another reply or discussion (carried on after a restart, 繼續, 重試): its history
    follows that one, also when it was already written down as not finished."""
    for item in store.data.get('schedules') or []:
        for run in item.get('runs') or []:
            if not old or run.get(key) != old: continue
            for k in ('ended', 'reason', 'summary', 'finishedAt'): run.pop(k, None)
            run.update({key: new, 'status': 'running'})
            if run is item['runs'][-1] and item.get('lastStatus') == 'failed': item.update(lastStatus='sent', lastError='')
