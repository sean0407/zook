# -*- coding: utf-8 -*-
import re, time, unittest
from pathlib import Path

source = (Path(__file__).resolve().parents[1] / 'backend/zook/parsing.py').read_text(encoding='utf-8')
space = {'re': re}
exec(source[source.index('_SECRET_VALUE = '):source.index('def native_action')], space)
hide = space['hide_command_secrets']


# The rules as they were in 0.25.106, kept as they are: whatever they hid must stay hidden.
OLD_VALUE = r"""(?:\\?"(?:[^"\\]|\\[^"])*\\?"|'[^']*'|[^\s"'&]+)"""
OLD_NAME = r'[a-z0-9_-]*(?:token|secret|password|passwd|pwd|api[_-]?key|access[_-]?key|private[_-]?key|credential)[a-z0-9_-]*'
OLD_RULES = (
    (re.compile(r"""(?i)(authorization\\?["']?\s*[:=]\s*\\?["']?)[^"'\\\n]+"""), r'\1[redacted]'),
    (re.compile(r'(?i)(\bbearer\s+)[a-z0-9._~+/=-]{8,}'), r'\1[redacted]'),
    (re.compile(r'\b(?:sk|pk|rk|xai|ghp|gho|ghs|github_pat|glpat|hf|xox[abprs])[-_][-_A-Za-z0-9]{10,}|\bAIza[-_A-Za-z0-9]{12,}|\bAKIA[0-9A-Z]{12,}|\beyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{4,}'), '[redacted]'),
    (re.compile(r'(?i)(://[^/\s:@]+:)[^/\s@]+@'), r'\1[redacted]@'),
    (re.compile(r"""(?i)((?:^|\s)(?:-u|--user)[= ]+["']?[^\s:"']+:)[^\s"']+"""), r'\1[redacted]'),
    (re.compile(r'(?i)(\bsshpass\s+-p\s*)\S+'), r'\1[redacted]'),
    (re.compile(r'(?i)(\b(?:mysql|mysqldump|mariadb)\b[^|;&\n]*?\s-p)(?=\S)\S+'), r'\1[redacted]'),
    (re.compile(r'(?i)([?&][a-z0-9_-]*(?:key|token|secret|sig|signature|auth|password)[a-z0-9_-]*=)[^&\s"\']+'), r'\1[redacted]'),
    (re.compile(r'(?i)(--?(?:password|passwd|pass|token|secret|api-?key)[= ]+)' + OLD_VALUE), r'\1[redacted]'),
    (re.compile(r"""(?i)(""" + OLD_NAME + r"""\\?["']?\s*[=:]\s*)""" + OLD_VALUE), r'\1[redacted]'),
)


def old_hide(text):
    for pattern, replacement in OLD_RULES: text = pattern.sub(replacement, text)
    return text


FAKES = ('FAKEfake1', '123456:FAKEfake1', '12345.FAKEfake1', '1,2FAKEfake1', '12;FAKEfake1', '12)FAKEfake1', '12\\FAKEfake1', '12。FAKEfake1', '12345678FAKE', '-FAKEfake1', '/+FAKEfake1==', '$FAKEfake1!', '=FAKEfake1', '密FAKEfake1', '2024-FAKEfake1')
NAMES = ('token', 'TOKENS', 'bot_tokens', 'access_tokens', 'max_tokens_key_token', 'my-secret-name', 'password', 'DB_PASSWD', 'pwd', 'api_key', 'API-KEY', 'apikey', 'x_access_key_id', 'private-key', 'credentials', 'client_secret', 'token_token_token', '_token', '-token', '使用者token')
SEPS = ('=', ': ', ':', ' = ', '\n=\n', '\\": \\"', '": "')
QUOTES = (('', ''), ('"', '"'), ("'", "'"), ('\\"', '\\"'), ('"x ', ' y"'))
AROUND = (('', ''), ('設定 ', ' 結束'), ('金鑰：', '，請保管'), ('密碼是 ', ''), ('{"', '"}'), ('key: ', ' key'), ('cookie: a=1; ', '; b=2'), ('?a=1&', '&b=2'), ('a.', ')'), ('mysql -D mysql_prod ', ' -h mysql1'))


def cases():
    for before, after in AROUND:
        for fake in FAKES:
            for name in NAMES:
                for sep in SEPS:
                    for left, right in QUOTES: yield before + name + sep + left + fake + right + after
            for form in ('mysql -p%s', 'mysql -D mysql_prod -p%s', 'mysql -h mysql1.internal -p%s db', 'mysql -h mysql.host -p%s', 'mysql-client mysql -u root -p%s', 'mysqldump --opt mariadb_x -p%s', 'mariadb -h mysqldump.x -p%s', 'sshpass -p %s ssh x', 'sshpass  -p%s',
                         'curl -u me:%s x', 'curl --user "me:%s" x', '-u  ==me:%s', '--user=me:%s', 'https://me:%s@x.io/a', 'Authorization: %s', '"authorization": "Basic %s"', 'authorization=\\"%s\\"', 'Bearer %s99', 'bearer  %s99', '?key=%s', '&my_sig_x=%s', '?signature=%s&a=1', '?x-auth-y=%s',
                         '--password %s', '--pass=%s', '-token "%s"', '--api-key  \'%s\'', '--secret==%s', 'sk-%s-abcdefghij', 'xoxb-1-%s-abcdef', 'AIza%s-abcdefghijk', 'AKIAFAKEFAKEFAKE1', 'eyJabc-FAKEfake.eyJabcFAKEfake.FAKEfake1', 'x-eyJabcFAKEfake.abcFAKEfake.FAKEfake1', 'ghp_%sabcdefghij'):
                yield before + form.replace('%s', fake) + after


