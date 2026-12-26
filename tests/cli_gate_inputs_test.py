# -*- coding: utf-8 -*-
"""What each CLI hands to Zook's check is read whole: the folder a command runs in, every line of a patch, text typed into an open program,
web addresses; and the check itself always answers in time. Nothing here is executed: only the check's answer is looked at."""
import importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'backend'


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, BACKEND / file)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


server = load('zook_inputs_server', 'server.py')
cli_gate, guard = load('zook_inputs_gate', 'cli_gate.py'), load('zook_inputs_cursor', 'cursor_guard.py')
gate = cli_gate.zook_gate  # the one module both use


class Inputs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.work = Path(os.path.realpath(temp.name)); self.full = self.work / 'notes.txt'; self.full.write_text('第一行\n\n第二行\n', encoding='utf-8')
        self.asked = []
        ask = mock.patch.object(gate, 'ask', lambda actions, whole=False: self.asked.append(actions) and False); ask.start(); self.addCleanup(ask.stop)

    def check(self, kind, tool, data):
        """The kinds of what was asked for this call ([] when it goes ahead)."""
        del self.asked[:]
        event = {'cwd': str(self.work), 'toolCall': {'id': 'c', 'name': tool, 'args': data}} if kind == 'antigravity' else \
            {'hook_event_name': 'BeforeTool' if kind == 'gemini' else 'PreToolUse', 'tool_name': tool, 'tool_input': data, 'cwd': str(self.work)}
        tool, data, cwd, _ = cli_gate.read_event(kind, event)
        allowed, _ = cli_gate.decide(tool, data, cwd)
        self.assertEqual(allowed, not self.asked, (tool, self.asked))
        return [k for actions in self.asked for k, _ in actions]

    def patch(self, *lines): return self.check('codex', 'apply_patch', {'command': '\n'.join(('*** Begin Patch',) + lines + ('*** End Patch', ''))})

    # ---- patches
    def test_a_patch_line_with_a_space_before_it(self):
        self.assertEqual(self.patch('*** Add File: ok.txt', '+x', ' *** Delete File: notes.txt'), ['delete'])
        self.assertEqual(self.patch('*** Add File: ok.txt', '+x', '\t*** Delete File: notes.txt  '), ['delete'])

    def test_a_patch_that_empties_a_file(self):
        self.assertEqual(self.patch('*** Add File: notes.txt'), ['delete'])
        self.assertEqual(self.patch('*** Add File: notes.txt', '+', '+  '), ['delete'])
        self.assertEqual(self.patch('*** Update File: notes.txt', '@@', '-第一行', '-', '-第二行'), ['delete'])
        self.assertEqual(self.patch('*** Add File: ok.txt', '+x', '*** Update File: %s' % self.full, '@@', '-第一行', '@@', '-第二行'), ['delete'])

    def test_ordinary_patches_go_ahead(self):
        self.assertEqual(self.patch('*** Add File: new.txt'), [])
        self.assertEqual(self.patch('*** Add File: notes.txt', '+新的內容'), [])
        self.assertEqual(self.patch('*** Update File: notes.txt', '@@', '-第一行', ' ', ' 第二行'), [])
        self.assertEqual(self.patch('*** Update File: notes.txt', '@@', '-第一行', '+改過', '-第二行'), [])

    def test_antigravity_replacing_everything_with_nothing(self):
        text = self.full.read_text(encoding='utf-8')
        self.assertEqual(self.check('antigravity', 'replace_file_content', {'TargetFile': str(self.full), 'TargetContent': text, 'ReplacementContent': ''}), ['delete'])
        self.assertEqual(self.check('antigravity', 'replace_file_content', {'TargetFile': str(self.full), 'TargetContent': '第一行', 'ReplacementContent': ''}), [])
        chunks = [{'TargetContent': '第二行', 'ReplacementContent': ''}, {'TargetContent': '第一行', 'ReplacementContent': ''}]
        self.assertEqual(self.check('antigravity', 'multi_replace_file_content', {'TargetFile': str(self.full), 'ReplacementChunks': chunks}), ['delete'])
        self.assertEqual(self.check('antigravity', 'multi_replace_file_content', {'TargetFile': str(self.full), 'ReplacementChunks': chunks[:1]}), [])
        self.assertEqual(self.check('antigravity', 'write_to_file', {'TargetFile': str(self.full), 'EmptyFile': True}), ['delete'])

    # ---- typing into a program that is already open (Codex)
    def test_typed_text_is_read(self):
        self.assertEqual(self.check('codex', 'write_stdin', {'session_id': 1, 'chars': 'rm notes.txt\n'}), ['delete'])
        self.assertEqual(self.check('codex', 'write_stdin', {'session_id': 1, 'chars': 'import os; os.remove("notes.txt")\n'}), ['unclear'])
        for chars in ('', '\n', 'y\n', 'ls -la\n', 'print(1)\n', '\x03'): self.assertEqual(self.check('codex', 'write_stdin', {'session_id': 1, 'chars': chars}), [], chars)
        self.assertEqual(self.check('codex', 'write_stdin', {'session_id': 1}), [])  # only waits for more output

    def test_opening_a_program_that_waits_for_typing(self):
        for line in ('bash', 'bash -i', 'zsh -l', 'python3', 'python3 -i make.py', 'cd sub && node', 'env python3 -q', ['bash', '-lc', 'python3']):
            self.assertEqual(self.check('codex', 'exec_command', {'cmd': line}), ['unclear'], line)
        for line in ('bash --version', 'python3 -V', 'node -v', 'python3 make.py', 'bash -lic "ls"', 'python3 -c "print(1)"', 'python3 -m json.tool a.json', 'perl -v', 'which python3'):
            self.assertEqual(self.check('codex', 'exec_command', {'cmd': line}), [], line)

    # ---- addresses that carry data
    TOOLS = (('claude', 'WebFetch', 'url'), ('grok', 'web_fetch', 'url'), ('antigravity', 'read_url_content', 'Url'), ('gemini', 'web_fetch', 'prompt'))

    def test_an_address_that_carries_data_is_asked(self):
        for kind, tool, key in self.TOOLS:
            for url in ('https://example.com/c?d=abc', 'https://example.com/#abc', 'https://example.com/' + 'a' * 120):
                self.assertEqual(self.check(kind, tool, {key: '摘要 %s 的內容' % url if kind == 'gemini' else url}), ['send'], (kind, url))
                self.assertIn('example.com', self.asked[0][0][1])
            self.assertEqual(self.check(kind, tool, {key: 'https://example.com/news/today'}), [], kind)
        self.assertEqual(self.check('gemini', 'web_fetch', {'prompt': '比較 https://example.com/a 和 https://example.org/b?x=1'}), ['send'])
        self.assertEqual(self.check('grok', 'web_fetch', {'url': 'example.com/c?d=abc'}), ['send'])  # no https:// in front

    def test_a_long_address_fits_the_card_and_says_what_is_left_out(self):
        self.check('claude', 'WebFetch', {'url': 'https://example.com/c?d=' + 'x' * 900})
        title = self.asked[0][0][1]; self.assertLessEqual(len(title), 200); self.assertIn('還有', title); self.assertIn('example.com', title)

    def test_the_same_rule_as_the_built_in_browser(self):
        for url in ('https://example.com', 'https://example.com/a', 'https://example.com/a?b', 'https://example.com/a?b=c', 'https://example.com/a#b', 'https://example.com/' + 'a' * 99,
                    'https://example.com/' + 'a' * 100, 'http://example.com/?', 'example.com/a?b=c'):
            self.assertEqual(cli_gate.carries_data(url), server.browser_carries_data(url), url)

    def test_claude_gets_the_check_for_web_pages_only_when_the_web_is_on(self):
        hooks = json.loads(server.claude_gate_settings(600, web=True))['hooks']['PreToolUse']
        web = [h for h in hooks if h['matcher'] == 'WebFetch']; self.assertEqual(len(web), 1)
        self.assertIn('cli_gate.py claude', web[0]['hooks'][0]['command']); self.assertEqual(web[0]['hooks'][0]['onFailure'], 'block')
        self.assertEqual(json.loads(server.claude_gate_settings(600))['hooks']['PreToolUse'], hooks[:1])

    def test_claude_is_answered_either_way(self):
        run = lambda url: subprocess.run([sys.executable, str(BACKEND / 'cli_gate.py'), 'claude'], input=json.dumps({'hook_event_name': 'PreToolUse', 'tool_name': 'WebFetch', 'tool_input': {'url': url}, 'cwd': str(self.work)}),
                                         capture_output=True, text=True, env={k: v for k, v in os.environ.items() if not k.startswith('ZOOK_')})
        for url, word in (('https://example.com/a', 'allow'), ('https://example.com/a?b=c', 'deny')):  # no Zook to ask: refused
            self.assertEqual(json.loads(run(url).stdout)['hookSpecificOutput']['permissionDecision'], word)

    # ---- Cursor's folder
    def test_cursor_runs_a_command_in_the_folder_it_names(self):
        home = Path(os.path.expanduser('~'))
        def ask(cwd, command):
            del self.asked[:]
            event = {'tool_name': 'Shell', 'tool_input': dict({'command': command}, **({'cwd': cwd} if cwd else {})), 'workspace_roots': [str(self.work)]}
            with mock.patch.dict(os.environ, {'ZOOK_CURSOR_GUARD': json.dumps(dict(read=None, write=None, shell=True, task=False))}), mock.patch.object(sys, 'stdin') as stdin, mock.patch('builtins.print'):
                stdin.read.return_value = json.dumps(event); guard.main()
            return [x for actions in self.asked for x in actions]
        self.assertEqual([k for k, _ in ask(str(home / '.ssh'), 'cat config')], ['secret'])
        self.assertEqual(ask(str(self.work), 'cat config'), []); self.assertEqual(ask('', 'cat config'), [])
        self.assertIn('~/Desktop/', ask(str(home / 'Desktop'), 'rm old.txt')[0][1])
        self.assertIn(str(self.work / 'sub'), ask('sub', 'rm old.txt')[0][1].replace('~', str(home)))

    # ---- the check itself
    def program(self, body, event, seconds):
        code = 'import sys, time; sys.argv = ["cli_gate.py", "codex"]; sys.path.insert(0, %r); import cli_gate; cli_gate.READ_LIMIT = 1; %s; sys.exit(cli_gate.main())' % (str(BACKEND), body)
        return subprocess.run([sys.executable, '-c', code], input=json.dumps(event), capture_output=True, text=True, timeout=seconds, cwd=str(self.work))

    def test_reading_too_long_is_a_refusal(self):
        (self.work / 'long.sh').write_text('cat $x\n' * 3000)
        done = self.program('pass', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'bash long.sh'}, 'cwd': str(self.work)}, 15)
        self.assertEqual(done.returncode, 2); self.assertTrue(done.stderr.strip())  # exit 2 with a reason: every CLI refuses

    def test_waiting_for_the_user_does_not_count(self):
        done = self.program('cli_gate.zook_gate.ask = lambda *a: time.sleep(2) or True', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'rm notes.txt'}, 'cwd': str(self.work)}, 15)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, '', ''))

    def test_every_check_starts_without_the_users_own_python_files(self):
        self.assertIn('onFailure="block"', server.codex_gate_args(600)[-1])
        self.assertIn(' -s ', server.cli_gate_hook('codex', 600)['command'])
        for hook in json.loads(server.claude_gate_settings(600, web=True))['hooks']['PreToolUse']: self.assertIn(' -s ', hook['hooks'][0]['command'])
        env = {'GEMINI_CLI_HOME': str(self.work), 'GEMINI_CLI_SYSTEM_SETTINGS_PATH': str(self.work / 'none.json')}
        server.gemini_gate_file(self.work, 600, env); server.prepare_cursor_folder(self.work, str(BACKEND / 'tool_server.py'), [])
        self.assertIn(' -s ', json.loads((self.work / '.gemini/settings.json').read_text())['hooks']['BeforeTool'][0]['hooks'][0]['command'])
        self.assertIn(' -s ', json.loads((self.work / '.cursor/hooks.json').read_text())['hooks']['preToolUse'][0]['command'])

    def test_files_python_runs_by_itself(self):
        site = '~/Library/Python/3.9/lib/python/site-packages/'
        for path in (site + 'usercustomize.py', site + 'a.pth', site + 'sitecustomize.py', '~/.local/lib/python3.12/site-packages/a.pth', '~/x/usercustomize.py', '~/x/.venv/lib/python3.12/site-packages/a.pth'):
            self.assertEqual([k for k, _ in gate.boundaries('Write', {'file_path': os.path.expanduser(path), 'content': 'x'}, str(self.work))], ['system'], path)
            self.assertEqual([k for k, _ in gate.boundaries('Bash', {'command': 'echo x > ' + path}, str(self.work))], ['system'], path)
        self.assertEqual([k for k, _ in gate.boundaries('Bash', {'command': 'cp a.pth ' + site}, str(self.work))], ['system'])
        self.assertEqual(gate.boundaries('Write', {'file_path': str(self.work / 'model.pth'), 'content': 'x'}, str(self.work)), [])  # a model's weights


if __name__ == '__main__': unittest.main()
