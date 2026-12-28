# What a paired phone can do beyond chatting: look after schedules, send photos, switch conversations.
# Loaded by backend/server.py into one shared namespace.
MOBILE_PHOTOS = 4                 # per message
MOBILE_PHOTO_BYTES = 700 * 1024   # the phone shrinks a photo before sending


def mobile_schedules(store):
    mine = [dict(id=x['id'], name=schedule_title(x), content=(x.get('content') or '')[:120], when=schedule_when(x), target=schedule_target_name(store, x), on=bool(x.get('on', True)),
                 group=bool(x.get('groupId'))) for x in store.data['schedules']]
    # Another Mac's, apart: shown only, never mixed with this Mac's (an older app sees none of them) (schedview.py).
    return dict(schedules=mine, elsewhere=[dict(x, id='%d-%s' % (n, x['id']), content=x['content'][:120], group=False, note=('「%s」離線' if mac['away'] else '由「%s」執行') % mac['mac'])
                                           for n, mac in enumerate(seen_view(store)) for x in mac['items']])


def mobile_schedule_action(store, schedule_id, action):
    """Pause, resume or delete. Making and changing schedules stays on the Mac."""
    item = store.find('schedules', schedule_id)
    if not item: raise LookupError('找不到這個排程。')
    if action == 'delete': store.data['schedules'].remove(item)
    elif action == 'pause': item['on'] = False; item.pop('held', None)
    elif action == 'resume': raise ValueError('排程要在 Mac 上恢復。')  # it starts work by itself later: only the user in the Mac's window turns it on
    else: raise ValueError('動作無效。')
    store.save()


def mobile_photo(store, body, device=None):
    """Keep one photo sent from the phone as an upload, ready to attach to a message. Written aside first, under a name nobody has been
    given (sweep_uploads removes one a crash left); it becomes the upload in one step, with the phone's pairing checked under that lock."""
    try: raw = base64.b64decode(body.get('data') or '', validate=True)
    except (ValueError, TypeError): raise ValueError('照片資料無效。')
    kind = '.jpg' if raw[:3] == b'\xff\xd8\xff' else '.png' if raw[:8] == b'\x89PNG\r\n\x1a\n' else ''
    if not kind or len(raw) > MOBILE_PHOTO_BYTES: raise ValueError('照片太大或格式不支援。')
    upload_id = ID(); root = store.dir / 'uploads'; aside = root / ID()
    meta = dict(id=upload_id, name='照片-%s%s' % (datetime.datetime.now().strftime('%m%d-%H%M%S'), kind), size=len(raw), kind='image', createdAt=NOW())
    try:
        aside.mkdir(parents=True, mode=0o700); (aside / 'file').write_bytes(raw)
        (aside / 'meta.json').write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
        with store.lock: device_still(store, device); os.rename(aside, root / upload_id)
    except BaseException: shutil.rmtree(str(aside), ignore_errors=True); raise
    return meta


MOBILE_MOVED = '對話已在別台更新，請重新整理後再送。'


def mobile_sees_open(bot, body):
    """Lock held. What you see is what you send (#190): a paired phone names the conversation on its screen and the last message in
    it; its message goes in only while this Mac's open conversation is still that one, as shown (another Mac's sync may have changed
    it just before). Compared only: another conversation is never opened, switched to or made. An older phone names none."""
    if 'chatId' not in body: return True
    said = bot.get('messages') or []  # read only: nothing is made here
    return body.get('chatId') == bot.get('chatId') and (body.get('lastId') or '') == ((said[-1].get('id') or '') if said else '')


def mobile_chat_switch(store, bot, body):
    """Open another of the Bot's conversations, or start a new one."""
    ensure_chats(bot)
    if any(j['botId'] == bot['id'] and j['status'] == 'running' and not j.get('groupId') for j in store.data['jobs']): raise RuntimeError('這個 Bot 還在回覆，等它回完再切換對話。')
    if body.get('new') is True:
        if bot['messages']:
            chat = dict(id=ID(), title='', createdAt=NOW(), updatedAt=NOW(), messages=[]); bot['chats'].append(chat); open_chat(bot, chat['id'])
    elif isinstance(body.get('chatId'), str) and any(c['id'] == body['chatId'] for c in bot['chats']): open_chat(bot, body['chatId'])
    else: raise ValueError('找不到這個對話。')
    store.save()


