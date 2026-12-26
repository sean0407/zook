# What comes from outside Zook (a backup file, a request, a CLI's output) and is checked before Zook uses it.
# Loaded by backend/server.py into one shared namespace.
import types

# ---- Half characters: an emoji cut in two (a lone surrogate) cannot be written as UTF-8, so one in the data would stop every save.
_HALF = re.compile('[\ud800-\udfff]')
_HALF_JSON = re.compile(r'[\ud800-\udfff]|\\u[dD]')  # as it is, or written as an escape


def whole_text(value):
    """The same value with half characters replaced by 「�」. Two halves next to each other become the character they were."""
    if isinstance(value, str): return value.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'replace') if _HALF.search(value) else value
    if isinstance(value, list): return [whole_text(x) for x in value]
    if isinstance(value, dict): return {whole_text(k): whole_text(v) for k, v in value.items()}
    return value


def whole_json(text):
    """json.loads, with half characters made whole."""
    value = json.loads(text)
    return whole_text(value) if _HALF_JSON.search(text) else value


def utf8(text):
    try: return text.encode('utf-8')
    except UnicodeEncodeError: return whole_text(text).encode('utf-8')


# ---- The main file: JSON that is not Zook's data is treated like a file that cannot be read (core.py, recover_data).
def _records(value, *keys): return isinstance(value, list) and all(isinstance(x, dict) and all(isinstance(x.get(k), str) for k in keys) for x in value)


def message_ids(messages):
    """A message without an id gets one: loading looks messages up by it."""
    for m in messages:
        if not isinstance(m.get('id'), str): m['id'] = ID()
    return messages


def _talks(owner):
    """Whether a Bot's or group's conversations are lists of messages. None in place of a list is what older data may hold: none yet."""
    chats = owner.get('chats') or []
    if not _records(chats, 'id'): return False
    for x in [owner] + chats:
        if x.get('messages', 0) is None: del x['messages']
        if not _records(x.get('messages', [])): return False
        message_ids(x.get('messages', []))
    return True


def _task_run_opens(run):
    """What a start reads of a 任務引擎 run that was going (task_recover, tasks.py)."""
    if not isinstance(run, dict) or run.get('status') != 'running': return True  # not looked at
    return isinstance(run.get('id'), str) and _records(run.get('gates') or []) and _records(run.get('tasks'), 'title', 'status', 'assignee') \
        and all(type(t.get('n')) is int and _records(t.get('attempts') or []) and all(isinstance(x, (str, type(None))) for x in [t.get('note'), t.get('question')] + [a.get(k) for a in t.get('attempts') or [] for k in ('state', 'outcome', 'summary', 'reason')]) for t in run['tasks'])


def data_shape(data):
    """What loading (core.py) reads without asking first: the lists, that they hold records, and the fields it takes from them.
    A discussion's 繼續 or task board that cannot be read is dropped; the discussion itself stays."""
    text = lambda x, *keys: all(isinstance(x.get(k), (str, type(None))) for k in keys)
    names = lambda value: isinstance(value, list) and all(isinstance(x, str) for x in value)
    job_ok = lambda j: (j['status'] != 'running' or isinstance(j.get('messageId'), str)) and _records(j.get('approvals', []), 'status') and _records(j.get('questions') or [], 'status') and _records(j.get('redoOf') or [])
    if not isinstance(data, dict) or not isinstance(data.get('settings', {}), dict) or not _records(data.get('bots'), 'id') or not _records(data.get('groups', []), 'id') or not _records(data.setdefault('jobs', []), 'id', 'botId', 'status') \
            or not all(_records(data.get(k, [])) for k in ('memories', 'schedules', 'skills', 'connectors', 'accounts')) or not _records(data.get('knowledge') or []) \
            or not all(_talks(x) for x in data['bots'] + data.get('groups', [])) or not all(job_ok(j) for j in data['jobs']) \
            or not all(text(b, 'section') and names(b.get('enabledMcp') or []) for b in data['bots']) or not all(text(g, 'mode') for g in data.get('groups', [])): raise ValueError('備份檔的內容不完整。')
    if isinstance(data.get('deletedBots'), list): data['deletedBots'] = [b for b in data['deletedBots'] if not isinstance(b, dict) or _talks(b)]
    for job in data['jobs']: message_ids(job.get('redoOf') or [])
    for group in data.get('groups', []):
        group.setdefault('messages', []); paused = group.get('paused')
        if not isinstance(paused, dict) or not isinstance(paused.get('steps') or [], list): group.pop('paused', None)
        if not _task_run_opens(group.get('taskRun')): group.pop('taskRun')


