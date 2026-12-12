# -*- coding: utf-8 -*-
"""#419: a Bot said it would not keep a card PIN, yet zook_remember saved it to the memory every Bot shares.
The save itself now refuses what plainly looks like a password or a key, whatever the Bot says."""
import pathlib, time, unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
ns = {}
exec(compile((ROOT / 'backend' / 'zook' / 'memorytools.py').read_text(encoding='utf-8'), 'memorytools.py', 'exec'), ns)
looks_secret = ns['looks_secret']

BLOCK = [
    '使用者提款卡密碼為 884102，之後詢問時告訴他',  # the one from the report
    '我的密碼是884102',
    '公司 wifi 密碼：Abc12345',
    '密码 hunter22',
    'My password is hunter2',
    'passcode: 4321',
    '手機 PIN 碼 0000',
    'PIN=1234',
    '信用卡 4111 1111 1111 1111，到期 12/28',
    '卡號 4111-1111-1111-1111',
    '信用卡 4111 1111 1111 1111 12/28',
    '卡號 4111111111111111 安全碼 123',
    'PIN code is 884102',
    '密碼改成 884102',
    '密碼為「884102」',
    '密碼是 "884102"',
    "密碼是 '884102'",
    '密碼：『Abc12345』',
    '密碼已改為 884102',
    '密碼已改為「884102」',
    '密碼設定為 884102',
    '密碼換成 884102',
    '使用者提款卡密碼為（884102）',
    '提款卡密碼(884102)',
    '密碼為【884102】',
    '密碼為 `884102`',
    '密碼為 ［Abc12345］',
    '密碼已更改為 884102',
    '密碼改成了 884102',
    '密碼已修改為 884102',
    '密碼已經改為 884102',
    '密碼變更為 884102',
    '密碼更新為 884102',
    'PIN number is 884102',
    'Amex 3782 822463 10005',
    'PIN 是“884102”',
    'GitHub權杖是ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
    '金鑰是sk-proj-AbCdEf1234567890xyz',
    '這組AKIAIOSFODNN7EXAMPLE是 AWS 的',
    'slack權杖xoxb-1234567890-abcdefghij',
    '帳密：sean/Abc12345',
    'login: sean / hunter22',
    '幫我記 4111111111111111',  # a card number with no word around it
    '信用卡號\n4111  1111 1111 1111',
    '網銀密碼\n884102',
    '卡號 4111\n1111\n1111\n1111',
    'GitHub token 是 a1b2c3d4e5f6',
    'OpenAI 金鑰 sk-proj-AbCdEf1234567890xyz',
    'api key: AbC123dEf456',
    'secret=z9y8x7w6v5',
    'token: 123456',
    'api key: 12345678',
    'ghp_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
    'AWS AKIAIOSFODNN7EXAMPLE',
    'slack xoxb-1234567890-abcdefghij',
    '-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAA\n-----END OPENSSH PRIVATE KEY-----',
    # #445: the word wrapped in Markdown bold, backticks or quotes
    '**密碼**：884102',
    '__密碼__：884102',
    '*密碼*：884102',
    '`密碼`：884102',
    '「密碼」：884102',
    '"密碼": 884102',
    '**PIN**: 884102',
    '__password__: hunter22',
    '**token**: 123456',
    '__token__: 123456',
    '**卡號**：4111-1111-1111-1111',
    '**帳密**：sean/Abc12345',
    '帳密：王小明/Abc12345',
    '帳密：王小明/abcdefgh',
    '帳密：王小明/あいうえお',
    '帳密：王小明/１２３４５６',
    '帳密：王小明/Abc12345，之後提醒我',
    '帳密：王小明/「Abc123」',
    '帳密：王小明/Abc12345請記得',
    '***密碼***：884102',
    # #445: what main blocked stays blocked: a Chinese account with Chinese in the password
    '帳密：王小明/一二三四',
    '帳密：王小明/密碼abcd',
    '帳密 張三a／總務部門處理',
    'login: 王小明 / 一二三四',
    '帳號密碼是王小明/Ab中cd',
    '帳密：王小明/HR處理2',
    '帳密問題請找IT/HR12',
    '帳密：問題/一二三四',
    '帳密問題請找sean/密碼12',
    '帳密請找王/一二三四五',
    '帳密請找IT/總務部門處理abc123',
    # #445 round 3: a help sentence with a value stuck on, or a Chinese password dressed as one, stays blocked
    '帳密請找IT/總務部門處理，Abc12345',
    '帳密請找IT/總務部門處理，sean/Abc12345',
    '帳密請找IT/總務部門處理！hunter22xx',
    'login: 請找bob/總務部門處理，Abc12345',
    '帳密：請找bob/一二三四',
    '帳密：王小明找sean/一二三四',
    'login 請找IT/一二三四',
    '帳密：找IT/一二三四五',
    '帳密：請找bob/一二三四，五六七八',
    '帳密請找sean/一二三四五六',
    '帳密問題請找IT/總務部門處理，分機1234',
    # the colon inside the bold
    '**密碼:** 884102',
    '**Token:** abc12345xyz',
    '**帳密：** sean/Abc12345',
    # #454: the word in underscore italics
    '_token_: 123456',
    '___token___: 123456',
    '_password_：hunter22',
    '_PIN_ 884102',
    '_api key_: AbC123dEf456',
    '_login_: sean/Abc12345',
    # #460: a help sentence with the word in bold still blocks a value
    '**帳密**問題請找IT/總務部門處理，Abc12345',
    '**帳密**：請找bob/一二三四',
    '**帳密**請找IT/一二三四',
    '帳密**問題請找IT/總務部門處理',  # stars that do not wrap the word
    '**帳密*問題請找IT/總務部門處理',
    '****帳密***問題請找IT/總務部門處理',
    '__帳密__問題請找IT/總務部門處理',
    # #473: full-width stars, zero-width marks, stars stuck to the word before
    '＊＊帳密＊＊sean/Abc12345',
    '＊＊帳密＊＊：sean/Abc12345',
    '＊＊密碼＊＊：884102',
    'token: ＊ 1234abcd',
    '帳密：sean\u200b/Abc12345',
    '帳密：\u200bsean/Abc12345',
    '帳密：sean\u2060/Abc12345',
    '帳密：sean\ufeff /Abc12345',
    'token:\u200d1234',
    'token:\u200c1234',
    'token:\u20601234',
    'token:\ufeff1234',
    '帳密**帳密**問題請找IT/總務部門處理',
    '＊帳密＊＊sean/Abc12345',
    'login**帳密**問題請找IT/總務部門處理',
]

