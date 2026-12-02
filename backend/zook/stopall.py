# 全部停止: one call that stops every reply and group discussion that is running and drops the messages waiting in line.
# Loaded by backend/server.py into one shared namespace, after backupplus.py (it reuses backup_stop_busy from there).


def stopall_text(replies, groups, queued):
    parts = []
    if replies: parts.append('%d 則回覆' % replies)
    if groups: parts.append('%d 個群組討論' % groups)
    if parts: return '已停止 %s%s。' % ('與 '.join(parts), '，並清掉 %d 則排隊的訊息' % queued if queued else '')
    return '已清掉 %d 則排隊的訊息。' % queued if queued else '目前沒有進行中的工作。'


STOPPED_FIRST = '你按了全部停止。'


def stop_count(app):
    """How many times 全部停止 has been pressed. Read when a message arrives; a different number once it has the lock means it came before the stop."""
    return app.__dict__.get('stop_alls', 0)


def stop_missed(app, parts, stops, body):
    """Lock held. A request that would start a reply, and that arrived before 全部停止 was pressed."""
    if stops == stop_count(app): return False
    if len(parts) == 4 and parts[3] == 'continue' and body().get('discard') is True: return False  # it only forgets
    return parts in (['api', 'chat', 'redo'], ['api', 'chat', 'resume']) or (len(parts) >= 4 and parts[:2] == ['api', 'groups'] and parts[3] in ('messages', 'continue', 'tasks', 'gates'))


def stop_all(app, store):
    """Lock held. Stops every running group discussion and reply (backup_stop_busy), after taking out what waits in line so nothing
    starts behind a stopped reply. A reply still running outside what that finds (in a group that already ended) is stopped too."""
    app.stop_alls = stop_count(app) + 1  # messages still being taken in see that they came before it
    app._resume_all(None, True)  # what the last close cut short and is not carried on yet: not now, and not after a restart (resume.py)
    queued = 0
    for bot in store.data['bots']:
        line = bot.get('queue') or []
        if line: queued += len(line); bot['queue'] = []
    items = backup_stop_busy(app, store)
    for job in [j for j in store.data['jobs'] if j.get('status') == 'running']:
        bot = store.find('bots', job.get('botId'))
        items.append(dict(type='bot', id=job['id'], name=str((bot or {}).get('name') or '已刪除的 Bot'), group=str((store.find('groups', job.get('groupId')) or {}).get('name') or '')))
        app.cancel_job(job)
    groups = sum(1 for x in items if x['type'] == 'group')
    store.save()
    return dict(ok=True, stopped=dict(replies=len(items) - groups, groups=groups, queued=queued), items=items, text=stopall_text(len(items) - groups, groups, queued))


def stopall_route(handler, store):
    """POST /api/stop-all. This Mac and a paired phone (it is in DEVICE_ALLOWED); the phone asks for a confirmation first. Stopping only ends work, it never starts or grants anything."""
    return handler.respond(200, stop_all(handler.server, store))
