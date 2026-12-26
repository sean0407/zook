# 全部停止: one call that stops every reply and group discussion that is running and drops the messages waiting in line.
# Loaded by backend/server.py into one shared namespace, after backupplus.py (it reuses backup_stop_busy from there).


def stopall_text(replies, groups, queued):
    parts = []
    if replies: parts.append('%d 則回覆' % replies)
    if groups: parts.append('%d 個群組討論' % groups)
    if parts: return '已停止 %s%s。' % ('與 '.join(parts), '，並清掉 %d 則排隊的訊息' % queued if queued else '')
    return '已清掉 %d 則排隊的訊息。' % queued if queued else '目前沒有進行中的工作。'


STOPPED_FIRST = '你按了全部停止。'


STOP_UNSAVED = '已停止，但還沒存檔。磁碟恢復前先不要關閉 Zook，不然停掉的工作可能會再執行；Zook 會自動再存。'


def stop_answer(handler, store, view):
    """Lock held. The answer to a stop: what was running has ended either way, and the user hears when that is not on disk yet. The phone's app
    shows what an error says, so it gets it as one."""
    if not store.unsaved: return handler.respond(200, view)
    if handler.device: return handler.error(500, STOP_UNSAVED)
    return handler.respond(200, dict(view, unsaved=STOP_UNSAVED))


def stop_count(app):
    """How many times 全部停止 has been pressed. Read when a message arrives; a different number once it has the lock means it came before the stop."""
    return app.__dict__.get('stop_alls', 0)


def still_running(store, job_id):
    """Lock held. A tool that was approved, then waited for the lock while its reply was stopped, does nothing."""
    if job_id and (store.find('jobs', job_id) or {}).get('status') != 'running': raise RuntimeError('這則回覆已經停止，沒有執行這個動作。')


def stop_guard(store, job_id, tools):
    """Zook's own tools that change its data: the check and the change under one hold of the (re-entrant) lock. Those that only read are left as they are."""
    def guarded(run):
        def call(args):
            with store.lock: still_running(store, job_id); return run(args)
        return call
    reads = ('zook_list_team', 'zook_list_schedules', 'zook_group_file_read')
    return [(schema, run if schema['name'] in reads else guarded(run), ask) for schema, run, ask in tools]


def stop_missed(app, parts, stops, body):
    """Lock held. A request that would start a reply, and that arrived before 全部停止 was pressed."""
    if stops == stop_count(app): return False
    if len(parts) == 4 and parts[3] == 'continue' and body().get('discard') is True: return False  # it only forgets
    return parts in (['api', 'chat', 'redo'], ['api', 'chat', 'resume'], ['api', 'team']) or (len(parts) == 4 and parts[:2] == ['api', 'schedules'] and parts[3] == 'run') or (len(parts) >= 4 and parts[:2] == ['api', 'groups'] and parts[3] in ('messages', 'continue', 'tasks', 'gates'))


def stop_all(app, store):
    """Lock held. Stops every running group discussion and reply (backup_stop_busy), after taking out what waits in line so nothing
    starts behind a stopped reply. A reply still running outside what that finds (in a group that already ended) is stopped too."""
    app.stop_alls = stop_count(app) + 1  # messages still being taken in see that they came before it
    try: app._resume_all(None, True)  # what the last close cut short and is not carried on yet: not now, and not after a restart (resume.py)
    except OSError: pass  # stopping works on a full disk too
    queued = 0
    for bot in store.data['bots']:
        line = bot.get('queue') or []
        if line: queued += len(line); bot['queue'] = []
    items = backup_stop_busy(app, store)
    for job in [j for j in store.data['jobs'] if j.get('status') == 'running']:
        bot = store.find('bots', job.get('botId'))
        items.append(dict(type='bot', id=job['id'], name=str((bot or {}).get('name') or '已刪除的 Bot'), group=str((store.find('groups', job.get('groupId')) or {}).get('name') or '')))
        app.cancel_job(job)
    hidden = {j['id'] for j in store.data['jobs'] if j.get('internal')}; items = [x for x in items if x['id'] not in hidden]  # Zook's own helpers are never shown as replies
    groups = sum(1 for x in items if x['type'] == 'group')
    app._save_later()
    return dict(ok=not store.unsaved, stopped=dict(replies=len(items) - groups, groups=groups, queued=queued), items=items, text=stopall_text(len(items) - groups, groups, queued))


def stopall_route(handler, store):
    """POST /api/stop-all. This Mac and a paired phone (it is in DEVICE_ALLOWED); the phone asks for a confirmation first. Stopping only ends work, it never starts or grants anything."""
    return stop_answer(handler, store, stop_all(handler.server, store))
