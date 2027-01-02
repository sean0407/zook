#!/usr/bin/env python3
"""Local, authenticated Zook service. Python 3.9+, standard library only.

The code is in backend/zook/, one file per area. The files run in this order and share one namespace,
exactly as if they were a single file."""
import pathlib as _pathlib

for _part in ('clitable', 'core', 'datecheck', 'auditlog', 'chatfiles', 'recent', 'uploadkeep', 'accounts', 'agyhome', 'agykeychain', 'library', 'oauth', 'connkeys', 'dlmeter', 'catalog', 'outputs', 'xlsxcheck', 'pptxcheck', 'pdfcheck', 'mobile', 'phonenotice', 'groupfiles', 'officeview', 'sheetview', 'knowledge', 'knowsearch', 'groups', 'groupsaid', 'checkorder', 'splitorder', 'checkread', 'groupdeliver', 'triggers', 'sync', 'syncolder', 'schedview', 'errors', 'failures', 'stream', 'progress', 'stall', 'waiting', 'intake', 'paging', 'chatexport', 'compact', 'automation', 'choices', 'teams', 'latecard', 'intro', 'prepare', 'live', 'cursor', 'gate', 'scratch', 'browser', 'tasks', 'taskrun', 'taskcheck', 'taskplus', 'rounds', 'gitwork', 'resume', 'background', 'workerfile', 'scheduling', 'chatcommit', 'scheduleapproval', 'redonote', 'carry', 'memorytools', 'app', 'parsing', 'actwords', 'actlog', 'abilities', 'grokquota', 'sessions', 'routing', 'fields', 'upkeep', 'backupplus', 'foreign', 'remotekeep', 'stopall', 'usageview', 'usagewatch', 'quotasource', 'templates', 'myskills', 'httpio', 'handler'):
    _file = _pathlib.Path(__file__).with_name('zook') / (_part + '.py')
    exec(compile(_file.read_text(encoding='utf-8'), str(_file), 'exec'), globals())
