# -*- coding: utf-8 -*-
"""Two windows (or a phone, or another Mac) editing the same 知識, Skill, 群組 or 自訂指示: the second save does not overwrite the first
one's change; it is refused and says so. A save without what the form opened with works as before."""
import http.client, importlib.util, json, os, sys, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
sys.path.insert(0, str(ROOT / 'backend'))
spec = importlib.util.spec_from_file_location('zook_edit_elsewhere_test', SERVER)
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
JS = ''.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'frontend/js').glob('*.js')))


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

    def test_the_forms_send_what_they_opened_with(self):
        for want in ("form.base = {title: n.title || '', botId: n.botId || '', ...(fromFile ? {} : {content: n.content || ''})}", 'if (form.base) data.base = form.base', "$('#skill-form').base = {name: item.name, description: item.description, body: item.body}",
                     ').groupBase = JSON.parse(JSON.stringify(groupBase(g)))', "rulesBase: state.rulesBase ?? (state.data.settings.rules || '')"): self.assertIn(want, JS)


if __name__ == '__main__': unittest.main()