class CommandSecrets(unittest.TestCase):
    def test_whatever_was_hidden_before_still_is(self):
        held, lost = 0, []
        for text in cases():
            if old_hide(text).count('FAKE') >= text.count('FAKE'): continue
            held += 1
            if hide(text).count('FAKE') > old_hide(text).count('FAKE'): lost.append(text)
        self.assertGreater(held, 50000); self.assertEqual((len(lost), lost[:15]), (0, []))

    def test_a_quoted_value_after_a_chinese_name_is_hidden_whole(self):
        self.assertNotIn('FAKE', hide('金鑰：API_KEY="FAKEfake1"')); self.assertNotIn('FAKE', hide('密碼：password: "FAKE fake"'))

    def test_every_rule_takes_time_in_step_with_the_length(self):
        for word in ('Cookie:', 'cookie: ', 'cookie: a', 'set-cookie:', 'authorization:', 'authorization ', 'bearer ', 'bearer', 'sk-', 'AIza', 'AKIA', 'ya29.', 'eyJ-', 'eyJabcdefgh.', '://a:', '://', '-u ', '-u a', '--user=', ' -u =', 'sshpass -p ', 'sshpass ', 'mysql ', 'mysql', 'mysql_',
                     'mysql -', 'mysqldump mariadb ', '?key_', '?key', '&token_', '--token', '--token ', '--pass=', 'key:', 'key: 1', 'key=a', 'key_', '密碼：', '密碼 ', '金鑰是', 'token_', 'token', 'token=', 'token="', "token='", 'token: \\"', 'tokens', 'tokens=1', 'tokens: 1,', 'api_key ', '"', '\\', ' ', '\n', '=', '-', 'a'):
            took = []
            for size in (25000, 50000, 100000):
                began = time.perf_counter(); hide((word * size)[:size]); took.append(time.perf_counter() - began)
            self.assertLess(took[-1], .5, (word, took))
            if took[-1] > .05: self.assertLess(took[-1] / took[0], 9, (word, took))  # four times as long: about four times, never sixteen

    def test_secrets_are_hidden(self):
        for text, secret in (('curl -H "Authorization: Bearer abcdef1234567890" https://x.io', 'abcdef1234567890'), ('export OPENAI_API_KEY=sk-abcdefghijklmnop1234', 'sk-abcdefghijklmnop1234'),
                             ('git clone https://me:hunter2pass@github.com/a/b', 'hunter2pass'), ('mysql --password=topsecret1 db', 'topsecret1'), ('TOKEN=plainvalue123 ./run.sh', 'plainvalue123'),
                             ('mysql --password "hunter2x" db', 'hunter2x'), ("tool --token 'abc12345'", 'abc12345'), ('tool --api-key "abc12345"', 'abc12345'), ('curl -u admin:hunter2x https://x.io', 'hunter2x'),
                             ('sshpass -p hunter2x ssh me@host', 'hunter2x'), ('mysql -phunter2x db', 'hunter2x'), ('curl -d "{\\"password\\":\\"hunter2x\\"}" x.io', 'hunter2x'), ('curl "https://x.io/a?key=abc12345&b=1"', 'abc12345'),
                             ('Cookie: session=FAKEfake1; theme=x', 'FAKEfake1'), ('key: FAKEfake1234', 'FAKEfake1234'), ('key=FAKEFAKEFAKEFAKEFAKEFAKE', 'FAKEFAKE'), ('ya29.FAKEfake-1234567', 'FAKEfake'), ('密碼：FAKEfake1', 'FAKEfake1'),
                             ('my_token_name: FAKEfake1', 'FAKEfake1'), ('password: 12345678', '12345678'), ('mysql -h mysql.host -phunter2x', 'hunter2x'), ('https://x.io/a?page=2&api_key=FAKEfake1', 'FAKEfake1'),
                             ('echo hf_abcdefghijklmnop', 'hf_abcdefghijklmnop'), ('echo AKIAABCDEFGHIJKLMNOP', 'AKIAABCDEFGHIJKLMNOP'), ('echo eyJhbGciOiJI.eyJzdWIiOiIx.abcdefgh', 'eyJhbGciOiJI'),
                             ('PASSWORD="correct horse battery" ./run', 'horse battery'), ('curl -H "Authorization: ApiKey abc123def" x.io', 'abc123def')):
            self.assertNotIn(secret, hide(text), text)

    def test_ordinary_commands_stay_readable(self):
        for text in ('max_tokens: 4096', '"max_tokens": 4096,', 'input_tokens=1,200', '(max_tokens: 4096)', '用了 total_tokens: 4096， 不多', 'https://x.io/' + 'a-long-path/' * 60 + '?page=2&sort=name#part', '密碼：請自行設定', 'primary key: id', 'cookie: 說明', 'git status', 'ls -la /Users/me/Documents', 'python3 tests/run.py --verbose', 'ssh -p 2222 me@host', 'grep -u foo bar.txt', 'mysql -h db -u root'): self.assertEqual(hide(text), text)


if __name__ == '__main__': unittest.main()