MOBILE_PHOTOS_PER_HOUR = 60


def mobile_photo_allowed(app, device_id):
    """A phone may send a limited number of photos an hour, so it cannot fill the Mac's disk."""
    now = time.time(); sent = app.__dict__.setdefault('mobile_photo_times', {})
    recent = [t for t in sent.get(device_id, []) if now - t < 3600]
    if len(recent) >= MOBILE_PHOTOS_PER_HOUR: sent[device_id] = recent; return False
    sent[device_id] = recent + [now]; return True


# ---- How long a paired phone stays valid without being used: fixed at 30 days (#364, 2026-11-30), no longer chosen in 設定.
REMOTE_EXPIRY_CHOICES = (30,)  # days
REMOTE_EXPIRY_DEFAULT = 30


def remote_expiry(settings):
    """The period and when it started counting. A period saved by an older version (7, 90, 365 days or never) is not used."""
    value = settings.get('remoteExpiry') if isinstance(settings.get('remoteExpiry'), dict) else {}
    days = value.get('days')
    return (days if type(days) is int and days in REMOTE_EXPIRY_CHOICES else REMOTE_EXPIRY_DEFAULT), value.get('since')


def remote_expiry_repair(settings):
    """At load: a missing or damaged setting, or one an older version saved with another period, starts counting now, so no phone
    is cut off at once by the fixed 30 days."""
    days, since = remote_expiry(settings)
    if not isinstance(settings.get('remoteExpiry'), dict) or settings['remoteExpiry'].get('days') != days or _remote_stamp(since) is None:
        settings['remoteExpiry'] = dict(days=days, since=NOW())


def _remote_stamp(text):
    try: at = datetime.datetime.fromisoformat(str(text).replace('Z', '+00:00'))
    except ValueError: return None
    return (at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)).timestamp()


def remote_expired(settings, device, now=None):
    days, since = remote_expiry(settings)
    if not days: return False
    marks = [x for x in (_remote_stamp(device.get('lastSeenAt')), _remote_stamp(device.get('createdAt')), _remote_stamp(since)) if x is not None]
    return not marks or (now or time.time()) - max(marks) > days * 86400  # no readable time at all: fail closed


def remote_prune(store):
    """Drop paired devices left unused longer than 設定 allows; the relay connection then closes theirs. Lock held."""
    devices = store.data.get('remoteDevices') or []
    gone = [d for d in devices if remote_expired(store.data['settings'], d)]
    if not gone: return
    store.data['remoteDevices'] = [d for d in devices if d not in gone]
    store.save()
    days = remote_expiry(store.data['settings'])[0]
    for d in gone: log_activity(store, 'device', '「%s」超過 %d 天沒有使用，已自動失效' % (d.get('name') or '裝置', days), by='Zook')


def remote_reset_at(folder):
    """When zook-remote last found this Mac's identity file damaged and made a new one (0: never). The damaged file is kept
    beside it with that time in its name (native/remote/main.swift)."""
    times = [re.fullmatch(r'remote-host\.damaged-(\d{1,12})\.json', p.name) for p in pathlib.Path(folder).glob('remote-host.damaged-*.json')]
    return max((int(t.group(1)) for t in times if t), default=0)


def paired_before(device, reset):
    """A phone paired before that knows only the old identity: it cannot connect until it is paired again."""
    made = _remote_stamp(device.get('createdAt'))
    return bool(reset) and (made is None or made < reset)


