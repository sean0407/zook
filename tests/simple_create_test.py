# -*- coding: utf-8 -*-
"""#374 #375 #376 #381: a new Bot is made from a name and a look only. It is in 未分區 at once; its persona, work instructions and
model are made in the background from its name and the user's memory, on a subscription sign-in. The edit form keeps the rest."""
import http.client, json, os, re, subprocess, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
JS = ROOT / 'frontend/js'
CLI = '''#!/usr/bin/env python3
import json, os, sys
if 'login' in sys.argv: print('Logged in using ChatGPT'); sys.exit(0)
if set(sys.argv) & {'--help', '--version', 'models', 'app-server'}: sys.exit(0)
prompt = sys.stdin.read()
if '"persona"' in prompt:
    if os.environ.get('PREP_SLOW'): import time; time.sleep(2)
    open(os.environ['PREP_LOG'], 'a').write(json.dumps(sys.argv[1:]) + '\\n' + prompt + '\\n=====\\n')
    said = '壞掉了' if os.environ.get('PREP_FAIL') else json.dumps({'persona': '熱情、懂香氛的行銷小編。', 'instructions': '寫社群貼文和活動文案，先給三個方向。'}, ensure_ascii=False)
    print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': said}}, ensure_ascii=False)); sys.exit(0)
open(os.environ['PREP_LOG'] + '.chat', 'a').write(prompt + '\\n=====\\n')
print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': '一般回覆'}}, ensure_ascii=False))
'''


class SimpleCreateServerTest(unittest.TestCase):
    def start(self, **env):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root = Path(self.temp.name); self.log = self.root / 'prep.log'; self.cli_log = self.root / 'prep.log.chat'
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir(); (self.root / 'data').mkdir()
        (self.root / 'data/swarmr.json').write_text(json.dumps({'bots': [], 'jobs': [], 'memories': [{'id': 'm1', 'botId': '', 'content': '我在經營香氛品牌', 'createdAt': '2026-11-30T00:00:00'}]}, ensure_ascii=False))
        cli = self.root / 'bin/codex'; cli.write_text(CLI); cli.chmod(0o755)
        (self.root / 'home').mkdir()
        env = dict(os.environ, HOME=str(self.root / 'home'), ZOOK_CLI_DIRS=str(self.root / 'bin'), PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', PREP_LOG=str(self.log), ZOOK_SECRETS_DIR=str(self.root / 'secrets'), **env)
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        self.addCleanup(lambda: (self.proc.terminate(), self.proc.wait(timeout=5), self.proc.stdout.close()))
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); raw = resp.read(); conn.close()
        return resp.status, json.loads(raw)

    def ready(self, bot_id):
        for _ in range(200):
            state = self.req('GET', '/api/state')[1]; bot = next(b for b in state['bots'] if b['id'] == bot_id)
            if not bot.get('preparing'): return bot, state
            time.sleep(.1)
        self.fail('still preparing')

    def test_name_and_look_only_then_prepared_in_the_background(self):
        self.start()
        status, bot = self.req('POST', '/api/bots', {'name': '行銷小編', 'shape': '3', 'color': '#2585f6', 'prepare': True})
        self.assertEqual(status, 201, bot)
        self.assertEqual((bot['section'], bot['persona'], bot.get('preparing')), ('未分區', '', True))  # in 未分區 at once, still being prepared
        bot, state = self.ready(bot['id'])
        self.assertEqual((bot['persona'], bot['instructions']), ('熱情、懂香氛的行銷小編。', '寫社群貼文和活動文案，先給三個方向。'))
        self.assertEqual((bot['provider'], bot.get('autoAssigned')), ('codex', True))  # matched once, on the subscription sign-in
        self.assertEqual(state['settings']['sections'][0], '未分區')
        log = self.log.read_text()
        self.assertIn('行銷小編', log); self.assertIn('我在經營香氛品牌', log)  # the name and the user's memory
        self.assertIn('"--sandbox", "read-only"', log); self.assertIn('model_reasoning_effort=\\"low\\"', log)  # no tools, a quick run

    def test_a_failed_run_gives_a_short_default_persona(self):
        self.start(PREP_FAIL='1')
        bot = self.req('POST', '/api/bots', {'name': '小幫手', 'prepare': True})[1]
        bot, _ = self.ready(bot['id'])
        self.assertTrue(bot['persona']); self.assertNotEqual(bot['provider'], 'auto')  # usable, never left on 自動

    def test_what_the_user_changes_while_preparing_stays(self):
        self.start(PREP_SLOW='1')
        bot = self.req('POST', '/api/bots', {'name': '行銷小編', 'prepare': True})[1]
        status, _ = self.req('PATCH', '/api/bots/' + bot['id'], {'name': '行銷小編', 'persona': '我自己寫的'})  # the form leaves the model alone meanwhile
        self.assertEqual(status, 200)
        bot, _ = self.ready(bot['id'])
        self.assertEqual((bot['persona'], bot['instructions']), ('我自己寫的', '寫社群貼文和活動文案，先給三個方向。'))
        self.assertEqual((bot['provider'], bot.get('autoAssigned')), ('codex', True))  # still matched on the subscription

    def test_a_message_sent_while_preparing_waits_for_the_matched_model(self):
        self.start(PREP_SLOW='1')
        bot = self.req('POST', '/api/bots', {'name': '行銷小編', 'prepare': True})[1]
        status, waiting = self.req('POST', '/api/chat', {'botId': bot['id'], 'content': '先幫我想標語'})
        self.assertEqual((status, waiting.get('queued')), (202, True))  # nothing goes to a CLI before it is prepared
        self.assertNotIn('先幫我想標語', self.cli_log.read_text() if self.cli_log.exists() else '')
        bot, state = self.ready(bot['id'])
        for _ in range(100):
            jobs = [j for j in self.req('GET', '/api/state')[1]['jobs'] if j.get('botId') == bot['id']]
            if jobs and jobs[-1]['status'] == 'completed': break
            time.sleep(.1)
        self.assertEqual(jobs[-1]['status'], 'completed')
        self.assertTrue(self.cli_log.read_text().count('先幫我想標語'))  # sent once it was ready, on the model it was matched with
        self.assertEqual(bot['provider'], 'codex')

    def test_a_group_skips_a_member_still_being_prepared(self):
        self.start(PREP_SLOW='1')
        other = self.req('POST', '/api/bots', {'name': '工程師', 'provider': 'codex', 'persona': '直接'})[1]
        new = self.req('POST', '/api/bots', {'name': '行銷小編', 'prepare': True})[1]
        group = self.req('POST', '/api/groups', {'name': '小組', 'botIds': [other['id'], new['id']]})[1]
        self.assertEqual(self.req('POST', '/api/groups/%s/messages' % group['id'], {'content': '大家好', 'mode': 'free'})[0], 202)
        for _ in range(100):
            g = next(x for x in self.req('GET', '/api/state')[1]['groups'] if x['id'] == group['id'])
            if g['status'] != 'running': break
            time.sleep(.1)
        self.assertIn('行銷小編 還在準備，這輪先跳過。', [m['content'] for m in g['messages'] if m['role'] == 'system'])
        self.assertFalse([j for j in self.req('GET', '/api/state')[1]['jobs'] if j.get('botId') == new['id']])  # nothing ran for it


