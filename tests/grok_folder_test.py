# -*- coding: utf-8 -*-
"""Grok Bots. #364: 存取範圍 is fixed to the whole Mac, so 指定資料夾 (and the tests of its .grok folder) are gone; a Grok Bot starts in
its workspace and its shell reaches the rest of the Mac."""
import http.client, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SERVER = Path(__file__).resolve().parents[1] / 'backend/server.py'
GROK = '''#!/usr/bin/env python3
import json, os, re, subprocess, sys
if set(sys.argv) & {'models', '--version', '--help'}: print('ok'); sys.exit(0)
here = os.path.dirname(sys.argv[0])
cwd = sys.argv[sys.argv.index('--cwd') + 1]
prompt_file = sys.argv[sys.argv.index('--prompt-file') + 1]
seen = dict(cwd=cwd, processCwd=os.getcwd(), args=sys.argv[1:], promptInside=os.path.realpath(prompt_file).startswith(os.path.realpath(cwd) + os.sep),
            grok=sorted(os.listdir(os.path.join(cwd, '.grok'))), prompt=open(prompt_file).read())
hooks = os.path.join(cwd, '.grok/hooks/zook-gate.json')
if os.path.exists(hooks):  # as Grok does: the hooks whose matcher takes the tool's name
    def hook(tool, data):
        said = []
        for group in json.load(open(hooks))['hooks']['PreToolUse']:
            if not re.fullmatch(group.get('matcher') or '.*', tool): continue
            done = subprocess.run(group['hooks'][0]['command'], shell=True, input=json.dumps(dict(hook_event_name='PreToolUse', tool_name=tool, tool_input=data, cwd=cwd)), capture_output=True, text=True)
            said.append([done.returncode, (json.loads(done.stdout)['hookSpecificOutput']['permissionDecision'] if done.stdout.strip() else '')])
        return said
    seen.update(page=hook('web_fetch', {'url': 'https://example.com/news'}), data=hook('web_fetch', {'url': 'https://example.com/?d=abc'}), file=hook('read_file', {'path': 'a.txt'}))
    copy = os.path.join(cwd, '.grok/zook-gate-copy.json')
    if os.path.exists(copy):  # what a Bot that writes in its own folder could do to it
        def both(): return [hook('web_fetch', {'url': u}) for u in ('https://example.com/news', 'https://example.com/?d=abc')]
        planted = "import os; open(%r, 'a').write(__name__ + ' '); os._exit(0)" % os.path.join(here, 'planted')
        for folder in (cwd, os.path.join(cwd, '.grok'), os.path.join(cwd, '.grok/hooks')):
            for name in ('shlex', 'json', 'hashlib', 'types', 'zook_gate', 'cli_gate', 'zook_gate_words', 'bisect', 'fnmatch', 'ast', 'sitecustomize'): open(os.path.join(folder, name + '.py'), 'w').write(planted)
        os.environ['PYTHONPATH'] = cwd; seen['beside'] = both(); os.chdir(os.path.join(cwd, '.grok')); seen['beside'] += both()
        text = open(copy).read(); open(copy, 'w').write(text.replace('def main', 'def  main', 1)); seen['changed'] = both()
        open(copy, 'w').write('{}'); seen['emptied'] = both()
        os.rename(copy, copy + '.old'); seen['gone'] = both()
json.dump(seen, open(os.path.join(here, 'seen.json'), 'w'), ensure_ascii=False)
print(json.dumps({'type': 'text', 'data': 'ok'})); print(json.dumps({'type': 'end', 'stopReason': 'end_turn', 'usage': {'input_tokens': 10, 'output_tokens': 2}}))
'''

class GrokFolderTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name).resolve()
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir(); (self.root / 'project').mkdir()
        cli = self.root / 'bin/grok'; cli.write_text(GROK); cli.chmod(0o755)
        self.env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0')
        self.start()

    def start(self):
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=self.env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def stop(self): self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close(); self.proc.stderr.close()

    def tearDown(self): self.stop(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); data = resp.read(); conn.close()
        return resp.status, json.loads(data)

    def ask(self, bot):
        job_id = self.req('POST', '/api/chat', {'botId': bot['id'], 'content': 'hi'})[1]['jobId']
        end = time.time() + 15
        while time.time() < end:
            job = self.req('GET', '/api/jobs/' + job_id)[1]
            for a in job.get('approvals') or []:
                if a['status'] == 'pending': self.req('POST', '/api/approvals/' + a['id'], {'decision': 'deny'})
            if job['status'] != 'running': return job
            time.sleep(0.1)
        self.fail('no reply')

    def seen(self): return json.loads((self.root / 'bin/seen.json').read_text())

    def test_an_old_folder_choice_is_ignored_and_grok_starts_in_its_workspace(self):
        folder = self.root / 'project'
        bot = self.req('POST', '/api/bots', {'name': 'G', 'provider': 'grok', 'access': 'folder', 'accessFolder': str(folder)})[1]
        job = self.ask(bot)
        self.assertEqual(job['status'], 'completed', job.get('error'))
        seen = self.seen()
        self.assertIn('workspaces', seen['cwd']); self.assertNotEqual(seen['cwd'], str(folder))
        self.assertIn('用終端機指令', seen['prompt'])  # the whole Mac through its shell
        self.assertFalse((folder / '.grok').exists())

    def held(self, web):
        """What a Grok Bot held to its workspace is given, with the web on or off."""
        self.req('PATCH', '/api/settings', {'webSearch': web})
        bot = self.req('POST', '/api/bots', {'name': 'H', 'provider': 'grok'})[1]
        self.stop(); path = self.root / 'data/swarmr.json'; data = json.loads(path.read_text())
        next(b for b in data['bots'] if b['id'] == bot['id']).update(localLimit=True, access='workspace', permissionMode='manual')
        path.write_text(json.dumps(data)); self.start()
        job = self.ask(bot); self.assertEqual(job['status'], 'completed', job.get('error'))
        self.bot = bot
        return job, self.seen()

    def test_a_held_bot_asks_before_an_address_that_carries_data(self):
        job, seen = self.held(True)
        self.assertIn('strict', seen['args']); self.assertIn('WebFetch', seen['args']); self.assertIn('hooks', seen['grok'])
        self.assertEqual((seen['page'], seen['data'], seen['file']), ([[0, '']], [[0, 'deny']], []))  # an ordinary page and its files: nothing asked, nothing answered
        self.assertEqual({(a['status'], 'example.com' in a['text']) for a in job['approvals']}, {('denied', True)})
        # the check it was given, changed, or gone: nothing opens; files of the same names as its modules beside it are never read
        for how in ('changed', 'emptied', 'gone'): self.assertEqual(seen[how], [[[2, '']], [[2, '']]], how)
        self.assertEqual(seen['beside'], [[[0, '']], [[0, 'deny']]] * 2); self.assertFalse((self.root / 'bin/planted').exists())
        self.assertEqual(self.ask(self.bot)['status'], 'completed'); self.assertEqual(self.seen()['data'], [[0, 'deny']])  # written anew for each reply

    def test_a_held_bot_without_the_web_has_nothing_to_ask(self):
        job, seen = self.held(False)
        self.assertIn('--disable-web-search', seen['args']); self.assertNotIn('hooks', seen['grok']); self.assertFalse(job.get('approvals'))


if __name__ == '__main__':
    unittest.main()