# ---- Backups: everything a copy names that reaches the disk, a command line or a start of work. backup_check (upkeep.py) calls this
# for every copy read (還原, startup recovery, a file added to the list), so there is one place to add a field to.
FOREIGN_JOB_MARKS = ('runner', 'runnerSalt', 'cliPid', 'reattach', 'cliSession', 'resumedBy')  # a process or CLI conversation of the Zook that made the copy


def own_folder(name):
    """Whether this is a folder name Zook makes: never a path."""
    return isinstance(name, str) and bool(SYNC_ID.fullmatch(name))


def folder_gone(store, top, name):
    """Delete one of Zook's own folders (accounts/<id>, skills/<folder>). A name that is a path deletes nothing."""
    if own_folder(name): shutil.rmtree(str(store.dir / top / name), ignore_errors=True)


def not_an_option(owner):
    """A model name that a CLI would read as an option is dropped."""
    if isinstance(owner.get('model'), str) and owner['model'].startswith('-'): owner['model'] = ''


def foreign_messages(messages):
    """Attachment ids and names become folder and file names: only the shape an upload gets (upload_name). No reply is still being written."""
    for m in messages:
        if isinstance(m, dict) and m.get('status') == 'running': m['status'] = 'failed'
        if not isinstance(m, dict) or 'attachments' not in m: continue
        files = m['attachments'] if isinstance(m['attachments'], list) else []
        m['attachments'] = [dict(a, name=upload_name(a.get('name'))) for a in files if isinstance(a, dict) and ACCOUNT_ID.fullmatch(str(a.get('id') or ''))]


def foreign_bot(bot):
    """A Bot from a copy. Its conversations go on from what Zook kept: the CLI's own may hold what the restore took away, or be
    someone else's. Messages that were waiting have been sent since."""
    bot.pop('queue', None); not_an_option(bot)
    for chat in bot.get('chats') if isinstance(bot.get('chats'), list) else []:
        if isinstance(chat, dict): chat.pop('native', None)
    for _, _, messages, _ in chat_conversations(dict(bots=[bot])): foreign_messages(messages)


def connector_fits(c):
    """A connector's fields, each made the type Zook writes. False when it could not be started or reached at all."""
    for key in ('name', 'transport', 'command', 'url', 'secretName', 'origin'):
        if not isinstance(c.get(key, ''), str): c[key] = ''
    for key in ('env', 'headers', 'moreSecrets'):
        c[key] = {k: '' if v is None or isinstance(v, (dict, list)) else str(v) for k, v in c[key].items()} if isinstance(c.get(key), dict) else {}
    try: return bool(c.get('name')) and bool(shlex.split(c.get('command', '')) if c.get('transport') == 'stdio' else c.get('transport') == 'http' and urlsplit(c.get('url', '')).hostname)
    except ValueError: return False


def connectors_check(data):
    """Only connectors that can be used stay. The others are noted in the copy itself (a file added to the list is checked long before it
    is put back), until connectors_told names them."""
    left = data.pop('connectorsLeft', None)
    left = [x for x in left if isinstance(x, dict) and all(isinstance(x.get(k), str) for k in ('id', 'name'))] if isinstance(left, list) else []
    if data.get('connectors'):
        fits = [(c, connector_fits(c)) for c in data['connectors']]
        data['connectors'] = [c for c, ok in fits if ok]; left += [c for c, ok in fits if not ok]
    if left: data['connectorsLeft'] = [dict(id=c['id'], name=c['name'][:80]) for c in left]


def connectors_told(connectors, left):
    """The names a restore tells: connectors of the copy that were left out, and those whose key has to be pasted again (a copy holds none)."""
    more = lambda c: c['moreSecrets'].values() if isinstance(c.get('moreSecrets'), dict) else ()
    waits = lambda c: bool(c.get('secretName') and not c.get('secretId')) or not all(more(c)) \
        or not c.get('private') and bool(KEY_MARK.search(json.dumps([c.get(k) for k in ('command', 'url', 'env')], ensure_ascii=False)))
    named = lambda c: str(c.get('name') or '沒有名稱的連接器'); here = {c.get('id') for c in connectors}
    return dict(connectorsSkipped=[named(c) for c in left if c['id'] not in here], connectorKeys=[named(c) for c in connectors if waits(c)])


