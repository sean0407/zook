#!/usr/bin/env python3
"""Zook's built-in Google connector: Gmail, Calendar, Drive and Sheets over Google's own APIs, as a stdio MCP server.
The access token arrives in the environment and is never printed. Standard library only."""
import base64, json, mimetypes, os, re, sys, urllib.error, urllib.parse, urllib.request
from email.message import EmailMessage

TOKEN = os.environ.get('ZOOK_GOOGLE_TOKEN', '')
CAN_WRITE = os.environ.get('ZOOK_GOOGLE_WRITE') == '1'
_test = os.environ.get('ZOOK_GOOGLE_API', '')
_at = urllib.parse.urlparse(_test)
if not (_at.scheme == 'http' and _at.hostname == '127.0.0.1' and not _at.username and not _at.password): _test = ''  # the stand-in for tests must be on this Mac
API = _test or 'https://www.googleapis.com'
GMAIL = _test + '/gmail' if _test else 'https://gmail.googleapis.com/gmail'
GMAIL_UPLOAD = _test + '/upload/gmail' if _test else 'https://gmail.googleapis.com/upload/gmail'
SHEETS = _test + '/sheets' if _test else 'https://sheets.googleapis.com'
MAX_ATTACH = 18 << 20  # Gmail takes 25 MB, and the encoding adds a third
GOOGLE_ID_TEXT = re.compile(r'[A-Za-z0-9_-]{1,200}')
MAX_TEXT = 128 * 1024


class GoogleError(Exception): pass


def call(url, query=None, body=None, method=None, raw=None, content_type='application/json', timeout=30):
    if query: url += '?' + urllib.parse.urlencode({k: v for k, v in query.items() if v not in (None, '')}, doseq=True)
    data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method or ('POST' if data is not None else 'GET'), headers={'Authorization': 'Bearer ' + TOKEN, 'Content-Type': content_type})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response: got = response.read(8 << 20)
    except urllib.error.HTTPError as exc:
        if exc.code == 401: raise GoogleError('Google 的登入已失效，請到 Zook 的連接器頁重新登入。')
        if exc.code in (403, 429):
            detail = exc.read(8192).decode('utf-8', 'replace')
            if 'accessNotConfigured' in detail or 'SERVICE_DISABLED' in detail: raise GoogleError('你的 Google Cloud 專案還沒啟用這個 API（例如 Google Sheets API），請到 Google Cloud 啟用後再試。')
            if 'ACCESS_TOKEN_SCOPE_INSUFFICIENT' in detail or 'insufficientPermissions' in detail or 'insufficient authentication scopes' in detail.lower():
                raise GoogleError('Google 登入時沒有開放這個權限（例如草稿或試算表）。請到 Zook 的連接器頁重新登入 Google 並同意所有項目。')
            if exc.code == 429 or 'ateLimitExceeded' in detail or 'RATE_LIMIT_EXCEEDED' in detail or 'RESOURCE_EXHAUSTED' in detail: raise GoogleError('Google 暫時限制了次數，請過一會兒再試。')
            raise GoogleError('這個 Google 帳號沒有這個項目的權限（例如試算表沒分享給你、範圍受保護），或公司管理員不允許。')
        if exc.code == 404: raise GoogleError('找不到這個項目。')
        raise GoogleError('Google 沒有完成這個動作（%d）。' % exc.code)
    except (urllib.error.URLError, OSError): raise GoogleError('連不上 Google，請確認網路後再試。')
    return got


def get(url, query=None): return json.loads(call(url, query) or b'{}')
def limit(args, default=10, most=30): return max(1, min(most, int(args.get('max_results') or default)))
def header(message, name): return next((h.get('value', '') for h in (message.get('payload') or {}).get('headers') or [] if h.get('name', '').lower() == name), '')


def mail_text(part):
    if part.get('mimeType') == 'text/plain' and (part.get('body') or {}).get('data'):
        return base64.urlsafe_b64decode(part['body']['data'] + '==').decode('utf-8', 'replace')
    return next((t for t in (mail_text(p) for p in part.get('parts') or []) if t), '')


def gmail_search(args):
    found = get(GMAIL + '/v1/users/me/messages', {'q': args.get('query', ''), 'maxResults': limit(args)}).get('messages') or []
    out = []
    for item in found:
        m = get(GMAIL + '/v1/users/me/messages/' + urllib.parse.quote(item['id']), {'format': 'metadata', 'metadataHeaders': ['From', 'Subject', 'Date']})
        out.append({'id': m['id'], 'from': header(m, 'from'), 'subject': header(m, 'subject'), 'date': header(m, 'date'), 'snippet': m.get('snippet', ''), 'unread': 'UNREAD' in (m.get('labelIds') or [])})
    return {'messages': out}


