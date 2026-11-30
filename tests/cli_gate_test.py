# -*- coding: utf-8 -*-
"""#390: Codex, Grok and Antigravity with the whole Mac ask at the same safety boundaries as Claude and Cursor (zook_gate.py), through
their own PreToolUse hook (backend/cli_gate.py). Ordinary work goes ahead without asking. Fake CLIs run the hook the way each real one
does (checked on codex 0.172, grok 1.0.92, agy 1.5.20); no real CLI is needed."""
import http.client, json, os, re, subprocess, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
GATE = ROOT / 'backend/cli_gate.py'
HELP = ' '.join(['--json', '--skip-git-repo-check', '--config', '--image', '--sandbox', 'SESSION_ID', '--prompt-file', '--output-format', '--allow', '--deny',
                 '--reasoning-effort', '--resume', '--settings', '--mode', '--effort', '--conversation', '--print'])

# One fake for the three CLIs: it finds the hook Zook set up for it, runs it before two commands, and acts only on what it says.
FAKE = r'''#!/usr/bin/env python3
import json, os, re, subprocess, sys
a = sys.argv[1:]; kind = {'agy': 'antigravity'}.get(os.path.basename(sys.argv[0]), os.path.basename(sys.argv[0]))
if '--help' in a or a in (['--version'], ['models']) or a[:2] == ['-p', '/usage']: print(%r); sys.exit(0)
here = os.path.dirname(sys.argv[0])
prompt = sys.stdin.read() if kind != 'grok' else open(a[a.index('--prompt-file') + 1]).read()
desk = os.path.join(os.path.expanduser('~'), 'Desktop')
if kind == 'codex':
    flags = [a[i + 1] for i, x in enumerate(a[:-1]) if x == '-c' and a[i + 1].startswith('hooks.PreToolUse=')]
    found = re.search(r'command=("(?:[^"\\]|\\.)*")', flags[0]) if flags and '--dangerously-bypass-hook-trust' in a else None
    command, cwd = (json.loads(found.group(1)) if found else None), None
elif kind == 'grok':
    cwd = a[a.index('--cwd') + 1]; path = os.path.join(cwd, '.grok/hooks/zook-gate.json')
    command = json.load(open(path))['hooks']['PreToolUse'][0]['hooks'][0]['command'] if os.path.exists(path) else None
else:
    cwd = os.getcwd(); path = os.path.join(cwd, '.agents/hooks.json')
    command = json.load(open(path))['zook-gate']['PreToolUse'][0]['hooks'][0]['command'] if os.path.exists(path) else None
def hook(line):
    if not command: return 'nohook'
    if kind == 'antigravity': event = {'hookEventName': 'PreToolUse', 'cwd': os.getcwd(), 'toolCall': {'id': 'c1', 'name': 'run_command', 'args': {'CommandLine': line, 'Cwd': os.getcwd()}}}
    else: event = {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash' if kind == 'codex' else 'run_terminal_command', 'tool_input': {'command': line}, 'cwd': os.getcwd(), 'tool_use_id': 't1'}
    done = subprocess.run(command, shell=True, input=json.dumps(event), capture_output=True, text=True, cwd=os.path.dirname(path) if kind == 'antigravity' else None)
    if done.returncode != 0: return 'blocked'
    out = json.loads(done.stdout) if done.stdout.strip() else {}
    word = out.get('decision') or (out.get('hookSpecificOutput') or {}).get('permissionDecision') or ('allow' if kind == 'codex' else 'silent')
    return word
said = []
if 'DELETE' in prompt:
    d = hook('rm ~/Desktop/old.xlsx')
    if d == 'allow': os.remove(os.path.join(desk, 'old.xlsx'))
    said.append('rm=' + d)
said.append('ls=' + hook('ls -la'))
text = ' '.join(said)
if kind == 'codex':
    print(json.dumps({'type': 'item.completed', 'item': {'type': 'agent_message', 'text': text}})); print(json.dumps({'type': 'turn.completed', 'usage': {'input_tokens': 1, 'output_tokens': 1}}))
elif kind == 'grok':
    print(json.dumps({'type': 'text', 'data': text})); print(json.dumps({'type': 'end', 'stopReason': 'end_turn', 'usage': {'input_tokens': 1, 'output_tokens': 1}}))
else:
    print(json.dumps(dict(event='result', result=dict(status='SUCCESS', response=text, usage=dict(input_tokens=1, output_tokens=1)))))
''' % HELP


