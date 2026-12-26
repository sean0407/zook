# -*- coding: utf-8 -*-
"""Two windows (or a phone, or another Mac) editing the same 知識, Skill, 群組 or 自訂指示: the second save does not overwrite the first
one's change; it is refused and says so. A save without what the form opened with works as before."""
import http.client, importlib.util, json, os, shutil, subprocess, sys, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
sys.path.insert(0, str(ROOT / 'backend'))
spec = importlib.util.spec_from_file_location('zook_edit_elsewhere_test', SERVER)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
JS = ''.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'frontend/js').glob('*.js')))

NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)
RULES = r'''
const wait = ms => new Promise(done => setTimeout(done, ms));
let server, box, asked, answer, toasts, delay, state;
const $ = () => box, setTimeoutReal = setTimeout, showSavedFlash = () => {};
const toast = (text, ms, action) => toasts.push({text, action});
const api = async () => ({settings: {rules: server}});
const ask = async q => { asked.push(q); return answer; };
let lastChanged = null;
const post = async (path, change) => {
  await wait(delay);
  if ('rules' in change) {
    if (change.rulesBase !== server && change.rules.trim() !== server) throw Object.assign(new Error('elsewhere'), {status: 409});
    server = change.rules.trim();
  }
  const out = {rules: server}; await wait(delay); return out;
};
__CODE__
function fresh(rules) { server = rules; box = {value: rules}; asked = []; toasts = []; answer = null; delay = 5; autoSave.seq = 0; state = {data: {settings: {rules}}, rulesDraft: null}; }
const type = text => { if (state.rulesDraft == null) state.rulesBase = state.data.settings.rules || ''; state.rulesDraft = box.value = text; };
(async () => {
  const out = {};
  fresh(''); type('甲'); const first = saveRules(box); type('甲乙'); await Promise.all([first, saveRules(box)]); out.own = [server, asked.length, state.rulesDraft];
  fresh(''); type('甲'); const a = saveRules(box); type(''); await Promise.all([a, saveRules(box)]); out.back = [server, asked.length];
  fresh(''); type('甲'); const b = saveRules(box); await Promise.all([b, autoSave('預設模型', {model: 'x'})]); type('甲乙'); await saveRules(box); out.other = [server, asked.length];
  fresh(''); type('甲'); await saveRules(box); server = '乙'; type('甲丁'); answer = false; await saveRules(box); out.chosen = [server, box.value, state.rulesDraft];
  server = '甲'; type('丙'); answer = null; await saveRules(box); out.closed = [server, box.value, state.rulesDraft, asked.length];
  await saveRules(box); out.again = [server, asked.length]; answer = true; await saveRules(box); out.mine = [server, box.value, state.rulesDraft];
  console.log(JSON.stringify(out));
})();
'''