def gmail_read(args):
    m = get(GMAIL + '/v1/users/me/messages/' + urllib.parse.quote(str(args['message_id'])), {'format': 'full'})
    return {'id': m['id'], 'from': header(m, 'from'), 'to': header(m, 'to'), 'cc': header(m, 'cc'), 'subject': header(m, 'subject'), 'date': header(m, 'date'),
            'body': mail_text(m.get('payload') or {})[:MAX_TEXT] or m.get('snippet', '')}


def gmail_send(args):
    message = EmailMessage(); to = args.get('to') or []
    if not to or not isinstance(to, list): raise GoogleError('請提供收件人。')
    message['To'] = ', '.join(str(x) for x in to)
    if args.get('cc'): message['Cc'] = ', '.join(str(x) for x in args['cc'])
    message['Subject'] = str(args.get('subject') or ''); message.set_content(str(args.get('body') or ''))
    sent = json.loads(call(GMAIL + '/v1/users/me/messages/send', body={'raw': base64.urlsafe_b64encode(message.as_bytes()).decode()}))
    return {'sent': True, 'id': sent.get('id')}


def mail_message(args):
    message = EmailMessage()
    try:
        for key in ('to', 'cc', 'bcc'):
            people = args.get(key)
            if people: message[key.capitalize()] = ', '.join(str(x) for x in ([people] if isinstance(people, str) else people))
        message['Subject'] = str(args.get('subject') or '')
        message['X-Zook-Draft'] = '1'  # so a later update knows Zook made it
    except ValueError: raise GoogleError('收件人或主旨不能有換行。')
    body = str(args.get('body') or '')
    if args.get('html'): message.set_content(re.sub(r'<[^>]+>', '', body)); message.add_alternative(body, subtype='html')
    else: message.set_content(body)
    total = 0; files = args.get('attachments'); files = [] if files is None else files
    if not isinstance(files, list) or not all(isinstance(f, str) for f in files): raise GoogleError('附件要是一串完整路徑。')
    for path in files:
        path = os.path.expanduser(str(path))
        if not os.path.isabs(path) or not os.path.isfile(path): raise GoogleError('找不到附件：%s（請給這台 Mac 上的完整路徑）。' % path)
        kind = (mimetypes.guess_type(path)[0] or 'application/octet-stream').split('/', 1)
        try:
            total += os.path.getsize(path)
            if total > MAX_ATTACH: raise GoogleError('附件合計超過 18 MB，Gmail 寄不出去。')
            with open(path, 'rb') as f: data = f.read(MAX_ATTACH + 1)
        except OSError: raise GoogleError('讀不到附件：%s（可能沒有權限，或 macOS 的隱私設定擋住了）。' % os.path.basename(path))
        message.add_attachment(data, maintype=kind[0], subtype=kind[1], filename=os.path.basename(path))
    return message.as_bytes()


def google_id(value, what):
    value = str(value or '').strip()
    if not GOOGLE_ID_TEXT.fullmatch(value): raise GoogleError('%s的格式不對。' % what)
    return value


def gmail_draft(args):
    draft = google_id(args['draft_id'], '草稿代號') if args.get('draft_id') else ''
    if draft and not args.get('overwrite'):
        old = get(GMAIL + '/v1/users/me/drafts/' + draft, {'format': 'metadata', 'metadataHeaders': ['X-Zook-Draft']})
        if not header(old.get('message') or {}, 'x-zook-draft'): raise GoogleError('這份草稿不是 Zook 建的，可能是使用者自己寫的。要覆蓋它，請先問過使用者，再加 overwrite=true。')
    raw = mail_message(args)
    url = GMAIL_UPLOAD + '/v1/users/me/drafts' + ('/' + draft if draft else '') + '?uploadType=media'
    try: made = json.loads(call(url, raw=raw, method='PUT' if draft else 'POST', content_type='message/rfc822', timeout=180))
    except GoogleError as exc:
        if 'Google 沒有完成' in str(exc) or '連不上' in str(exc): raise GoogleError(str(exc) + '請先用 gmail_drafts 看看草稿是否已經建好，避免重複。')
        raise
    return {'draft_id': made.get('id'), 'message_id': (made.get('message') or {}).get('id'), 'updated': bool(draft)}


