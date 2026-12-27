# What a reply that was stopped, failed, was handed to another model or did not fit leaves for the next step: what it did and what is
# missing, told to the model and to the user. Loaded by backend/server.py into one shared namespace.
UNFINISHED = {'cancelled': '被使用者停止', 'failed': '沒有成功完成'}
CHECK_FIRST = '可能已經做過部分動作：接著做之前先檢查做到哪裡，不要重複已經完成的動作。'
CUT_MARK = '（更早的對話太長，沒有帶上）'
CUT_NOTE = '較早的對話太長，這次沒有全部帶給模型'
OPEN_NOTE = '這則回覆可能沒有完成'
NO_BACKUP = '前面可能已做過動作，所以沒有換備用模型。'
LONG_WORDS = 200  # characters: a text this long before the last action is part of the answer, not 「我先看看檔案」
SHORT_WORDS = 24  # and a shorter one, when this much of it says something (told_much) and its ending is short
# A clause that only says what comes next, and a line of plain output that reports a failure instead of answering.
ON_THE_WAY = re.compile(r"""(?ix)(?:好的?|了解|收到|沒問題|ok(?:ay)?|sure|got\ it)?\s*(?:
    (?:現在|接下來|接著|然後)(?:我|會|再|先|來|要|去)|(?:讓|由)我|我(?:現在|接下來|接著|這就|馬上|立刻)?(?:先|來|再|會|要|去|將|把|幫|正在|看|讀|查)|先(?!說|講)|再|正在
    |馬上|立刻|立即|(?:請)?稍(?:等|候)|等我|幫你|(?:處理|整理|檢查|完成|做|看|讀|查|跑)完(?:畢|成)?(?:之後|以後|後|再|就)
    |(?:(?:first|next|now|then|and|so)\s+)*(?:i['’]?(?:ll|m)\b|i\ (?:will|am|need|want)\b|let\ me\b|let['’]s\b
      |(?:looking|checking|reading|searching|running|opening|starting|working|fetching|reviewing|going|updating|writing|creating|testing|analyzing|looking|gathering|verifying)\b)
    |(?:and\ )?then\b)""")
# A line that reports a failure: a known form or a colon, after any time, [tag] or program name (ERROR_LEAD, taken off one by one).
ERROR_LEAD = re.compile(r"""\[[^\]\n]{1,60}\]|\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d:\d\d\S*)?|\d\d:\d\d:\d\d\S*|[\w./@-]{1,60}:(?=\s)|[\s{"'*>|✖✗×❌-]+""")
ERROR_TAG = re.compile(r'(?i)\[\s*(?:error|err|fatal|critical|panic|錯誤)\s*\]')
ERROR_LINE = re.compile(r"""(?ix)(?:(?:fatal|unexpected|unhandled|uncaught|internal|server|api|network|runtime|authentication|connection|http)\s+){0,2}
    (?:[\w.$]*(?:error|exception)|fatal|critical|panic)(?:\s+(?:code\s+)?[a-z]*\d+)?(?:\s*[\[(][^\])\n]{0,60}[\])])?["']?\s*[:：]
    |npm\ err!|(?-i:ERROR|FATAL|CRITICAL)\s|traceback\ \(most\ recent|segmentation\ fault|(?:un(?:handled|caught))\b|(?:failed\ to|cannot|could\ not|unable\ to|something\ went\ wrong)\b
    |(?:發生|出現)?(?:錯誤|異常)(?:訊息|代碼)?\s*[:：]|(?:登入|驗證|認證|授權|連線)(?:已)?(?:失敗|過期)|(?:尚未|還沒|未)登入""")
STACK_LINE = re.compile(r"""\s*(?:throw\b|\^+\s*$|at\ \S.*[:(]|File\ ".*",\ line\ \d|(?:file://)?(?:~|\.{1,2}|[A-Za-z]:)?[/\\]\S*:\d+(?::\d+)?:?\s*$|Node\.js\ v\d)""", re.X)
CJK = re.compile('[\u3400-\u9fff]')
CJK_TROUBLE = re.compile('錯誤|失敗|異常|登入|過期|用完|用盡|已達|超過|拒絕')
PLAIN_TAIL = 3000  # how much of the end of plain output is looked at for a failure
# Built-in tools that only look, by the names the CLIs use. Anything else, a name not known too, may have changed something.
LOOK_TOOLS = frozenset(('read', 'read_file', 'view_file', 'list_dir', 'list_directory', 'grep', 'grep_search', 'glob', 'find_by_name', 'web_search', 'search_web', 'web_fetch', 'read_url_content',
                        'readtoolcall', 'lstoolcall', 'greptoolcall', 'globtoolcall', 'semsearchtoolcall', 'readlintstoolcall', 'websearchtoolcall', 'webfetchtoolcall'))