def remote_device(store, device_id):
    """The paired device making a request through the relay, or None when unknown, revoked or expired. Lock held.
    Checked on every request, so a revoked device stops at once."""
    remote_prune(store)
    device = next((d for d in store.data.get('remoteDevices', []) if d['id'] == device_id), None)
    if device: device['lastSeenAt'] = NOW()
    return device


DEVICE_GONE = '這台裝置尚未配對或已被撤銷。'


class DeviceGone(Exception): pass


def device_still(store, device):
    """Lock held, before anything a phone asked for is changed: it may have been revoked while the request waited for the lock.
    The handler answers 401. device None: the Mac itself."""
    if device and not remote_device(store, device['id']): raise DeviceGone(DEVICE_GONE)


# ---- What a group's work waits for the user to say, on the phone (L8): confirm the plan, answer a decision, go on. Nothing else: 重試,
# 接受結果, 結束 and every setting stay on the Mac (DEVICE_ALLOWED).
MOBILE_ACTION_BYTES = 16 * 1024  # one such request
MOBILE_SPEC = 6000               # characters of one part of a task on the phone
MOBILE_PLAN = 30000              # characters of a whole plan there; one longer than either is confirmed on the Mac
MOBILE_ANSWER = 600              # characters of an answer already given
MOBILE_DOES = {'none': '只讀', 'files': '會改檔案', 'external': '會對外動作'}
MOBILE_MARKED = ('id', 'n', 'title', 'spec', 'doneWhen', 'assignee', 'suggested', 'kind', 'changes', 'deps', 'gate', 'decisions', 'check', 'parent', 'depth', 'why', 'basis', 'redo', 'feedback', 'question', 'answer')
MOBILE_MOVED_ON = '群組已經往下進行了，請看過最新的內容再決定。'


def mobile_plan(run):
    """The tasks waiting for 「照這個做」, as task_route counts them."""
    if not isinstance(run, dict) or run.get('status') != 'running' or not run.get('awaitingConfirm'): return []
    return [t for t in run.get('tasks') or [] if not t.get('confirmed', True) and t['status'] in ('pending', 'ready', 'waiting') and not t.get('staged')]


def mobile_plan_mark(store, run):
    """What a plan says, in one word, from every word shown and every field that decides how its tasks run (not where they are in line).
    The phone sends it back, so nothing changed since it was shown is confirmed unseen."""
    said = [[task_member_name(store, t['assignee'])] + [t.get(k) for k in MOBILE_MARKED] for t in mobile_plan(run)]
    return hashlib.sha256(json.dumps([run.get('id'), said], ensure_ascii=False).encode('utf-8', 'surrogatepass')).hexdigest()[:32]


def mobile_plan_view(store, run):
    """The plan as the phone shows it, None when none waits. blocked: why it can only be confirmed on the Mac (not every word of it is
    here, or what a task does is not known); None when the phone may."""
    left, tasks, unknown = MOBILE_PLAN, [], False
    for t in mobile_plan(run):
        said = dict(title=str(t.get('title') or ''), who=task_member_name(store, t['assignee']), doneWhen=str(t.get('doneWhen') or ''), spec=str(t.get('spec') or '')); shown = {}
        for k, v in said.items(): shown[k] = v[:min(MOBILE_SPEC, left)]; left -= len(shown[k])
        does = MOBILE_DOES.get(t['changes']) if isinstance(t.get('changes'), str) else None; unknown = unknown or not does
        tasks.append(dict(shown, id=t['id'], n=t['n'], does=does or '看不出會做什麼', cut=shown != said))
    blocked = '看不出會做什麼，請到 Mac 上確認。' if unknown else '內容較長，請到 Mac 上看完再確認。' if any(t['cut'] for t in tasks) else None
    return dict(mark=mobile_plan_mark(store, run), tasks=tasks, blocked=blocked) if tasks else None


def mobile_gate_mark(g):
    """This asking of a decision: 重試 on the Mac opens the same one again (taskcheck.py), and an answer from a screen shown before
    that, or before its words changed, is not taken."""
    return hashlib.sha256(json.dumps([g.get(k) for k in ('id', 'createdAt', 'since', 'kind', 'question', 'options', 'tasks')], ensure_ascii=False).encode('utf-8', 'surrogatepass')).hexdigest()[:32]