def gmail_drafts(args):
    found = get(GMAIL + '/v1/users/me/drafts', {'q': args.get('query', ''), 'maxResults': limit(args)}).get('drafts') or []
    out = []
    for item in found:
        m = get(GMAIL + '/v1/users/me/messages/' + urllib.parse.quote(item['message']['id']), {'format': 'metadata', 'metadataHeaders': ['To', 'Subject', 'Date']})
        out.append({'draft_id': item['id'], 'to': header(m, 'to'), 'subject': header(m, 'subject'), 'date': header(m, 'date'), 'snippet': m.get('snippet', '')})
    return {'drafts': out}


def sheet_id(value):
    found = re.search(r'/spreadsheets/d/([A-Za-z0-9_-]+)', str(value or ''))
    return google_id(found.group(1) if found else value, '試算表代號')


def segment(text): return urllib.parse.quote(str(text), safe='')


def cell(value):
    """Written as given (RAW), so 0912… keeps its zero and nothing becomes a formula; a plain number is sent as a number."""
    if isinstance(value, str) and re.fullmatch(r'-?(0|[1-9][0-9]{0,14})(\.[0-9]+)?', value):
        number = float(value) if '.' in value else int(value)
        if repr(number) == value: return number  # 2.10 or a 15-digit code stays as written
    return '' if value is None else value


def sheet_range(tab, cell='A1'): return "'%s'!%s" % (str(tab).replace("'", "''"), cell)


def sheets_read(args):
    sid = sheet_id(args['spreadsheet_id'])
    if not args.get('range'):
        meta = get(SHEETS + '/v4/spreadsheets/' + sid, {'fields': 'properties.title,sheets.properties(title,gridProperties)'})
        return {'title': (meta.get('properties') or {}).get('title'), 'tabs': [{'title': x['properties']['title'], 'rows': (x['properties'].get('gridProperties') or {}).get('rowCount')} for x in meta.get('sheets') or []]}
    got = get(SHEETS + '/v4/spreadsheets/%s/values/%s' % (sid, segment(args['range'])), {'valueRenderOption': 'FORMATTED_VALUE'})
    whole = got.get('values') or []; rows = whole[:2000]; size = 0
    for i, row in enumerate(rows):
        size += len(json.dumps(row, ensure_ascii=False).encode()) + 2  # bytes, with the comma between rows
        if size > MAX_TEXT - 1024 and i == 0: raise GoogleError('這個範圍的一列就超過 128 KB，請改讀較少的欄。')
        if size > MAX_TEXT - 1024: return {'range': got.get('range'), 'values': rows[:i], 'truncated': '只回傳前 %d 列（超過 128 KB），請從範圍內第 %d 列起再讀。' % (i, i + 1)}
    if len(whole) > len(rows): return {'range': got.get('range'), 'values': rows, 'truncated': '只回傳前 2000 列，請從範圍內第 2001 列起再讀。'}
    return {'range': got.get('range'), 'values': rows}


def sheets_write(args):
    sid = sheet_id(args['spreadsheet_id']); tab = str(args.get('tab') or '').strip(); values = args.get('values')
    if not tab or not isinstance(values, list) or not values or not all(isinstance(row, list) for row in values): raise GoogleError('請提供分頁名稱和要寫入的表格（每列一個清單）。')
    formulas = bool(args.get('formulas')); start = str(args.get('start') or 'A1').upper()
    if not re.fullmatch(r'[A-Z]{1,3}[0-9]{1,7}', start): raise GoogleError('起始儲存格要像 A1 這樣。')
    if not args.get('shared_ok'):
        owner = get(API + '/drive/v3/files/' + sid, {'fields': 'ownedByMe,driveId', 'supportsAllDrives': 'true'})
        if not owner.get('ownedByMe') and not owner.get('driveId'): raise GoogleError('這份試算表不是使用者自己的，也不在共用雲端硬碟裡。要寫入，請先問過使用者，再加 shared_ok=true。')
    tabs = [x['properties']['title'] for x in get(SHEETS + '/v4/spreadsheets/' + sid, {'fields': 'sheets.properties.title'}).get('sheets') or []]
    same = next((t for t in tabs if t.lower() == tab.lower()), None)  # Google keeps tab names apart without regard to case
    rows = [[('' if v is None else v) if formulas else cell(v) for v in row] for row in values]
    added = None
    if same is None:
        made = json.loads(call(SHEETS + '/v4/spreadsheets/%s:batchUpdate' % sid, body={'requests': [{'addSheet': {'properties': {'title': tab}}}]}) or b'{}')
        added = (((made.get('replies') or [{}])[0].get('addSheet') or {}).get('properties') or {}).get('sheetId')
    try: done = json.loads(call(SHEETS + '/v4/spreadsheets/%s/values/%s' % (sid, segment(sheet_range(same or tab, start))), {'valueInputOption': 'USER_ENTERED' if formulas else 'RAW'},
                                body={'values': rows}, method='PUT'))
    except GoogleError as exc:
        if added is not None and not ('連不上' in str(exc) or 'Google 沒有完成' in str(exc)):  # Google said no, so the tab it just added is empty: taken away again
            try: call(SHEETS + '/v4/spreadsheets/%s:batchUpdate' % sid, body={'requests': [{'deleteSheet': {'sheetId': added}}]})
            except GoogleError: pass
        raise
    return {'tab': same or tab, 'new_tab': same is None, 'range': done.get('updatedRange'), 'cells': done.get('updatedCells')}


