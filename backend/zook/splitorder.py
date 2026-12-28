# 主持人分工, one after another: a member whose line in the host's plan says 「成員（等 甲）：要做的事」 starts once 甲 has handed in, and reads
# what 甲 made. Loaded by backend/server.py into one shared namespace, after checkorder.py.
#
# The work step is cut into batches run in turn; a batch is an ordinary work step (busy members, the turn limit, 繼續 as in any other)
# that also names whom each of its members waits for ('after'). A plan with no 「等」, or with one that cannot be followed (a name
# nobody has, members waiting for each other), runs as one step: everyone at the same time.
ORDER_WAIT = r'(?:需要?|必須|要|先|請)*等(?:待|候|到)?(?![等級级於于])\s*'
ORDER_NOTE = re.compile(r'[(（]\s*(?:[^()（）：:]{0,30}?[，,；;、\s])?' + ORDER_WAIT)  # 「（等 」, also after another remark: 「（Claude，等 」
ORDER_BODY = re.compile(r'(?:^\s*|(?P<paren>[(（])\s*|[，,。；;]\s*)' + ORDER_WAIT)  # the same words in what it is to do: 「成員：等 甲 完成後…」
ORDER_DONE = r'(?:交件|交稿|交出|交付|完成|完稿|定稿|做完|做好|做出|寫完|寫好|寫出|畫完|畫好|剪完|剪好|整理完|整理好|提供|產出)'
ORDER_TAIL = r'\s*(?:都|全部)?先?(?:%s(?:[^()（）：:、,，。；;]{0,12}?(?=之?[後后]|再))?|(?<=\s)%s[^()（）：:、,，。；;]{0,12}|的[^()（）：:、,，。；;]{0,12})?(?:成果)?(?:之?[後后])?(?:再(?:開始|做))?' % (ORDER_DONE, ORDER_DONE)
ORDER_END = re.compile(ORDER_TAIL + r'\s*[)）]')
ORDER_BODY_END = re.compile(r'\s*(?:都|全部)?先?(?:(?:%s|的)[^()（）：:、,，。；;]{0,12}?(?:之?[後后]|再)|%s(?=[)）\s,，。；;]|$)|的(?:成果|初稿|檔案)|(?=[)）\s,，。；;]|$))' % (ORDER_DONE, ORDER_DONE))
ORDER_IDIOM = re.compile(r'一[下會会等]|比例|[寬高距長量值效分差身邊角](?=[)）\s,，、的比線圖放縮])|同(?=於|[)）])')  # 等一下, 等比例: nobody is waited for
ORDER_OTHERS = re.compile(r'[^()（）,，。；;]{0,12}?(?:客戶|使用者|你|我|主管|回覆|確認|通知|核准|同意)')  # someone outside the group
ORDER_JOIN = re.compile(r'[\s、,，/／&＆+＋「」『』]+|以及|[和與与及跟]')
ORDER_PAREN = re.compile(r'\s*[(（][^()（）]*(?:[(（][^()（）]*[)）][^()（）]*)*[)）]')
ORDER_OWN = re.compile(r'[\s#>*【]*我負責的部分')  # the host's own share starts here: no plan any more


def _named_at(text, at, bots):
    """The member name that stands here, the longest one, or ''."""
    return max((b['name'] for b in bots if b.get('name') and text.startswith(b['name'], at)), key=len, default='')


def _waits_at(text, at, bots):
    """The names listed from here on, 「甲、乙」, and where the list ends."""
    names = []
    while True:
        if text.startswith('@', at): at += 1
        name = _named_at(text, at, bots)
        if len(name) < 3 and text.startswith('主持人', at): name = '主持人'  # not a member called 「主持」
        if name: names.append(name); at += len(name); continue
        join = ORDER_JOIN.match(text, at)
        if not join: return names, at
        at = join.end()


def _body_waits(body, bots):
    """Whom 「等 甲 完成後…」 in what a member is to do waits for; None when it says 等 but not whom."""
    found = []
    for hit in ORDER_BODY.finditer(body):
        names, end = _waits_at(body, hit.end(), bots)
        if names and ORDER_BODY_END.match(body, end): found += names; continue
        if ORDER_IDIOM.match(body, hit.end()) or not names and ORDER_OTHERS.match(body, hit.end()): continue
        if hit.group('paren') or names and not body[:hit.start()].strip() or re.match(r'[^()（）：:,，。；;]{1,20}?%s[^()（）：:,，。；;]{0,12}?[後后再]' % ORDER_DONE, body[hit.end():]): return None
    return found