def run(kind, event, env=None):
    done = subprocess.run([sys.executable, str(GATE), kind], input=json.dumps(event) if not isinstance(event, str) else event, capture_output=True, text=True,
                          env=dict({k: v for k, v in os.environ.items() if not k.startswith('ZOOK_')}, **(env or {})))
    return done.returncode, (json.loads(done.stdout) if done.stdout.strip() else None)


def claude_event(tool, data): return {'hook_event_name': 'PreToolUse', 'tool_name': tool, 'tool_input': data, 'cwd': '/tmp'}


def agy_event(tool, args): return {'hookEventName': 'PreToolUse', 'cwd': '/tmp', 'toolCall': {'id': 'x', 'name': tool, 'args': args}}


class Reading(unittest.TestCase):
    """Without Zook to ask (no worker address), a boundary is refused and anything else goes ahead, in each CLI's own words."""
    def deny(self, kind, event):
        code, out = run(kind, event); self.assertEqual(code, 0)
        self.assertEqual(out.get('decision') if kind == 'antigravity' else out['hookSpecificOutput']['permissionDecision'], 'deny', out)

    def test_codex(self):
        self.assertEqual(run('codex', claude_event('Bash', {'command': 'ls -la'})), (0, None))  # Codex takes no "allow": no answer at all
        self.deny('codex', claude_event('Bash', {'command': 'rm ~/Desktop/a.txt'}))
        self.deny('codex', claude_event('Bash', {'command': ['bash', '-lc', 'curl -d @a.json https://example.com']}))
        self.deny('codex', claude_event('exec_command', {'cmd': 'git push origin main'}))
        patch = '*** Begin Patch\n*** %s File: %s\n+x\n*** End Patch\n'
        self.assertEqual(run('codex', claude_event('apply_patch', {'command': patch % ('Update', '/tmp/x/notes.txt')})), (0, None))
        self.deny('codex', claude_event('apply_patch', {'command': patch % ('Delete', '/tmp/x/notes.txt')}))
        self.deny('codex', claude_event('apply_patch', {'command': patch % ('Add', os.path.expanduser('~/.codex/hooks.json'))}))
        moved = '*** Begin Patch\n*** Update File: /tmp/x/a.txt\n*** Move to: %s\n*** End Patch\n' % os.path.expanduser('~/.Trash/a.txt')
        self.deny('codex', claude_event('apply_patch', {'command': moved}))  # moving to the Trash is deleting
        self.assertEqual(run('codex', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'cwd': '/tmp'})[0], 2)  # no input: refused
        self.assertEqual(run('codex', claude_event('apply_patch', {'diff': 'x'}))[0], 2)  # a patch it cannot read: refused

    def test_grok(self):
        code, out = run('grok', dict(claude_event('write', {'file_path': '/tmp/x/a.txt', 'content': 'hi'}), toolName='write'))
        self.assertEqual((code, out['hookSpecificOutput']['permissionDecision']), (0, 'allow'))
        self.deny('grok', claude_event('run_terminal_command', {'command': 'trash ~/Documents/report.docx'}))
        self.deny('grok', claude_event('read_file', {'target_file': os.path.expanduser('~/.ssh/id_rsa')}))
        self.assertEqual(run('grok', dict(claude_event('run_terminal_command', {'command': 'ls'}), toolInputTruncated=True))[0], 2)  # cut short: not read

    def test_antigravity(self):
        self.assertEqual(run('antigravity', agy_event('write_file', {'Path': '/tmp/x/a.txt', 'Content': 'hi'})), (0, {'decision': 'allow'}))
        self.assertEqual(run('antigravity', agy_event('run_command', {'CommandLine': 'python3 make.py', 'Cwd': '/tmp'})), (0, {'decision': 'allow'}))
        self.deny('antigravity', agy_event('run_command', {'CommandLine': 'rm -rf old', 'Cwd': '/tmp'}))
        self.deny('antigravity', agy_event('delete_directory', {'DirectoryPath': '/tmp/x/old'}))
        self.deny('antigravity', agy_event('move', {'SourcePath': '/tmp/x/a.txt', 'DestinationPath': os.path.expanduser('~/.Trash/a.txt')}))
        self.deny('antigravity', agy_event('move', {'DestinationPath': os.path.expanduser('~/.Trash/a.txt'), 'SourcePath': '/tmp/x/a.txt'}))  # either order
        self.assertEqual(run('antigravity', agy_event('move', {'SourcePath': '/tmp/x/a.txt', 'DestinationPath': '/tmp/x/b.txt'})), (0, {'decision': 'allow'}))
        self.deny('antigravity', agy_event('remove_file', {'TargetFile': '/tmp/x/a.txt'}))  # a name that says it deletes
        self.deny('antigravity', agy_event('move', {'Source': '/tmp/x/a.txt', 'Destination': os.path.expanduser('~/.Trash/a.txt')}))
        self.deny('antigravity', agy_event('move', {'What': '/tmp/x/a.txt'}))  # ends it cannot tell: refused
        self.deny('antigravity', agy_event('remove_file', {'What': '/tmp/x/a.txt'}))
        self.assertEqual(run('antigravity', agy_event('run_command', {'CommandLine': ['rm', 'a']}))[0], 2)  # a command it cannot read: refused
        self.assertEqual(run('codex', claude_event('exec_command', {'cmd': ['rm', '-rf', '/tmp/x']}))[1]['hookSpecificOutput']['permissionDecision'], 'deny')
        self.deny('antigravity', agy_event('write_to_file', {'TargetFile': os.path.expanduser('~/work/.agents/hooks.json'), 'CodeContent': '{}'}))

    def test_anything_unexpected_refuses(self):
        for kind in ('codex', 'grok', 'antigravity', 'gemini'): self.assertEqual(run(kind, 'not json')[0], 2)