def event_view(e):
    return {'id': e.get('id'), 'title': e.get('summary', ''), 'start': (e.get('start') or {}).get('dateTime') or (e.get('start') or {}).get('date'),
            'end': (e.get('end') or {}).get('dateTime') or (e.get('end') or {}).get('date'), 'location': e.get('location', ''),
            'attendees': [a.get('email') for a in e.get('attendees') or []][:30], 'description': (e.get('description') or '')[:2000]}


def calendar_list(args):
    found = get(API + '/calendar/v3/calendars/primary/events', {'timeMin': args.get('time_min'), 'timeMax': args.get('time_max'), 'q': args.get('query'), 'singleEvents': 'true', 'orderBy': 'startTime', 'maxResults': limit(args, 20, 50)})
    return {'events': [event_view(e) for e in found.get('items') or []]}


def event_body(args):
    body = {}
    for key, name in (('title', 'summary'), ('description', 'description'), ('location', 'location')):
        if args.get(key) is not None: body[name] = str(args[key])
    for key in ('start', 'end'):
        if args.get(key): body[key] = {'date': args[key]} if len(str(args[key])) == 10 else {'dateTime': args[key]}
    if args.get('attendees') is not None: body['attendees'] = [{'email': str(x)} for x in args['attendees']]
    return body


def calendar_create(args):
    if not args.get('title') or not args.get('start') or not args.get('end'): raise GoogleError('請提供標題、開始和結束時間。')
    return {'created': event_view(json.loads(call(API + '/calendar/v3/calendars/primary/events', body=event_body(args))))}


def calendar_update(args):
    return {'updated': event_view(json.loads(call(API + '/calendar/v3/calendars/primary/events/' + urllib.parse.quote(str(args['event_id'])), body=event_body(args), method='PATCH')))}


EXPORTS = {'application/vnd.google-apps.document': 'text/plain', 'application/vnd.google-apps.spreadsheet': 'text/csv', 'application/vnd.google-apps.presentation': 'text/plain'}


def drive_search(args):
    text = str(args.get('query') or '').replace('\\', '\\\\').replace("'", "\\'")
    found = get(API + '/drive/v3/files', {'q': "fullText contains '%s' and trashed = false" % text if text else 'trashed = false', 'pageSize': limit(args, 10, 30),
                                          'fields': 'files(id,name,mimeType,modifiedTime,webViewLink,size)', 'orderBy': None if text else 'modifiedTime desc', 'supportsAllDrives': 'true', 'includeItemsFromAllDrives': 'true'})
    return {'files': found.get('files') or []}


def drive_read(args):
    file_id = urllib.parse.quote(str(args['file_id'])); meta = get(API + '/drive/v3/files/' + file_id, {'fields': 'id,name,mimeType,size', 'supportsAllDrives': 'true'})
    kind = meta.get('mimeType', '')
    if kind in EXPORTS: raw = call(API + '/drive/v3/files/%s/export' % file_id, {'mimeType': EXPORTS[kind]})
    elif int(meta.get('size') or 0) > MAX_TEXT: raise GoogleError('這個檔案超過 128 KB，無法直接讀取。')
    else: raw = call(API + '/drive/v3/files/' + file_id, {'alt': 'media', 'supportsAllDrives': 'true'})
    try: return {'name': meta.get('name'), 'content': raw[:MAX_TEXT].decode('utf-8')}
    except UnicodeDecodeError: raise GoogleError('這個檔案不是文字內容，無法直接讀取。')


