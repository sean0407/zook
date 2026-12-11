# 「忘掉…」 (#298): the memory page is a plain list and says to tell a Bot 「記住…／忘掉…」, so a Bot can also forget.
# Loaded by backend/server.py into one shared namespace.
#
# It forgets only what it may read (shared memory and its own), only in a turn the user sent (a schedule, trigger, script or another
# Bot cannot wipe what the user taught), and only one memory or the ones written exactly so; more than one that fits is asked back.
import re

FORGET_LIST = 5

# 「記住…」 refuses what plainly looks like a password or a key (#419): a Bot once said it would not keep a card PIN and saved it
# to shared memory anyway. Few, precise rules, so ordinary memories (an extension, an order number, a date) still save.
_W = lambda w: r'(?<![A-Za-z0-9_])(?:%s)(?![A-Za-z0-9_])' % w  # a whole word: max_token or 1Password is not one
# Between the word and its value, within 12, only marks, brackets, quotes, spaces or linking characters (「密碼已更改為（…）」
# 「PIN code is」); one ordinary verb or noun in between (「忘記密碼請打分機 1234」) and it is no password.
_GAP = (r'(?:[\s:：=＝,，.。、;；~～\-_()（）\[\]［］{}｛｝【】〔〕「」『』《》〈〉<>"\'`“”‘’]'
        r'|[為为是已更改成設设定置換换了修經经變变新碼码]|is|was|code|number){0,12}?')
_KEY = r'(?:金鑰|密鑰|密钥|%s)' % _W(r'token|api[ _-]?key|secret')
SECRET_RES = [re.compile(p, re.I) for p in (
    # a password, PIN or card-number word, then 4+ digits or 6+ letters and digits with a digit in it
    r'(?:密碼|密码|卡號|卡号|%s)' % _W(r'password|passwd|passcode|pin') + _GAP + r'(?:\d(?:[ \-]?\d){3,}|(?=[A-Za-z!@#$%^&*_.\-]*\d)[A-Za-z0-9!@#$%^&*_.\-]{6,})',
    # an account and its password together: 「帳密：sean/Abc12345」
    r'(?:帳密|账密|帳號密碼|账号密码|%s)' % _W(r'login') + _GAP + r'[\w.@\-]+\s*[/／]\s*\S{4,}',
    # a token, key or secret word, then 8+ letters and digits mixed (a bare number there is a count, not a key)
    _KEY + _GAP + r'(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{8,}',
    # the same words written as a setting (「token: 123456」), whatever the value looks like
    _KEY + r'\s*[:=：＝]\s*(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{4,}',
    # key formats; ASCII edges, since Python's \w counts Chinese and 「權杖是ghp_…」 must still match
    r'(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_\-]{16,}', r'(?<![A-Za-z0-9_])(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}',
    r'(?<![A-Za-z0-9_])AKIA[0-9A-Z]{16}(?![A-Za-z0-9_])', r'(?<![A-Za-z0-9_])xox[abprs]-[A-Za-z0-9_\-]{10,}',
    r'-----BEGIN [A-Z ]*PRIVATE KEY-----')]


def _luhn(digits):
    return sum(sum(divmod(int(d) * 2, 10)) if i % 2 else int(d) for i, d in enumerate(reversed(digits))) % 10 == 0


# a card number: 4-4-4-4 or 4-6-5 (spaces or hyphens) or 13–19 digits in a row, starting 3–6 and passing the checksum;
# what comes before or after it does not matter (「4111 1111 1111 1111 12/28」), and no two numbers are joined into one
CARD_RE = re.compile(r'(?<!\d)(?:\d{4}([ \-])\d{4}\1\d{4}\1\d{4}|\d{4}([ \-])\d{6}\2\d{5}|\d{13,19})(?!\d)')


def looks_secret(text):
    if any(r.search(text) for r in SECRET_RES): return True
    for m in CARD_RE.finditer(text):
        digits = re.sub(r'\D', '', m.group())
        if digits[0] in '3456' and _luhn(digits): return True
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