def mobile_gate(g):
    """A decision as the phone shows it. At the check every TASK_CHECK_EVERY rounds only 繼續: 到此為止 ends the run, on the Mac only."""
    check = g.get('kind') == 'checkpoint'
    return dict(id=g['id'], mark=mobile_gate_mark(g), question=g['question'], options=[o for o in g['options'] if o == TASK_GO_ON] if check else g['options'],
                note='主持人已在上面整理進度和還差什麼。選「繼續」再做下一段；要結束請到 Mac 上選。' if check else '等這個決定的工作：' + '、'.join(str(n) for n in g.get('tasks') or []))


def mobile_awaiting(store, group):
    """What the phone's cards show. An older phone app ignores it."""
    run = group.get('taskRun') if isinstance(group.get('taskRun'), dict) else {}; paused = group.get('paused')
    gates = [mobile_gate(g) for g in run.get('gates') or [] if g.get('status') == 'pending'] if run.get('status') == 'running' else []
    resume = dict(runId=paused['runId'], text=str(paused['why']).split('；')[0].rstrip('。')[:300] + '。' if paused.get('why') else '這次詢問已達回合上限，討論還沒結束。') \
        if isinstance(paused, dict) and isinstance(paused.get('runId'), str) and group.get('status') != 'running' else None
    return dict(plan=mobile_plan_view(store, run), gates=gates, resume=resume)


def mobile_group_refused(handler, store, group, parts):
    """Lock held. (status, why) when a paired phone may not do this to the group, None when it may (and always for the Mac itself).
    Looked at under the lock that makes the change, after device_still: not what its screen shows any more."""
    if not handler.device or len(parts) < 4 or parts[3] not in ('tasks', 'gates', 'continue', 'stop'): return None
    if parts[3] == 'stop' and (handler.headers.get('Content-Length') or '0') == '0': return None
    body = handler.body(MOBILE_ACTION_BYTES)
    if parts[3] == 'stop' and 'mark' not in body: return None  # the stop button (an older app has only that): whatever runs
    if parts[3] in ('tasks', 'stop'):
        plan = mobile_plan_view(store, group.get('taskRun'))
        if not plan or body.get('mark') != plan['mark']: return 409, '分工已經變了，請看過最新的內容再決定。'
        if parts[3] == 'tasks' and plan['blocked']: return 409, plan['blocked']
    if parts[3] == 'gates':
        item = next((g for g in (group.get('taskRun') or {}).get('gates') or [] if g['id'] == parts[4]), {}) if len(parts) == 5 else {}
        if item.get('kind') == 'checkpoint' and body.get('answer') != TASK_GO_ON: return 403, '要結束請到 Mac 上選。'
        if item and body.get('mark') != mobile_gate_mark(item): return 409, '這個決定已經變了，請重新整理，看過最新的內容再選。'
    if parts[3] == 'continue':
        if set(body) - {'runId'}: return 403, '這個動作只能在 Mac 上進行。'  # 結束 (discard) forgets what is left
        shown = (mobile_awaiting(store, group)['resume'] or {}).get('runId')
        if not shown or body.get('runId') != shown: return 409, MOBILE_MOVED_ON
    return None


def mobile_asked(message):
    """The questions answered in this reply (choices.py keeps them on the message, on this Mac only), cut to a length for the phone."""
    kept = [q for q in message.get('asked') or [] if isinstance(q, dict) and all(isinstance(q.get(k), str) and q[k] for k in ('id', 'question', 'answer'))] if isinstance(message.get('asked'), list) else []
    return [dict(id=q['id'], question=q['question'][:500], answer=q['answer'] if len(q['answer']) <= MOBILE_ANSWER else q['answer'][:MOBILE_ANSWER - 1] + '…') for q in kept[-MAX_QUESTIONS:]]