def clip_middle(text, limit):
    """The text whole, or its beginning and end with how much is left out between them."""
    if len(text) <= limit: return text
    room = max(0, limit - 24); tail = room // 3
    return '%s\n（中間省略 %d 字）\n%s' % (text[:room - tail], len(text) - room, text[len(text) - tail:])


def add_note(message, text):
    """One more line under a reply; what is said there already stays."""
    if message is not None and text and text not in (message.get('note') or ''): message['note'] = '；'.join(x for x in (message.get('note'), text) if x)


def native_acted(kind, text):
    """Whether this output of a CLI shows a built-in tool that may have changed something: one that only started counts too."""
    for line in str(text or '').split('\n'):
        if not line.lstrip().startswith('{'): continue
        try: event = json.loads(line)
        except ValueError: continue
        if not isinstance(event, dict) or not native_tool_started(kind, event): continue
        if kind == 'codex':
            if event['item'].get('type') in ('command_execution', 'file_change', 'mcp_tool_call'): return True
        elif kind in ('grok', 'antigravity', 'cursor'):
            step = event.get('step_update') if isinstance(event.get('step_update'), dict) else {}
            name = next(iter(event['tool_call']), '') if kind == 'cursor' else event.get('toolName') or event.get('kind') or step.get('tool_name')
            if str(name or '').lower() not in LOOK_TOOLS: return True
    return False


def may_have_acted(job):
    """Whether a reply that did not finish may have changed something. A reply whose record is gone may have."""
    if not job or job.get('mayHaveActed') or job.get('usedTools'): return True
    if any(c.get('category') not in ('read', 'external_read') for c in job.get('toolCalls') or []): return True
    return 'toolWatch' in job and job['toolWatch'] is not True and job.get('toolsOn') is not False  # a CLI Zook cannot watch


def may_repeat(job):
    """For the window: whether answering again may do something twice that its record does not show, so the user is asked first."""
    if job.get('status') == 'running': return False
    return bool(job.get('mayHaveActed')) if job.get('status') == 'completed' else may_have_acted(job)


def unfinished_words(message, jobs):
    """What the next model has to know about a reply that did not finish: that it did not, and what it had already done."""
    if message.get('role') != 'assistant' or message.get('status') not in UNFINISHED: return ''
    job = next((j for j in reversed(jobs) if j.get('messageId') == message.get('id')), None)
    done = done_actions(job) if job else []
    return '%s。%s%s' % (UNFINISHED[message['status']], CHECK_FIRST if may_have_acted(job) else '', '\n已經完成的動作：\n' + '\n'.join('- ' + x for x in done) if done else '')


def unfinished_note(message, jobs):
    said = unfinished_words(message, jobs)
    return '（Zook 系統提示：這則回覆%s）' % said if said else ''


def redo_unfinished(store, replaces):
    """Answering again after a reply that did not finish: the one taken away is not in the conversation any more, so it is said here."""
    old = next((m for m in reversed(replaces or []) if m.get('role') == 'assistant'), {})
    said = unfinished_words(old, store.data['jobs'])
    return '\n\n（Zook 系統提示：這個要求上一次的回覆%s）' % said if CHECK_FIRST in said else ''


def first_ask(messages, at):
    """The message a reply answers, when what the user added while it was written comes after it."""
    while at > 0 and messages[at].get('interjected') and messages[at - 1].get('role') == 'user': at -= 1
    return at


def redo_added(store, job, messages, removed):
    """Lock held, right after a reply is started again: what the user added while the one before was written goes with it too."""
    added = [m for m in removed[1:] if m.get('role') == 'user' and m.get('interjected') and m.get('content')]
    if not added: return
    messages[-1:-1] = added
    job['addedText'] = [m['content'] + date_check_note(m) for m in added]; store.save()  # part of its prompt, so not 'added' (sent to a CLI at work)


def direct_reply(job): return bool(job.get('chatId')) and not job.get('groupId') and not job.get('internal')


def told_much(text):
    """Whether a short text says enough to be part of the answer: what is left without the clauses that only say what comes next."""
    rest = ''.join(x for x in re.split(r'[，。！？；、\n!?;]+|[,.](?=\s|$)', text) if not ON_THE_WAY.match(x.strip()))
    return sum(1 if CJK.match(c) else .5 for c in rest if c.isalnum()) >= SHORT_WORDS