def split_line(line, bots):
    """A plan's line 「成員名稱（等 甲、乙）：要做的事」 as (member, the names it waits for, the line without that note); the names are None
    when it says 等 but not whom. A heading 「### 成員名稱（等 甲）」 and 「成員名稱：等 甲 完成後…」 say it too. (None, [], line) for any other line."""
    text = line.replace('*', ''); at = re.match(r'[\s>#\-•・\d.、)）]*(?:【派工】)?\s*@?', text).end(); waits, plain = [], ''
    bot = next((b for b in sorted(bots, key=lambda b: -len(b.get('name') or '')) if b.get('name') and text.startswith(b['name'], at) and re.match(r'\s*[(（：:]', text[at + len(b['name']):])), None)
    if not bot: return None, [], line
    start = at = at + len(bot['name']); told = False
    while re.match(r'\s*[(（]', text[at:]):
        skip = len(text[at:]) - len(text[at:].lstrip()); note = ORDER_NOTE.match(text, at + skip)
        if note and not _named_at(text, note.end(), bots) and ORDER_IDIOM.match(text, note.end()): note = None
        if note:
            told = True; names, spot = _waits_at(text, note.end(), bots); end = names and ORDER_END.match(text, spot)
            if end: waits = waits + names if waits is not None else None; at = end.end(); continue
            waits = None  # 等, and then no member's name
        close = ORDER_PAREN.match(text, at)
        if not close: return None, [], line
        plain += '' if note else close.group(0); at = close.end()
    colon = re.match(r'\s*(?:[：:]|$)', text[at:])
    if not colon: return None, [], line
    more = _body_waits(text[at + colon.end():], bots)
    if not told and more == []: return None, [], line
    return bot, waits + more if waits is not None and more is not None else None, text[:start] + plain + text[at:] if told else line


def split_plain(said, bots):
    """The host's words without the 「（等 甲）」 notes, for what reads who does what; anything else stays as it is."""
    return '\n'.join(split_line(line, bots)[2] for line in str(said or '').split('\n'))


def split_order(said, bots, working, host, checkers=()):
    """({member id: [ids it waits for]}, whether the order asked for cannot be followed) from the host's plan. working: who makes
    the work this time. The host's own share is already done, and a member with nothing to do this time holds nobody."""
    after, names = {}, [b.get('name') for b in bots]
    for line in str(said or '').splitlines()[:200]:
        if ORDER_OWN.match(line): break
        bot, waits, _ = split_line(line, bots)
        if not bot or bot['id'] not in working: continue  # a 查核員 waits for everyone anyway
        if waits is None or any(names.count(n) > 1 for n in waits + [bot['name']]): return {}, True
        for other in [next((b['id'] for b in bots if b['name'] == n), host) for n in waits]:
            if other != host and other == bot['id']: return {}, True  # itself
            if other in checkers: continue  # it checks after everybody: that part is left out (split_in_order says so)
            if other in working and other not in after.setdefault(bot['id'], []): after[bot['id']].append(other)
    after = {k: v for k, v in after.items() if v}; left = dict(after)
    while left:  # members waiting for each other never get their turn
        free = [x for x in left if not any(y in left for y in left[x])]
        if not free: return {}, True
        for x in free: left.pop(x)
    return after, False


def split_batches(step, after):
    """The work step cut into one step per batch: each member right after the last one it waits for."""
    at = {}
    def batch(x):
        if x not in at: at[x] = max([batch(y) + 1 for y in after.get(x, [])] or [0])
        return at[x]
    for x in step['bots']: batch(x)
    return [dict(step, wave=n, bots=[x for x in step['bots'] if at[x] == n], after={x: after[x] for x in step['bots'] if at[x] == n and x in after}) for n in range(max(at.values()) + 1)]


def split_waited(said, bots, working):
    """{member id: whom it is to wait for} by the host's plan, for who works this time and for whom those wait."""
    found, makers = {}, list(working); lines = str(said or '').splitlines()[:200]
    lines = [split_line(x, bots) for x in lines[:next((i for i, x in enumerate(lines) if ORDER_OWN.match(x)), 200)]]
    for x in makers:
        names = [n for bot, waits, _ in lines if bot and bot['id'] == x for n in waits or []]
        found[x] = [b['id'] for b in bots if b['name'] in names]; makers += [y for y in found[x] if y not in makers]
    return found