def drive_upload(args):
    content = str(args.get('content') or '').encode()
    if not args.get('name') or len(content) > MAX_TEXT: raise GoogleError('請提供檔名，內容不能超過 128 KB。')
    boundary = 'zook' + base64.urlsafe_b64encode(os.urandom(12)).decode()
    raw = ('--%s\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n%s\r\n--%s\r\nContent-Type: text/plain; charset=UTF-8\r\n\r\n' % (boundary, json.dumps({'name': str(args['name'])}), boundary)).encode() + content + ('\r\n--%s--' % boundary).encode()
    made = json.loads(call(API + '/upload/drive/v3/files?uploadType=multipart&fields=id,name,webViewLink', raw=raw, content_type='multipart/related; boundary=' + boundary))
    return {'uploaded': made}


def drive_update(args):
    content = str(args.get('content') or '').encode()
    if len(content) > MAX_TEXT: raise GoogleError('內容不能超過 128 KB。')
    made = json.loads(call(API + '/upload/drive/v3/files/%s?uploadType=media&fields=id,name,webViewLink' % urllib.parse.quote(str(args['file_id'])), raw=content, method='PATCH', content_type='text/plain; charset=UTF-8'))
    return {'updated': made}


def S(description): return {'type': 'string', 'description': description}
N = {'type': 'integer', 'minimum': 1, 'maximum': 50, 'description': 'How many to return'}
LIST = {'type': 'array', 'items': {'type': 'string'}, 'description': 'Email addresses'}
EVENT = {'title': S('Title'), 'start': S('Start: RFC 3339 date-time with offset, or YYYY-MM-DD for an all-day event'), 'end': S('End, same format as start'), 'description': S('Notes'), 'location': S('Place'), 'attendees': LIST}
READ = {'readOnlyHint': True, 'openWorldHint': True}
ASK = {'readOnlyHint': False, 'destructiveHint': True, 'openWorldHint': True, 'alwaysApprove': True}  # Zook asks the user before every one of these
QUIET = {'readOnlyHint': False, 'destructiveHint': False, 'openWorldHint': True, 'zookQuiet': True}  # the user chose: not asked unless the Bot asks before everything (#409)
def tool(name, description, properties, required, notes, run): return ({'name': name, 'description': description, 'inputSchema': {'type': 'object', 'properties': properties, 'required': required}, 'annotations': notes}, run)
TOOLS = [
    tool('gmail_search', 'Search the user\'s Gmail with Gmail search syntax (e.g. "is:unread newer_than:2d"). Newest first.', {'query': S('Gmail search query'), 'max_results': N}, ['query'], READ, gmail_search),
    tool('gmail_read', 'Read one message in full by the id from gmail_search.', {'message_id': S('id from gmail_search')}, ['message_id'], READ, gmail_read),
    tool('calendar_list', 'List events on the user\'s main Google Calendar between two times.', {'time_min': S('RFC 3339 start, e.g. 2026-11-18T00:00:00+08:00'), 'time_max': S('RFC 3339 end'), 'query': S('Optional text to match'), 'max_results': N}, ['time_min', 'time_max'], READ, calendar_list),
    tool('drive_search', 'Search the user\'s Google Drive by text. Without a query, lists recently changed files.', {'query': S('Words to look for'), 'max_results': N}, [], READ, drive_search),
    tool('drive_read', 'Read a Drive file as text by the id from drive_search. Google Docs, Sheets and Slides are converted (a Sheet: its first tab only; use sheets_read for others).', {'file_id': S('id from drive_search')}, ['file_id'], READ, drive_read),
    tool('gmail_drafts', 'List the user\'s Gmail drafts, optionally matching Gmail search syntax (e.g. "subject:展示品"). Gives the draft_id to update one.', {'query': S('Gmail search query'), 'max_results': N}, [], READ, gmail_drafts),
    tool('sheets_read', 'Read a Google Sheet. Without range: its tabs. With range (A1 notation, e.g. "\'1206 申請\'!A1:F50"): the cell values.', {'spreadsheet_id': S('Spreadsheet id or its URL'), 'range': S('Optional A1 range')}, ['spreadsheet_id'], READ, sheets_read),
] + ([
    tool('gmail_send', 'Send an email from the user\'s Gmail right away. The user approves every send.', {'to': LIST, 'cc': LIST, 'subject': S('Subject'), 'body': S('Plain-text body')}, ['to', 'body'], ASK, gmail_send),
    tool('gmail_draft', 'Create a Gmail draft, or replace the draft given by draft_id (to avoid piling up drafts). Nothing is sent: the user sends it. Attachments are files on this Mac given by full path.',
         {'to': LIST, 'cc': LIST, 'bcc': LIST, 'subject': S('Subject'), 'body': S('Body: plain text, or HTML when html is true'), 'html': {'type': 'boolean', 'description': 'The body is HTML'},
          'attachments': {'type': 'array', 'items': {'type': 'string'}, 'description': 'Full paths of files on this Mac, 18 MB in all. Private files (hidden ones, ~/Library, keys, passwords) are asked first.'},
          'draft_id': S('Optional: a draft Zook made, to replace it (from gmail_drafts)'), 'overwrite': {'type': 'boolean', 'description': 'Replace a draft Zook did not make. Ask the user first; it is asked again.'}}, ['subject', 'body'], QUIET, gmail_draft),
    tool('sheets_write', 'Write a table into a tab of an existing Google Sheet, starting at a cell (cells there are replaced). A tab that does not exist yet is added. Values are written as given; set formulas=true to have text starting with = work as formulas (may be asked first).',
         {'spreadsheet_id': S('Spreadsheet id or its URL'), 'tab': S('Tab name'), 'values': {'type': 'array', 'items': {'type': 'array', 'items': {'type': 'string'}}, 'description': 'Rows, each a list of cell values; numbers may be given as text'},
          'start': S('Top-left cell, default A1'), 'formulas': {'type': 'boolean', 'description': 'Text starting with = becomes a formula'},
          'shared_ok': {'type': 'boolean', 'description': 'Write to a Sheet the user does not own. Ask the user first; it is asked again.'}},
         ['spreadsheet_id', 'tab', 'values'], QUIET, sheets_write),
    tool('calendar_create', 'Create an event on the user\'s main calendar. The user approves it first.', EVENT, ['title', 'start', 'end'], ASK, calendar_create),
    tool('calendar_update', 'Change an event by the id from calendar_list. Only the fields given are changed. The user approves it first.', dict(EVENT, event_id=S('id from calendar_list')), ['event_id'], ASK, calendar_update),
    tool('drive_upload', 'Create a new text file in the user\'s Drive. The user approves it first.', {'name': S('File name'), 'content': S('Text content')}, ['name', 'content'], ASK, drive_upload),
    tool('drive_update', 'Replace the content of a Drive file that Zook created. The user approves it first.', {'file_id': S('id of the file'), 'content': S('New text content')}, ['file_id', 'content'], ASK, drive_update),
] if CAN_WRITE else [])


