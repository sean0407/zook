# -*- coding: utf-8 -*-
"""What an approval card shows and when one is needed: a connector's content on the phone, shortened text said to be shortened, characters
that cannot be seen, a Skill's own program, and keys kept out of errors."""
import copy, importlib.util, json, os, sys, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'backend' / file)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


m = load('zook_cards_server', 'server.py')
runtime = load('zook_cards_runtime', 'runtime.py')
HIDDEN = '\u202e'


class PhoneCard(unittest.TestCase):
    def card(self, **more):
        approval = dict(dict(id='a', status='pending', category='external_write', label='slack_post_message', sourceLabel='Slack', name='zook_x', arguments={}), **more)
        return m.mobile_approvals(None, [dict(id='j', botId='b', status='running', approvals=[approval])], {'b': '小幫手'})[0]['text']

    def test_a_connectors_content_is_on_the_phone(self):
        text = self.card(arguments={'channel': '#all', 'text': '本週五下午三點開會', 'blocks': [{'title': '議程'}]})
        for word in ('Slack', '#all', '本週五下午三點開會', '議程'): self.assertIn(word, text)

    def test_long_content_says_there_is_more(self):
        text = self.card(arguments={'text': '字' * 5000})
        self.assertIn('請在 Mac 看', text); self.assertLess(len(text), 1500)
        self.assertIn('請在 Mac 看', self.card(arguments={'k%d' % i: 'v' for i in range(60)}))

    def test_what_is_too_deep_to_list_is_said(self):
        self.assertIn('請在 Mac 看', self.card(arguments={'a': {'b': {'c': {'d': {'e': {'f': '內容'}}}}}})); self.assertIn('請在 Mac 看', self.card(arguments={'a': [[[[[['內容']]]]]]}))

    def test_a_new_card_is_shown_from_its_first_line(self):
        view = (ROOT / 'ios/ZookMobile/Views/ChatView.swift').read_text(encoding='utf-8')
        self.assertIn('proxy.scrollTo("approval-" + card, anchor: .top)', view)
        self.assertIn('onChange(of: approvals.map(\\.id))', view); self.assertIn('now.first(where: { !before.contains($0) })', view)  # the one that is new, also when it takes another's place
        for line in view.splitlines():
            if 'onChange(of: messages.last' in line: self.assertIn('if approvals.isEmpty', line)  # does not move a card that is being read

    def test_a_skill_program_shows_what_runs(self):
        self.assertIn('build.py', self.card(name='zook_run_skill_helper', category='danger', arguments={'skill_id': 's', 'argv': ['python3', 'build.py']}))

    def test_a_card_with_its_own_sentence_stays_as_it_was(self):
        self.assertEqual(self.card(text='寄信給 a@example.com，主旨「hi」', arguments={'to': ['a@example.com'], 'subject': 'hi'}), '小幫手 想要寄信給 a@example.com，主旨「hi」')

    def test_a_shortened_sentence_is_whole_on_the_phone(self):
        args = {'to': ['a@example.com'], 'subject': 'hi', 'body': '字' * 100 + '最後一句'}
        self.assertIn('最後一句', self.card(text=m.describe_send('send_email', args), arguments=args))


class Shortened(unittest.TestCase):
    def test_mail(self):
        text = m.describe_send('send_email', {'to': ['a@example.com'], 'subject': '主' * 90, 'body': '內' * 100})
        self.assertIn('還有 10 字', text); self.assertIn('還有 20 字', text)
        self.assertNotIn('還有', m.describe_send('send_email', {'to': ['a@example.com'], 'subject': 'hi', 'body': '短'}))

    def test_schedule(self):
        with tempfile.TemporaryDirectory() as d:
            store = m.Store(Path(d)); bot = dict(id='b1', name='小幫手'); store.data['bots'].append(bot)
            args = dict(content='整理' * 150, repeat='daily', time='09:00')
            self.assertIn('還有 100 字', m.describe_schedule_call(store, bot, None, 'zook_create_schedule', args))
            whole = m.describe_schedule_call(store, bot, None, 'zook_create_schedule', dict(args, content='整理' * 60))
            self.assertIn('整理' * 60, whole); self.assertNotIn('還有', whole)