def mention(row):
    """A line of an answer that only mentions a limit or a sign-in: Chinese words around it, none of them about trouble."""
    return bool(CJK.search(row)) and not CJK_TROUBLE.search(row) and not error_line(row)


def error_line(row):
    row = row[:2000]
    while True:
        if ERROR_LINE.match(row) or ERROR_TAG.match(row): return True
        lead = ERROR_LEAD.match(row)
        if not lead: return False
        row = row[lead.end():]


def plain_parts(text):
    """(what it answered, the error it ended with or ''): the output of a CLI Zook cannot take apart. The error starts at the first line
    near the end that reports one, with the lines a program prints before it (where it was thrown), and takes everything after it:
    a few words of an answer may go with it, but an error is never shown as one."""
    rows = str(text or '').split('\n'); at, near = len(rows), 0
    for i in range(len(rows) - 1, -1, -1):
        row = rows[i]
        if near > PLAIN_TAIL: break
        if error_line(row) or len(row) <= 300 and classify_error(row) != 'unknown' and not mention(row): at = i
        elif not STACK_LINE.match(row): near += len(row) + 1
    for i in range(at - 1, -1, -1) if at < len(rows) else ():
        if STACK_LINE.match(rows[i]): at = i
        elif rows[i].strip() and not rows[i][:1].isspace(): break
    said = '\n'.join(rows[:at]).strip()
    return said if any(c.isalnum() for c in said) else '', '\n'.join(rows[at:]).strip()


def plain_failure(parsed, code):
    """What the ordinary output of such a CLI says about why it failed: its end, without the lines that only mention a limit or a
    sign-in. One ended by a signal (128 + n through a shell) did not say."""
    return '' if code < 0 or 128 < code < 160 else '\n'.join(x for x in parsed['content'][-PLAIN_TAIL:].split('\n') if not mention(x))


def plain_kept(text):
    """Plain output as it is kept: no error, no key or password, and the home folder as ~ (a link to a file there still opens)."""
    text = re.sub(r'[A-Za-z0-9_+/=-]{400,}', '[redacted]', plain_parts(text)[0][:MAX_PARTIAL])  # a token or a file as text; also far too slow for the patterns below
    text = re.sub(r'(?i)(\bkey\s*=\s*)[^\s&"\',;]{6,}', r'\1[redacted]', hide_command_secrets(text))
    return re.sub(re.escape(os.path.expanduser('~')) + r'(?![\w.-])', '~', text)


def whole_reply(parsed):
    """(content, whether it may be unfinished): what the CLI said last, after every text it said before an action that is part of the answer, in order;
    when it ended without a word after its last action, what it said before that."""
    last = parsed['content']; earlier = [x.strip() for x in parsed.get('earlier') or [] if x.strip()]
    end, parts = last or (earlier[-1] if earlier else ''), []
    for text in [x for x in earlier if len(x) >= LONG_WORDS or len(end) < LONG_WORDS and told_much(x)]:
        if text in end or any(text in x for x in parts): continue  # said again in full: once
        parts = [x for x in parts if x not in text] + [text]
    return '\n\n'.join(parts + [end]), bool(parsed.get('open') or earlier and not last)


def reply_notes(app, job, message, unfinished):
    """Lock held, after a reply is done: what of the conversation it was not given, and whether it may be cut short."""
    if not direct_reply(job): return
    if job.get('contextCut') or not job.get('resumed') and app.__dict__.get('context_cuts', {}).get(job['id']): add_note(message, CUT_NOTE)
    if unfinished: add_note(message, OPEN_NOTE)


def keep_words(job, parsed, readable):
    """Lock held, before a try ends as failed: what it had answered is kept with the words on screen (stream.py), so it is not lost."""
    if not readable: parsed = dict(parsed, content=plain_kept(parsed['content']))  # Gemini and the user's own CLIs
    failure = parsed['content'] == parsed['error'].strip()  # what the CLI said about the failure is not part of the reply
    said = whole_reply(dict(parsed, content='') if failure else parsed)[0] if direct_reply(job) else ''
    if not said: return
    slot = PARTIALS.setdefault(job['id'], dict(text='', messageId=job.get('messageId')))
    if len(said) > len(slot.get('text') or ''): slot['text'] = said[:MAX_PARTIAL]


def fail_reply(store, job, error):
    """Lock held. The last try failed: the reply is marked failed, with what it had written."""
    said = partial_kept(job['id']).strip() if direct_reply(job) else ''
    job.update(status='failed', error=error, finishedAt=NOW()); store.finish_message(job, said, 'failed')
    if said: add_note(find_message(store.find('bots', job['botId']), job['messageId']), OPEN_NOTE)
    store.save()
