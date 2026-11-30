# -*- coding: utf-8 -*-
"""#379 群組精簡: three 討論方式 (自由、主持人分工、自動; 辯論、比較 under 進階), 輪流 becomes 自由, no switch for 自動 in 設定,
and the manual buttons (請大家做個總結、請其他成員查核、存到知識庫、只這一則換討論方式、預計回覆次數) are gone with their APIs."""
import http.client, json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
JS = ''.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'frontend/js').glob('*.js')))
CLI = '#!/bin/sh\nexit 0\n'


class GroupTrim(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        for name in ('codex', 'claude'): cli = self.root / 'bin' / name; cli.write_text(CLI); cli.chmod(0o755)
        self.proc = None

    def start(self):
        env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', ZOOK_SHELL_ENV='0', ZOOK_SCHEDULE_TICK='3600', ZOOK_SECRETS_DIR=str(self.root / 'secrets'))
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def stop(self):
        self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close(); self.proc = None

    def tearDown(self):
        if self.proc: self.stop()
        self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); data = resp.read(); conn.close()
        return resp.status, json.loads(data)

    def group(self, **fields):
        self.start()
        a, b = (self.req('POST', '/api/bots', {'name': n, 'provider': p})[1]['id'] for n, p in (('Alpha', 'codex'), ('Beta', 'claude')))
        return self.req('POST', '/api/groups', dict({'botIds': [a, b], 'hostId': a}, **fields))

    def test_auto_needs_no_switch_in_settings(self):
        status, body = self.group(mode='auto')
        self.assertEqual(status, 201, body); self.assertEqual(body['mode'], 'auto')

    def test_turns_is_refused_and_a_saved_one_loads_as_free(self):
        status, body = self.group(mode='turns')
        self.assertEqual(status, 400)
        gid = self.req('POST', '/api/groups', {'botIds': [b['id'] for b in self.req('GET', '/api/state')[1]['bots']], 'mode': 'debate'})[1]['id']
        self.stop()
        path = self.root / 'data/swarmr.json'; data = json.loads(path.read_text(encoding='utf-8'))
        next(g for g in data['groups'] if g['id'] == gid).update(mode='turns', paused=dict(kind='steps', steps=[dict(role='turn', bots=[])])); path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
        self.start()
        found = next(g for g in self.req('GET', '/api/state')[1]['groups'] if g['id'] == gid)
        self.assertEqual(found['mode'], 'free'); self.assertNotIn('paused', found)  # its 繼續 would run a 輪流 turn

    def test_manual_buttons_have_no_api(self):
        gid = self.group()[1]['id']
        for path in ('summarize', 'estimate', 'messages/x/verify'):
            self.assertEqual(self.req('POST', '/api/groups/%s/%s' % (gid, path), {})[0], 404, path)

    def test_window(self):
        modes = re.findall(r"\{id: '(\w+)', name: '[^']+', hint: '[^']+'(, group: '進階')?\}", JS[JS.index('const GROUP_MODE_OPTIONS'):])[:5]
        self.assertEqual(modes, [('free', ''), ('split', ''), ('auto', ''), ('debate', ', group: \'進階\''), ('compare', ', group: \'進階\'')])
        for gone in ('請大家做個總結', '請其他成員查核', '存到知識庫', "'groupMode'", 'groups/\' + encodeURIComponent(g.id) + \'/estimate', '開啟自動分工', 'taskExecution', 'data-task-max'):
            self.assertNotIn(gone, JS)
        more = JS[JS.index('function groupMoreRows('):]
        self.assertLess(more.index("'回合上限'"), more.index('\n  }')); self.assertLess(more.index("'驗收方式'"), more.index('\n  }'))  # under 更多選項


if __name__ == '__main__':
    unittest.main()