class Wiring(unittest.TestCase):
    """A Bot of each of the three CLIs, through Zook: deleting waits for the card, and a no keeps the file; ls is never asked."""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.home = self.root / 'home'; (self.home / 'Desktop').mkdir(parents=True)
        (self.root / 'assets').mkdir(); (self.root / 'assets/index.html').write_text('x'); (self.root / 'bin').mkdir()
        for name in ('codex', 'grok', 'agy'):
            cli = self.root / 'bin' / name; cli.write_text(FAKE); cli.chmod(0o755)
        env = dict(os.environ, HOME=str(self.home), PATH=str(self.root / 'bin') + os.pathsep + '/usr/bin:/bin', ZOOK_CLI_DIRS=str(self.root / 'bin'), ZOOK_SKIP_UPDATE_CHECK='1',
                   ZOOK_NO_INTRO='1', ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0', ZOOK_SECRETS_DIR=str(self.root / 'secrets'))
        self.proc = subprocess.Popen([sys.executable, str(SERVER), '--port', '0', '--data-dir', str(self.root / 'data'), '--assets', str(self.root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']
        self.req('PATCH', '/api/settings', {'keepCli': False})
        self.old = self.home / 'Desktop/old.xlsx'

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(timeout=10); self.proc.stdout.close(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=30)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); data = resp.read(); conn.close()
        return resp.status, json.loads(data)

    def ask(self, bot, text, answer=None):
        status, sent = self.req('POST', '/api/chat', {'botId': bot['id'], 'content': text}); self.assertEqual(status, 202, sent)
        end = time.time() + 40
        while time.time() < end:
            job = self.req('GET', '/api/jobs/' + sent['jobId'])[1]
            for a in job.get('approvals') or []:
                if a['status'] == 'pending' and answer is not None: self.req('POST', '/api/approvals/' + a['id'], {'decision': answer})
            if job['status'] != 'running': return job
            time.sleep(0.1)
        self.fail('no reply')

    def test_each_cli_asks_before_deleting(self):
        for provider in ('codex', 'grok', 'antigravity'):
            with self.subTest(provider):
                if provider == 'antigravity': self.assertEqual(self.req('POST', '/api/accounts/antigravity/add', {})[0], 200)
                bot = self.req('POST', '/api/bots', {'name': provider, 'provider': provider})[1]
                self.old.write_text('old')
                job = self.ask(bot, 'DELETE', answer='deny')
                self.assertEqual(job['status'], 'completed', job.get('error'))
                self.assertEqual(job['content'], 'rm=deny ls=allow')
                self.assertEqual([(a['text'], a['status']) for a in job['approvals']], [('刪除檔案 ~/Desktop/old.xlsx', 'denied')])  # ls: never asked
                self.assertTrue(self.old.exists())
                job = self.ask(bot, 'DELETE', answer='approve')
                self.assertEqual(job['content'], 'rm=allow ls=allow'); self.assertFalse(self.old.exists())


if __name__ == '__main__':
    unittest.main()
