# 「忘掉…」 (#298): the memory page is a plain list and says to tell a Bot 「記住…／忘掉…」, so a Bot can also forget.
# Loaded by backend/server.py into one shared namespace.
#
# It forgets only what it may read (shared memory and its own), only in a turn the user sent (a schedule, trigger, script or another
# Bot cannot wipe what the user taught), and only one memory or the ones written exactly so; more than one that fits is asked back.
import re

FORGET_LIST = 5

# 「記住…」 refuses what plainly looks like a password or a key (#419): a Bot once said it would not keep a card PIN and saved it
# to shared memory anyway. Few, precise rules, so ordinary memories (an extension, an order number, a date) still save.
_EN = lambda w: r'(?<![A-Za-z])(?:%s)(?![A-Za-z])' % w
_GAP = r'\D{0,6}?'
SECRET_RES = [re.compile(p, re.I) for p in (
    # a password, PIN or card-number word, then 4+ digits or 6+ letters and digits with a digit in it
    r'(?:密碼|密码|卡號|卡号|%s)' % _EN(r'password|passwd|passcode|pin') + _GAP + r'(?:\d[\d \-]{2,}\d|(?=[A-Za-z!@#$%^&*_.\-]*\d)[A-Za-z0-9!@#$%^&*_.\-]{6,})',
    # a token, key or secret word, then 8+ letters and digits mixed (a bare number there is a count, not a key)
    r'(?:金鑰|密鑰|密钥|%s)' % _EN(r'token|api[ _-]?key|secret') + _GAP + r'(?=[\w\-]*\d)(?=[\w\-]*[A-Za-z])[\w\-]{8,}',
    # the same words written as a setting (「token: 123456」), whatever the value looks like
    r'(?:金鑰|密鑰|密钥|%s)' % _EN(r'token|api[ _-]?key|secret') + r'\s*[:=：]\s*(?=[\w\-]*\d)[\w\-]{4,}',
    r'(?<![\w-])sk-[\w\-]{16,}', r'(?<!\w)(?:gh[pousr]_|github_pat_)\w{20,}', r'(?<!\w)AKIA[0-9A-Z]{16}(?!\w)', r'(?<!\w)xox[abprs]-[\w\-]{10,}',
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----')]


def looks_secret(text):
    if any(r.search(text) for r in SECRET_RES): return True
    for run in re.findall(r'(?<!\d)\d(?:[\s\-]{0,2}\d){12,18}(?!\d)', text):  # 13–19 digits that pass the card checksum
        digits = [int(c) for c in run if c.isdigit()]
        if len(digits) >= 13 and sum(sum(divmod(d * 2, 10)) if i % 2 else d for i, d in enumerate(reversed(digits))) % 10 == 0: return True
    return False


def forget_tool(store, bot_id, runtime, origin):
    S = lambda d: {'type': 'string', 'description': d}
    def forget(args):
        text = ' '.join(str(args.get('content') or '').split())
        if not text: raise RuntimeError('請說要忘掉哪一則記憶。')
        if origin != 'user': raise RuntimeError('這個回合是由%s啟動的，不能刪除記憶。' % ORIGIN_NAMES.get(origin, '其他來源'))
        with store.lock:
            mems = store.data['memories']
            mine = [m for m in mems if not m.get('botId') or m.get('botId') == bot_id]
            same = [m for m in mine if ' '.join(m['content'].split()) == text]
            hits = same or [m for m in mine if text in ' '.join(m['content'].split())]
            if not hits: raise RuntimeError('找不到這則記憶。用記憶裡的原句或其中一段再試一次。')
            if len(hits) > 1 and not same:
                raise RuntimeError('有 %d 則記憶都符合，請用完整的一句：%s' % (len(hits), '；'.join('「%s」' % m['content'][:80] for m in hits[:FORGET_LIST])))
            gone = {id(m) for m in hits}
            mems[:] = [m for m in mems if id(m) not in gone]; store.save()
        return {'forgotten': [m['content'] for m in hits]}
    return (runtime._schema('zook_forget', 'Forget (delete) a long-term memory when the user asks you to. Give the memory\'s exact text, or a part that only one memory has.',
                            {'content': S('The memory to forget, as it is written')}, ['content'], False), forget, True)