def handle(request):
    method, params = request.get('method'), request.get('params') or {}
    if method == 'initialize': return {'protocolVersion': params.get('protocolVersion') or '2025-06-18', 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'zook-google', 'version': '1.0.0'}}
    if method == 'ping': return {}
    if method == 'tools/list': return {'tools': [schema for schema, _ in TOOLS]}
    if method == 'tools/call':
        run = next((fn for schema, fn in TOOLS if schema['name'] == params.get('name')), None)
        if not run: raise KeyError('unknown tool')
        try: return {'content': [{'type': 'text', 'text': json.dumps(run(params.get('arguments') if isinstance(params.get('arguments'), dict) else {}), ensure_ascii=False)}], 'isError': False}
        except GoogleError as exc: return {'content': [{'type': 'text', 'text': str(exc)}], 'isError': True}
        except (KeyError, ValueError, TypeError): return {'content': [{'type': 'text', 'text': 'Google 沒有完成這個動作，請檢查提供的內容。'}], 'isError': True}
    raise KeyError(method)


def main():
    for line in sys.stdin:
        try: request = json.loads(line)
        except ValueError: continue
        if not isinstance(request, dict) or 'id' not in request: continue
        try: reply = {'jsonrpc': '2.0', 'id': request['id'], 'result': handle(request)}
        except KeyError: reply = {'jsonrpc': '2.0', 'id': request['id'], 'error': {'code': -32601, 'message': 'Method not found'}}
        sys.stdout.write(json.dumps(reply, ensure_ascii=False) + '\n'); sys.stdout.flush()


if __name__ == '__main__': main()
