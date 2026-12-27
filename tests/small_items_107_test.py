# -*- coding: utf-8 -*-
"""What was answered stays readable, a change that is not on disk yet says so, and the page says where to sign in and what goes on the web unchecked."""
import json, re, sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import store_safety_test
from reading_names_test import ALL, function, line, run

server = store_safety_test.server
ROOT = Path(__file__).resolve().parents[1]
GENERAL = '處理要求時發生錯誤。'


class Case(store_safety_test.Refused):
    for _name in [n for n in dir(store_safety_test.Refused) if n.startswith('test_')]: locals()[_name] = None
    del _name


class Answered(Case):
    def ask(self, n, text):
        """One reply of the Bot that asked something in the middle of its work, as zook_ask_user leaves it."""
        with self.store.lock:
            self.bot['messages'].append(dict(id='a%d' % n, role='assistant', content='', status='running'))
            self.store.data['jobs'].append(dict(id='j%d' % n, botId=self.bot['id'], chatId=self.chat, messageId='a%d' % n, status='running', createdAt=server.NOW(), approvals=[], toolCalls=[],
                                                questions=[dict(id='q%d' % n, question='哪一版？', options=[], status='pending', createdAt=server.NOW())]))
        self.assertEqual(self.req('POST', '/api/questions/q%d' % n, {'answer': text})[0], 200)

    def test_an_answer_is_kept_with_its_reply(self):
        self.ask(1, ' 乙版 ')
        with self.store.lock:
            self.store.data['jobs'][-1].update(status='completed', finishedAt=server.NOW())
            for n in range(40): self.store.data['jobs'].append(dict(id='more%d' % n, botId=self.bot['id'], chatId=self.chat, messageId='x', status='completed', createdAt=server.NOW(), finishedAt=server.NOW(), approvals=[], toolCalls=[]))
            server.trim_jobs(self.store); self.store.save()
        self.assertNotIn('questions', self.store.find('jobs', 'j1'))
        kept = next(m for b in self.again().data['bots'] for m in b.get('messages') or [] if m['id'] == 'a1')
        self.assertEqual(kept['asked'], [dict(id='q1', question='哪一版？', answer='乙版')])
        self.assertIn('asked', server.SYNC_STAYS)

    def test_a_reply_that_is_gone_does_not_stop_the_answer(self):
        with self.store.lock: self.store.data['jobs'].append(dict(id='j', botId=self.bot['id'], chatId=self.chat, messageId='gone', status='running', createdAt=server.NOW(), approvals=[], toolCalls=[], questions=[dict(id='q', question='哪一版？', options=[], status='pending')]))
        self.assertEqual(self.req('POST', '/api/questions/q', {'answer': '乙版'})[0], 200)

    def test_the_page_reads_it_from_the_message_and_older_ones_from_the_job(self):
        asked = lambda i, a: "{id: '%s', question: '哪一版？', answer: '%s', status: 'answered'}" % (i, a)
        out = run("const state = {jobDetails: {j: {messageId: 'old', questions: [%s]}, k: {messageId: 'both', questions: [%s, %s]}}};\n" % (asked('q', '舊的'), asked('r', '一'), asked('s', '二')) + function('answeredQuestions') +
                  "const at = (id, more) => (answeredQuestions({id, role: 'assistant', ...more}).match(/你回答：[^<]*/g) || []);\n"
                  "console.log(JSON.stringify([at('new', {asked: [%s]}), at('old'), at('both', {asked: [%s]}), at('none'), at('bad', {asked: 'x'}), at('bad', {asked: [null, {}]})]));" % (asked('p', '<新>'), asked('r', '一')))
        self.assertEqual(out, [['你回答：&lt;新&gt;'], ['你回答：舊的'], ['你回答：一', '你回答：二'], [], [], []])


class NotOnDisk(Case):
    def test_a_change_that_stays_says_it_is_not_saved_yet(self):
        for method, path, body, there in (
                ('PATCH', '/api/bots/' + self.bot['id'], {'instructions': '先給結論'}, lambda d: next(b for b in d['bots'] if b['id'] == self.bot['id'])['instructions'] == '先給結論'),
                ('PATCH', '/api/settings', {'rules': '用繁體中文'}, lambda d: d['settings']['rules'] == '用繁體中文'),
                ('PATCH', '/api/knowledge/k1', {'content': '高雄'}, lambda d: d['knowledge'][0]['content'] == '高雄'),
                ('PATCH', '/api/groups/g1', {'instructions': '簡短'}, lambda d: d['groups'][0]['instructions'] == '簡短'),
                ('PATCH', '/api/schedules/s1', {'content': '月報'}, lambda d: d['schedules'][0]['content'] == '月報'),
                ('DELETE', '/api/schedules/s1', None, lambda d: d['schedules'] == [])):
            with self.subTest(method + ' ' + path):
                with self.full(): status, out = self.req(method, path, body)
                self.assertEqual(status, 500); self.assertIn('已經改了，但還沒存到磁碟', out['error']); self.assertIn('自動', out['error'])
                self.assertTrue(there(self.store.data)); server.save_again(self.store); self.assertTrue(there(self.again().data))  # as it says

    def test_what_was_taken_back_or_never_made_does_not_say_it(self):
        for method, path, body in (('PATCH', '/api/bots/' + self.bot['id'], {'name': '新名'}), ('PATCH', '/api/groups/g1', {'name': '新名'}), ('DELETE', '/api/knowledge/k1', None), ('DELETE', '/api/memories/mem', None),
                                   ('POST', '/api/schedules', dict(botId=self.bot['id'], content='日報', time='10:00', repeat='daily')), ('POST', '/api/knowledge', dict(title='新', content='x'))):
            before = self.now()
            with self.full(): self.assertEqual(self.req(method, path, body), (500, {'error': GENERAL}), path)
            self.assertEqual(self.now(), before, path)

    def test_another_error_does_not_say_it(self):
        with store_safety_test.mock.patch.object(server, 'settings_patch', side_effect=OSError('x')): self.assertEqual(self.req('PATCH', '/api/settings', {'rules': 'r'}), (500, {'error': GENERAL}))