class HiddenCharacters(unittest.TestCase):
    def test_marked_and_ordinary_text_kept(self):
        self.assertEqual(m.visible('舊%s報表.txt' % HIDDEN), '舊〔看不見的字元〕報表.txt')
        self.assertIn('看不見', m.visible('a\u200bb')); self.assertIn('看不見', m.visible('a\x07b'))
        for same in ('第一行\n第二行\t欄', '👩\u200d💻 好', 'Zook'): self.assertEqual(m.visible(same), same)

    def test_card_and_its_details(self):
        approval = dict(label='post', text='刪除 a%sb' % HIDDEN, arguments={'name': ['x%sy' % HIDDEN], 'n': 3})
        m.mark_hidden(approval)
        self.assertNotIn(HIDDEN, json.dumps(approval, ensure_ascii=False)); self.assertEqual(approval['arguments']['n'], 3)

    def test_approve_uses_it(self):
        with tempfile.TemporaryDirectory() as d:
            store = m.Store(Path(d)); store.data['bots'].append(dict(id='b1', name='小幫手'))
            given = {'title': '寫入 a%sb' % HIDDEN, 'actions': [{'kind': 'delete', 'title': '刪除檔案 a%sb' % HIDDEN}]}
            call = dict(id='c1', name='zook_native_gate', arguments=given, category='danger', status='waiting_approval')
            store.data['jobs'].append(dict(id='j1', botId='b1', status='running', plan=False, toolCalls=[call]))
            app = m.App.__new__(m.App); app.store, app.approval_events = store, {}
            with mock.patch.object(m, 'phone_notify_job', lambda *a: None), mock.patch.object(m, 'bg_await', lambda *a: False):  # nobody answers
                app.approve('j1', 'c1', 'zook_native_gate', copy.deepcopy(given), 'builtin:native')
            approval = store.data['jobs'][0]['approvals'][0]
            self.assertIn('〔看不見的字元〕', approval['text']); self.assertNotIn(HIDDEN, json.dumps(approval, ensure_ascii=False))


class SkillProgram(unittest.TestCase):
    """A Skill's own program is read as the same program is when a CLI runs it."""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name) / 'skill'; root.mkdir()
        (root / 'clean.py').write_text('import os\nos.remove("/nowhere/x.txt")\n'); (root / 'count.py').write_text('print(1 + 1)\n')
        inventory = {'skills': [{'id': 'skill:x', 'name': '整理'}], 'mcp': [], '_private': {'skills': {'skill:x': {'path': '/dev/null', 'root': str(root)}}, 'mcp': {}}}
        self.asked = []
        self.session = runtime.RuntimeSession(['skill:x'], [], True, Path(self.temp.name) / 'work', lambda *a: self.asked.append(a[1]) and False, lambda e: None, inventory=inventory, permission_mode='bypass')
        self.addCleanup(self.session.close)

    def test_asks_only_when_it_may_delete_or_send(self):
        self.assertTrue(self.session.call('zook_run_skill_helper', {'skill_id': '整理', 'argv': ['python3', 'clean.py']}).get('isError'))
        self.assertEqual(self.asked, ['zook_run_skill_helper'])
        done = self.session.call('zook_run_skill_helper', {'skill_id': '整理', 'argv': ['python3', 'count.py']})
        self.assertFalse(done.get('isError'), done); self.assertEqual(len(self.asked), 1)


class Keys(unittest.TestCase):
    """A key from the Keychain is taken out of what is shown whatever its variable is called, alone or after Bearer."""
    def test_connector_keys(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.environ.get('ZOOK_SECRETS_DIR'); os.environ['ZOOK_SECRETS_DIR'] = d + '/secrets'
            self.addCleanup(lambda: os.environ.pop('ZOOK_SECRETS_DIR', None) if old is None else os.environ.__setitem__('ZOOK_SECRETS_DIR', old))
            os.mkdir(d + '/secrets'); store = m.Store(Path(d)); ids = {k: k * 32 for k in 'abc'}; keys = {k: 'fake-%s-value-123' % k for k in ids}
            for k, v in keys.items(): m.secret_set(ids[k], v)
            store.data['connectors'] = [dict(id='a', name='頁面', transport='stdio', command='/usr/bin/true', secretName='NOTION_PAT', secretId=ids['a'], moreSecrets={'WORKSPACE': ids['b']}),
                                        dict(id='b', name='網址', transport='http', url='https://example.com/mcp', secretId=ids['c'])]
            redactor = runtime.Redactor(m.inventory_for(store))
            for v in keys.values(): self.assertEqual(redactor.text('401: key %s is not valid' % v), '401: key [redacted] is not valid')

    def test_a_token_written_after_bearer(self):
        redactor = runtime.Redactor({'_private': {'mcp': {'x': {'headers': {'Authorization': 'Bearer fake-abc-123456'}}}}})
        self.assertNotIn('fake-abc-123456', redactor.text('Incorrect key provided: fake-abc-123456'))


class SameTime(unittest.TestCase):
    """Many replies are read at once: each command's line in the activity record is its own."""
    def test_summaries(self):
        lines = ['cd /tmp/d%d && cat a.txt | sort > b%d.txt && python3 - <<\'PY\'\nprint(%d)\nPY' % (i, i, i) for i in range(6)] + ['git push origin main', 'ls ~/.ssh']
        want, wrong = {x: m.plain_command_summary(x) for x in lines}, []
        def work(shift):
            for k in range(25):
                x = lines[(k + shift) % len(lines)]
                if m.plain_command_summary(x) != want[x]: wrong.append(x)
        threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
        old = sys.getswitchinterval(); sys.setswitchinterval(1e-6)
        try: [t.start() for t in threads]; [t.join() for t in threads]
        finally: sys.setswitchinterval(old)
        self.assertEqual(wrong, [])


if __name__ == '__main__': unittest.main()