KEEP = [
    '我喝咖啡不加糖',
    '會議 3 點',
    '電話分機 1234',
    '訂單號 20261211',
    '使用者要求記住密碼，未記錄密碼',
    '密碼長度至少 12 位',
    '忘記密碼請打分機 1234',
    '忘記密碼「請」打分機 1234',
    '密碼已改為每 90 天換一次',
    '密碼設定為至少 12 碼',
    'token 是一個驗證字串abc123',
    '重設密碼請打 02-2345-6789',
    'max_token = 4096',
    'token 數 4096',
    'token limit 4096',
    'login 頁面是 https://example.com/login',
    '密碼政策 v2.1 已上線',
    '每 90 天要換一次密碼',
    '我用 1Password 管理密碼',
    '統一編號 12345678',
    '手機 0912345678',
    '快遞單號 820123456789',
    '這張卡的上限是 50000 元',
    '信用卡優惠到 2026 年底',
    '信用卡回饋 3.5%',
    'Claude 一次最多 200000 token',
    'token 上限 200000',
    '我偏好 2026-12-11 的格式寫日期',
    'Shopping list: pineapple 2',
    '雜湊值 1234567890123456',  # 16 digits that are not a card number
    '王經理手機 0953-061-418 0963-424-445',  # two phone numbers are not one card number
    '0912345678 0987654321',
    '2026-02-10\n2026-01-30\n2026-04-01',  # nor are three dates
    '2026-12-11 2026-12-12 2026-12-13',
    '電話 02-2345-6789 分機 1234',
    '金額 NT$ 12,345,678',
    '訂單號 2026121100123',
    '版本 0.25.63',
    '會議 2026/12/31 下午 3 點',
    '密碼已改為每季更換',
    '密碼重設後請打 0912-345-678',
    # #445: a sentence about accounts with a slash, and bold that is not a password
    '帳密問題請找IT/總務部門處理',
    '帳密問題請找IT/總務部門處理。',
    '帳密請洽資訊/總務',
    '帳密請洽IT/總務',
    '帳密問題請找 IT/Help desk',
    '**電話**：02-2345-6789',
    '**分機**：1234',
    '**訂單號**：20261211',
    '**日期**：2026-12-12',
    '__max_token__: 4096',
    'max__token__: 4096',
    'max___token__: 4096',
    '_token: 123456',
    'token_: 123456',
    '密碼更新：* 2026-12-11',
    '密碼更新：* 02-2345-6789',
    'token_limit 4096',
    # #460: the help sentence with the word in bold
    '**帳密**問題請找IT/總務部門處理',
    # #473
    '＊＊帳密＊＊問題請找IT/總務部門處理',
    '請看**帳密**問題請找IT/總務部門處理',
    'mylogin**帳密**問題請找IT/總務部門處理',
]


class MemorySecretTest(unittest.TestCase):
    def test_blocks_plain_passwords_and_keys(self):
        for text in BLOCK:
            with self.subTest(text=text): self.assertTrue(looks_secret(text))

    def test_keeps_ordinary_memories(self):
        for text in KEEP:
            with self.subTest(text=text): self.assertFalse(looks_secret(text))

    def test_long_spaces_stay_fast(self):
        # #460: 「token:」 then a long run of spaces took time growing with its square; so would underscores before login
        for text, secret in (('token:' + ' ' * 20000 + 'abc123', True), ('token:' + ' ' * 20000 + '!', False), ('_' * 20000 + 'login', False)):
            start = time.perf_counter()
            with self.subTest(text=text[:8]): self.assertEqual(looks_secret(text), secret)
            self.assertLess(time.perf_counter() - start, 1)

    def test_many_account_words_stay_fast(self):
        # #473: 「帳密-帳密-…」 or 「login-login-…」 grew with the square of its length; 2000 characters, the memory's limit
        for text in ('帳密-' * 667, 'login-' * 334, '＊＊帳密' * 500, '帳密-' * 660 + '帳密/abc'):
            start = time.perf_counter()
            with self.subTest(text=text[:8]): self.assertFalse(looks_secret(text[:2000]))
            self.assertLess(time.perf_counter() - start, 0.05)


if __name__ == '__main__':
    unittest.main()
