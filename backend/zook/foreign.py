# What comes from outside Zook (a backup file, a request, a CLI's output) and is checked before Zook uses it.
# Loaded by backend/server.py into one shared namespace.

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
def data_shape(data):
    lists = lambda *keys: all(isinstance(data.get(k, []), list) for k in keys)
    if not isinstance(data, dict) or not isinstance(data.get('bots'), list) or not isinstance(data.get('settings', {}), dict) or not lists('groups', 'jobs', 'memories', 'schedules', 'skills', 'connectors', 'accounts') \
            or any(not isinstance(x, dict) for k in ('bots', 'groups', 'jobs') for x in data.get(k, [])): raise ValueError('not Zook data')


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
    """Attachment ids and names become folder and file names: only the shape an upload gets (upload_name)."""
    for m in messages:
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


def foreign_check(data):
    """The fields of a copy, in place. Raises ValueError when it names a folder that is not Zook's."""
    if any(not ACCOUNT_ID.fullmatch(a['id']) for a in data.get('accounts') or []) or any(not own_folder(s.get('folder')) for s in data.get('skills') or []): raise ValueError('備份檔的內容不完整。')
    for bot in data['bots'] + (data.get('deletedBots') or []): foreign_bot(bot)
    for group in data.get('groups') or []: foreign_messages(group.get('messages') if isinstance(group.get('messages'), list) else [])
    not_an_option(data['settings'])
    for job in data.get('jobs') or []:
        for key in FOREIGN_JOB_MARKS: job.pop(key, None)
        if not isinstance(job.get('ran', []), list) or any(str(x).startswith('-') for x in job.get('ran', [])): job.pop('ran')
        if job.get('status') == 'running':  # it belongs to the Zook that ran it: never started again here
            job.pop('interrupted', None); job.update(status='failed', error='備份當時這則回覆還沒完成。')
    foreign_quiet(data)


def foreign_quiet(data):
    """Work the copy says was cut off counts as already looked at: resume.py never starts it by itself, 「接著做」 is still there.
    Also after loading, which marks what was running as cut off."""
    for job in data.get('jobs') or []:
        if job.get('interrupted'): job['resumeSeen'] = True; job.pop('resumedBy', None)
    for group in data.get('groups') or []:
        run = group.get('taskRun')
        if isinstance(run, dict) and run.get('interrupted'): run['resumeSeen'] = True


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