class SimpleCreateSyncTest(unittest.TestCase):
    def test_a_bot_being_prepared_is_not_shared(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('zook_server_for_prep_sync', SERVER); m = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(m)
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        store = m.Store(Path(temp.name) / 'data')
        with store.lock:
            bot = dict(id='p1', name='行銷小編', provider='auto', model='', messages=[], chats=[], preparing=True); store.data['bots'].append(bot)
            self.assertNotIn('bots:p1', m.sync_items(store))  # shared once its model is fixed
            bot.pop('preparing'); bot['provider'] = 'codex'
            self.assertIn('bots:p1', m.sync_items(store))


class NotReadyTest(unittest.TestCase):
    def test_a_task_check_waits_for_a_member_being_prepared(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('zook_server_for_prep_task', SERVER); m = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(m)
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup); root = Path(temp.name)
        (root / 'bin').mkdir(); cli = root / 'bin/claude'; cli.write_text('#!/bin/sh\nexit 0\n'); cli.chmod(0o755)
        old = os.environ.get('PATH', ''); os.environ['PATH'] = str(root / 'bin') + os.pathsep + '/usr/bin:/bin'; self.addCleanup(os.environ.__setitem__, 'PATH', old)
        store = m.Store(root / 'data')
        with store.lock:
            store.data['settings'].update(provider='codex', model='gpt-default'); store.data['settings']['addedProviders'] = ['codex', 'claude']
            worker = dict(id='w', name='工程師', provider='codex', model='', messages=[], chats=[])
            new = dict(id='n', name='查核小編', provider='auto', model='', account='', messages=[], chats=[], preparing=True)
            store.data['bots'] += [worker, new]
            group = dict(id='g', name='小組', botIds=['w', 'n'], messages=[])
            task = dict(id='t', assignee='w', attempts=[dict(state='reported', cli='codex')])
            with self.assertRaises(m.NotReady): m.bot_model(store, new)  # never the default in its place
            self.assertEqual(m.task_pick_verifier(store, group, {}, task, set()), 'wait')  # nothing picked, no model saved
            new.pop('preparing'); new.update(provider='claude', model='haiku-x')  # ready: matched to its own model
            self.assertEqual(m.task_pick_verifier(store, group, {}, task, set()), ('n', ['claude', 'haiku-x']))


def source(name): return (JS / name).read_text(encoding='utf-8')


class SimpleCreateFormTest(unittest.TestCase):
    def test_new_bot_window_has_only_name_and_look(self):
        code = source('20-models.js')
        new = re.search(r"const look = .*", code).group(0) + re.search(r"modal\('新增 Bot'.*", code).group(0)  # the name and the look, then the window
        self.assertIn('name="name"', new); self.assertIn('data-action="avatar-pick"', new); self.assertIn('data-action="shape"', new); self.assertIn('data-action="color"', new)
        for gone in ('providerChoice', 'persona', 'instructions', 'effort', 'section', 'pinned', 'jobTitle', 'teamLink', '進階設定'): self.assertNotIn(gone, new)

    def test_edit_form_drops_the_extra_fields(self):
        form = re.search(r"modal\('編輯 Bot'.*", source('20-models.js')).group(0).split('\n')[0]
        for gone in ('name="jobTitle"', "dropdown('section'", 'name="pinned"', '（必填）'): self.assertNotIn(gone, form)
        self.assertRegex(form, r'<details class="[^"]*persona-area[^"]*"><summary>人格與工作指示</summary>')  # closed until opened
        self.assertNotIn('persona-sample', source('46-botform-more.js'))
        self.assertNotIn('persona.required = true', source('45-botform.js'))

    def test_bot_page_says_it_is_being_prepared(self):
        self.assertIn('正在準備…', source('10-chat.js'))


if __name__ == '__main__': unittest.main()