class Words(unittest.TestCase):
    def test_the_web_switch_says_what_zook_does_not_check(self):
        row = re.search(r"settingRow\('上網', '([^']*)'", ALL).group(1)
        self.assertIn('Codex 上網、Cursor 抓網頁不經過 Zook 的檢查', row)

    def test_not_signed_in_offers_the_way_there(self):
        code = "const botTrouble = b => b.t, botProvider = b => b.provider, troubleText = () => '說明';\n" + line('const troubleBanner =') + "console.log(JSON.stringify([{t: {kind: 'login'}, provider: 'codex'}, {t: {kind: 'login'}, provider: 'claude', account: 'a\"1'}, {t: {kind: 'out'}, provider: 'codex'}, {t: null}].map(troubleBanner)));"
        plain, account, out, none = run(code)
        self.assertRegex(plain, r'<button type="button"[^>]*data-action="usage-card" data-id="codex">去登入</button>')
        self.assertIn('data-id="claude::a&quot;1"', account); self.assertNotIn('<button', out); self.assertEqual(none, '')
        self.assertIn("case 'usage-card':", ALL)

    def test_every_switch_shows_what_it_really_is_after_a_failed_save(self):
        """The Mac kept the change (it only could not write it): the page is read again and drawn from that, whichever switch it was."""
        forms, tabs = ((ROOT / 'frontend/js' / n).read_text(encoding='utf-8') for n in ('50-forms.js', '38e-settingtabs.js'))
        a = forms.index("    if (e.target.dataset.scheduleSwitch"); listener = forms[a:forms.index("    const form = e.target.closest('form');", a)]
        a = tabs.index("    const web = e.target.dataset.webAccess"); tab = tabs[a:tabs.index('\n  });', a)]
        a = ALL.find('  async function switchFailed('); shared = ALL[a:ALL.index('\n  }\n', a) + 5] if a >= 0 else ''
        out = run("""let kept, box, read, drawn, said, reads;
const state = {}, toast = t => said.push(t), render = () => {}, activeBot = () => state.data.bots[0];
const api = async p => { reads.push(p); return {}; };
const post = async () => { kept = box.checked; throw Error('已經改了'); };
const refresh = async () => { if (!read) throw Error('offline'); drawn = kept; };
""" + shared + "\nconst rereadPlugins = async () => api('integrations'), forms = async e => {" + listener + "}, tab = async e => {" + tab + """};
(async () => {
  const all = [];
  for (const [handle, dataset] of [[forms, {scheduleSwitch: '', id: 's'}], [forms, {dirSwitch: '', kind: 'mcp', id: 'm'}], [forms, {dirSwitch: '', kind: 'skill', id: 'k'}], [forms, {dirSwitch: '', kind: 'plugin', id: 'p'}],
                                   [forms, {pluginToggle: 'p'}], [forms, {sharedSkill: 'k'}], [forms, {abilityKind: 'enabledMcp', abilityId: 'm'}], [tab, {webAccess: ''}], [tab, {imageOn: ''}]])
    for (const on of [true, false]) for (read of [true, false]) {
      state.data = {settings: {}, bots: [{id: 'b'}]}; drawn = kept = undefined; said = []; reads = [];
      box = {dataset, checked: on, disabled: false, isConnected: true};
      await handle({target: box}); await new Promise(r => setTimeout(r));
      const plugin = dataset.pluginToggle || dataset.kind === 'plugin';
      all.push([drawn === (read ? on : undefined), box.checked === !on, box.disabled, said.length, !plugin || !read || reads.includes('integrations')]);  // cannot be read: back to what it was
    }
  console.log(JSON.stringify(all));
})();""")
        self.assertEqual(out, [[True, True, False, 1, True]] * 36)

    def test_a_long_message_stays_longer(self):
        out = run("let ms; const el = {classList: {toggle() {}, add() {}, remove() {}}}, $ = () => el, setTimeout = (f, n) => { ms = n; }, clearTimeout = () => {};\n" + function('toast') +
                  "const at = (...a) => { toast(...a); return ms; }; console.log(JSON.stringify([at('已複製'), at('字'.repeat(40)), at(%s), at('字'.repeat(500)), at('字'.repeat(500), 4000)]));" % json.dumps(server.CHANGED_UNSAVED))
        self.assertEqual((out[0], out[3], out[4]), (3000, 8000, 4000)); self.assertTrue(3000 < out[1] < out[2] <= 8000, out)

    def test_every_icon_has_a_line_about_where_it_came_from(self):
        folder = ROOT / 'frontend/icons'; rows = re.findall(r'(?m)^\| `([^`]+)` \|', (folder / 'SOURCES.md').read_text(encoding='utf-8'))
        self.assertEqual(sorted(rows), sorted(p.name for p in folder.glob('*.png')))


if __name__ == '__main__':
    unittest.main()