class EditElsewhereTest(unittest.TestCase):
    def setUp(self):
        env = mock.patch.dict(os.environ, {'ZOOK_NO_INTRO': '1', 'ZOOK_SKIP_UPDATE_CHECK': '1'}); env.start(); self.addCleanup(env.stop)
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.store = m.Store(Path(self.temp.name) / 'data')
        self.app = m.App(('127.0.0.1', 0), self.store, self.temp.name, 'token')
        threading.Thread(target=self.app.serve_forever, daemon=True).start()
        self.addCleanup(self.app.server_close); self.addCleanup(self.app.shutdown)

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.app.server_address[1], timeout=30)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer token'})
        resp = conn.getresponse(); raw = resp.read(); conn.close(); return resp.status, json.loads(raw)

    def second_window(self, path, opened, first, second, read):
        """Both opened with the same values; first is saved, then second."""
        self.assertEqual(self.req('PATCH', path, dict(first, base=opened))[0], 200)
        after = read()
        code, out = self.req('PATCH', path, dict(second, base=opened))
        self.assertEqual(code, 409, out); self.assertIn('別處', out['error']); self.assertEqual(read(), after)  # what the first one wrote stays
        self.assertEqual(self.req('PATCH', path, dict(second, base=after))[0], 200)  # opened again: saved
        self.assertEqual(self.req('PATCH', path, first)[0], 200)  # no base (a phone, an older window): as before
        self.assertNotIn('base', json.dumps(self.store.data))

    def test_knowledge(self):
        item = self.req('POST', '/api/knowledge', dict(title='規定', content='一'))[1]
        read = lambda: {k: next(x for x in self.store.data['knowledge'] if x['id'] == item['id'])[k] for k in ('title', 'content', 'botId')}
        self.second_window('/api/knowledge/' + item['id'], read(), dict(title='規定', content='二'), dict(title='規定', content='三'), read)

    def test_skill(self):
        made = self.req('POST', '/api/skills', dict(name='回覆', description='回覆客戶', body='一'))[1]; path = '/api/skills/' + made['id']
        read = lambda: {k: self.req('GET', path)[1][k] for k in ('name', 'description', 'body')}
        self.second_window(path, read(), dict(name='回覆', description='回覆客戶', body='二'), dict(name='回覆', description='回覆客戶', body='三'), read)

    def test_group(self):
        ids = [self.req('POST', '/api/bots', dict(name=n))[1]['id'] for n in ('甲', '乙', '丙')]
        group = self.req('POST', '/api/groups', dict(name='一組', botIds=ids[:2]))[1]
        read = lambda: {k: self.store.find('groups', group['id']).get(k) for k in m.GROUP_FORM_KEYS}
        self.second_window('/api/groups/' + group['id'], read(), dict(name='一組', botIds=ids), dict(name='二組', botIds=ids[:2]), read)

    def test_rules(self):
        read = lambda: self.store.data['settings'].get('rules') or ''
        self.assertEqual(self.req('PATCH', '/api/settings', dict(rules='一', rulesBase=''))[0], 200)
        code, out = self.req('PATCH', '/api/settings', dict(rules='二', rulesBase=''))
        self.assertEqual((code, read()), (409, '一')); self.assertIn('自訂指示', out['error'])
        self.assertEqual(self.req('PATCH', '/api/settings', dict(rules='一', rulesBase=''))[0], 200)  # the same words: nothing is lost
        self.assertEqual(self.req('PATCH', '/api/settings', dict(rules='二', rulesBase='一'))[0], 200)
        self.assertEqual(self.req('PATCH', '/api/settings', dict(rules='三'))[0], 200); self.assertEqual(read(), '三')
        self.assertNotIn('rulesBase', self.store.data['settings'])

    @unittest.skipUnless(NODE, 'needs node to run the page code')
    def test_rules_typed_here_are_kept_until_the_person_chooses(self):
        code = JS[JS.index('  async function autoSave('):JS.index('  const soon = (fn, ms)')] + '\nfunction keepRulesDraft() {}\n'
        page = Path(self.temp.name) / 'page.js'; page.write_text(RULES.replace('__CODE__', code), encoding='utf-8')
        run = subprocess.run([NODE, str(page)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60); self.assertEqual(run.returncode, 0, run.stderr.decode())
        out = json.loads(run.stdout)
        self.assertEqual((out['own'], out['back'], out['other']), (['甲乙', 0, None], ['', 0], ['甲乙', 0]))  # saves in a row from here ask nothing
        self.assertEqual(out['chosen'], ['乙', '乙', None])
        self.assertEqual(out['closed'], ['甲', '丙', '丙', 2])  # the same words this window saved before are still someone else's change now; closed without choosing
        self.assertEqual((out['again'], out['mine']), (['甲', 3], ['丙', '丙', None]))

    def test_closing_a_question_is_not_the_other_button(self):
        self.assertIn('resolve(pressed === true ? false : null)', JS); self.assertIn('return cancel(e.target === no)', JS)

    def test_the_forms_send_what_they_opened_with(self):
        for want in ("form.base = {title: n.title || '', botId: n.botId || '', ...(fromFile ? {} : {content: n.content || ''})}", 'if (form.base) data.base = form.base', "$('#skill-form').base = {name: item.name, description: item.description, body: item.body}",
                     ').groupBase = JSON.parse(JSON.stringify(groupBase(g)))', "rulesBase: state.rulesBase ?? (state.data.settings.rules || '')"): self.assertIn(want, JS)


if __name__ == '__main__': unittest.main()