def split_in_order(store, group_id, run_id, said, steps):
    """Once the host has handed out the work: its steps in the order the host asked for, or as they are. A 查核員 that Zook picked by
    itself (自動, 同家複查) and that somebody is to wait for makes its part first, then checks the others' as before. One the user
    named only checks: that part of the order is left out, and the discussion says which."""
    if not steps or steps[0]['role'] != 'split_work': return steps
    with store.lock:
        group = store.find('groups', group_id)
        if not group or group.get('runId') != run_id: return steps
        bots = [b for b in (store.find('bots', x) for x in group['botIds']) if b]; working, checkers = steps[0]['bots'], group_checkers(store, group)
        waits = split_waited(said, bots, working); waited = [x for x in checkers if any(x in v for v in waits.values())]
        named = waited and (group.get('checkMode') not in CHECK_MODES or group.get('checkMode') == 'pick' and group.get('checkerId') in checkers)
        idle = [] if named else split_idle(split_plain(said, bots), [b for b in bots if b['id'] in waited])
        lent = [] if named else [x for x in waited if x not in idle]
        after, unclear = split_order(said, bots, [b['id'] for b in bots if b['id'] in working or b['id'] in lent], group_closer(store, group), [x for x in checkers if named or x not in waited])
        if not after and not unclear and not named: return steps
        order = '；'.join('%s 等 %s' % (_names(store, [b['id']]), _names(store, after[b['id']])) for b in bots if b['id'] in after)
        text = '主持人寫的先後順序沒辦法照做（名稱對不上，或互相等對方），這次成員同時開始。' if unclear else '照主持人排的先後：%s；前面的人交出成果後才開始。' % order if order else ''
        if named:
            left = [(x, [y for y in waits[x] if y in waited]) for x in working if any(y in waited for y in waits[x])]
            text = '%s 是這個群組的查核員，成員交件後才查核，不接製作的工作；主持人寫的%s略過，%s 不等它。' % (_names(store, waited), '、'.join('「%s 等 %s」' % (_names(store, [x]), _names(store, v)) for x, v in left), _names(store, [x for x, _ in left])) + ('其餘' if order and not unclear else '') + text
        group['messages'].append(dict(id=ID(), role='system', content=text, createdAt=NOW())); store.save()
    if not after: return steps
    work, rest = dict(steps[0], bots=[b['id'] for b in bots if b['id'] in working or b['id'] in lent]), steps[1:]
    if lent:
        work['made'] = lent
        if rest and rest[0]['role'] == 'split_check':
            fixes = dict(rest[0].get('fixes') or {}); work['fixes'] = dict(work.get('fixes') or {}, **{x: fixes[x] for x in lent if fixes.get(x)})  # its work, handed out later (派工)
            rest = [dict(rest[0], fixes=dict(fixes, **{x: '查核 %s 這次交出的成果；你自己做的那份不用查' % _names(store, rest[0]['gate']) for x in lent}))] + rest[1:]
    if rest and rest[0]['role'] == 'split_check': rest = [dict(rest[0], partial=True)] + rest[1:]  # one that could not start does not keep the others' work from being checked
    return split_batches(work, after) + rest


def split_redo_steps(group, step):
    """Lock held. Work sent back, in the order it was first made in (also past a member that is not redone): who waited reads the new
    version. One sent back alone waits for nobody."""
    waits, after = {}, {}
    for m in group['messages'][_ask_start(group):]:
        if m.get('waitedFor'): waits.setdefault(m.get('botId') or m.get('missed'), set()).update(m['waitedFor'])
    for x in step['bots']:
        seen, look = set(), [x]
        while look:
            more = waits.get(look.pop(), set()) - seen; seen |= more; look += more
        if [y for y in step['bots'] if y in seen and y != x]: after[x] = [y for y in step['bots'] if y in seen and y != x]
    return split_batches(dict(step, since=len(group['messages'])), after) if after else [step]


def split_own(store, group):
    """Lock held. The names of the 查核員 that handed in a part of its own this time: nobody else checked that part, and it is said so."""
    return _names(store, dict.fromkeys(m['botId'] for m in group['messages'][_ask_start(group):] if m.get('made') and m.get('status') == 'completed' and m.get('content')))


def split_ready(store, group_id, run_id, step):
    """Before a later batch: the step with only the members whose earlier ones really handed in. The others do not start (they
    would have to make up what they were waiting for), and the discussion says who did not finish. False when the run ended."""
    with store.lock, _group_files_lock:
        group = store.find('groups', group_id)
        if not group or group.get('runId') != run_id: return False
        since = max(_ask_start(group), step['since']) if isinstance(step.get('since'), int) else _ask_start(group)  # work sent back: only its new version counts
        last = {m.get('botId'): m for m in group['messages'][since:] if m.get('role') == 'assistant' and not m.get('checkOf') and m.get('status') != 'running'}
        pool = [e.name for e in _plain_files(group_files_dir(store, group_id))]
        held = []
        for x in step['bots']:
            for y in step['after'].get(x) or []:
                m, who = last.get(y) or {}, task_member_name(store, y)
                gone = [n for n in (m.get('missingFiles') or []) + (m.get('skippedFiles') or []) if not _same_file(n, pool, who)]
                if m.get('status') == 'completed' and m.get('content') and not gone: continue
                why = '%s 說交了 %s，但群組檔案裡找不到' % (who, '、'.join(gone)) if gone else '%s 沒有交出成果' % who
                group['messages'].append(dict(id=ID(), role='system', missed=x, held='%s，要等它的成果才能做，所以沒有開始' % why, waitedFor=step['after'][x], createdAt=NOW(), content='%s，%s 要等它的成果才能做，這次沒有開始；主持人會照現有的內容彙整。' % (why, task_member_name(store, x))))
                held.append(x); break
        if held: store.save()
    return dict(step, bots=[x for x in step['bots'] if x not in held])