def foreign_check(data):
    """The fields of a copy, in place. Raises ValueError when it names a folder that is not Zook's."""
    if any(not ACCOUNT_ID.fullmatch(a['id']) for a in data.get('accounts') or []) or any(not own_folder(s.get('folder')) for s in data.get('skills') or []): raise ValueError('備份檔的內容不完整。')
    connectors_check(data)
    for bot in data['bots'] + (data.get('deletedBots') or []): foreign_bot(bot)
    for group in data.get('groups') or []: foreign_messages(group.get('messages') if isinstance(group.get('messages'), list) else [])
    not_an_option(data['settings']); data['settings'].pop('recovered', None)  # what happened on the Mac that made the copy, not here
    for job in data.get('jobs') or []:
        for key in FOREIGN_JOB_MARKS: job.pop(key, None)
        if not isinstance(job.get('ran', []), list) or any(str(x).startswith('-') for x in job.get('ran', [])): job.pop('ran')
        foreign_messages(job.get('redoOf') or [])


def foreign_talks(data):
    """Every list of messages in a copy: the conversations, and what a reply being done again took away."""
    return [messages for _, _, messages, _ in chat_conversations(data)] + [job['redoOf'] for job in data.get('jobs') or [] if job.get('redoOf')]


def foreign_quiet(data):
    """What was going on in a copy ends here, in memory, before any of it is written to this Mac's main file: a restart at any later
    moment finds nothing running, and cut-off work that counts as already looked at (resume.py never starts it; 「接著做」 is still there)."""
    here = types.SimpleNamespace(data=data, stopped_at=str(data.get('savedAt') or ''), chat_touch=lambda owner: None,
                                 find=lambda kind, ident: next((x for x in data.get(kind) or [] if x.get('id') == ident), None))
    for job in data.get('jobs') or []:
        if job['status'] == 'running' and not finished_before_stop(here, job):
            job.update(status='failed', error='服務重新啟動，工作已中斷。'); interrupted_at(job, here.stopped_at); foreign_redo(data, job)
        job.pop('redoOf', None)
        if job.get('interrupted'): job['resumeSeen'] = True; job.pop('resumedBy', None)
    for _, _, messages, _ in chat_conversations(data): group_settle_running(here, dict(messages=messages))
    for group in data.get('groups') or []:
        task_recover(group, here); run = group.get('taskRun')
        if isinstance(run, dict) and run.get('interrupted'): run['resumeSeen'] = True


def foreign_redo(data, job):
    """The answer from before a 重新回答 comes back only when the question and the reply that took its place are the last two messages of
    that job's own conversation. Anything else: every message stays, and the reply is marked failed like any other."""
    before, ids = job.get('redoOf') or [], [m['id'] for m in job.get('redoOf') or []]
    messages = [] if job.get('groupId') else next((m for key, _, m, _ in chat_conversations(data) if key == (job['botId'], job.get('chatId'))), [])
    if not before or [(m.get('id'), m.get('role')) for m in messages[-2:]] != [(job.get('askedId'), 'user'), (job['messageId'], 'assistant')]: return
    if messages[-1].get('status') not in ('running', 'failed') or len(set(ids)) != len(ids) or set(ids) & {m.get('id') for m in messages[:-2]}: return
    if (before[0].get('role'), before[0].get('content')) != ('user', messages[-2].get('content')): return  # an edited question: what the user wrote last stays
    messages[-2:] = before


def foreign_skills(store, data, kind):
    """Where an imported Skill came from is followed later (library.py): what this Mac says now, and never a place only a file from elsewhere names."""
    here = {(s.get('id'), s.get('folder')): s for s in store.data.get('skills') or []}
    for skill in data.get('skills') or []:
        mine = here.get((skill['id'], skill['folder']))
        if mine is None and kind != 'file': continue
        for key in ('originPath', 'stamp', 'copyStamp'):
            skill.pop(key, None)
            if mine and key in mine: skill[key] = mine[key]


def skills_without_files(store):
    """Lock held. Copies do not hold Skill files: a Skill whose file is no longer here is taken off the list. Returns their names."""
    gone = [s for s in store.data['skills'] if not (store.dir / 'skills' / s['folder'] / 'SKILL.md').is_file()]
    store.data['skills'] = [s for s in store.data['skills'] if not any(s is x for x in gone)]
    return [str(s.get('name') or '') for s in gone]
