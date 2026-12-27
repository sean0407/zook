# -*- coding: utf-8 -*-
"""What each CLI hands to Zook's check is read whole: the folder a command runs in, every line of a patch, text typed into an open program,
web addresses; and the check itself always answers in time. Nothing here is executed: only the check's answer is looked at."""
import importlib.util, json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / 'backend'


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, BACKEND / file)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module


server, runtime = load('zook_inputs_server', 'server.py'), load('zook_inputs_runtime', 'runtime.py')
cli_gate, guard = load('zook_inputs_gate', 'cli_gate.py'), load('zook_inputs_cursor', 'cursor_guard.py')
gate = cli_gate.zook_gate  # the one module both use


class Inputs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.work = Path(os.path.realpath(temp.name)); self.full = self.work / 'notes.txt'; self.full.write_text('第一行\n\n第二行\n', encoding='utf-8')
        self.asked, self.whole = [], []
        self.real_ask = gate.ask
        ask = mock.patch.object(gate, 'ask', lambda actions, whole=False: self.asked.append(actions) or self.whole.append(whole)); ask.start(); self.addCleanup(ask.stop)

    def answer(self, kind, tool, data):
        """(allowed, why) for this call; what was asked is in self.asked."""
        del self.asked[:], self.whole[:]
        event = {'cwd': str(self.work), 'toolCall': {'id': 'c', 'name': tool, 'args': data}} if kind == 'antigravity' else \
            {'hook_event_name': 'BeforeTool' if kind == 'gemini' else 'PreToolUse', 'tool_name': tool, 'tool_input': data, 'cwd': str(self.work)}
        tool, data, cwd, _ = cli_gate.read_event(kind, event)
        return cli_gate.decide(tool, data, cwd)

    def check(self, kind, tool, data):
        """The kinds of what was asked for this call ([] when it goes ahead)."""
        allowed, _ = self.answer(kind, tool, data)
        self.assertEqual(allowed, not self.asked, (tool, self.asked))
        return [x[0] for actions in self.asked for x in actions]

    def whole_patch(self, *lines): return {'command': '\n'.join(('*** Begin Patch',) + lines + ('*** End Patch', ''))}

    def patch(self, *lines): return self.check('codex', 'apply_patch', self.whole_patch(*lines))

    # ---- patches
    def test_a_patch_line_with_a_space_before_it(self):
        self.assertEqual(self.patch('*** Add File: ok.txt', '+x', ' *** Delete File: notes.txt'), ['delete'])
        self.assertEqual(self.patch('*** Add File: ok.txt', '+x', '\t*** Delete File: notes.txt  '), ['delete'])

    def test_a_patch_that_empties_a_file(self):
        self.assertEqual(self.patch('*** Add File: notes.txt'), ['delete'])
        self.assertEqual(self.patch('*** Add File: notes.txt', '+', '+  '), ['delete'])
        self.assertEqual(self.patch('*** Update File: notes.txt', '@@', '-第一行', '-', '-第二行'), ['delete'])
        self.assertEqual(self.patch('*** Add File: ok.txt', '+x', '*** Update File: %s' % self.full, '@@', '-第一行', '@@', '-第二行'), ['delete'])

    def test_one_patch_is_one_card(self):
        agents = os.path.expanduser('~/Library/LaunchAgents/zook-test-%d.plist')
        many = [x for i in range(gate.MAX_ACTIONS + 1) for x in ('*** Add File: ' + agents % i, '+')]
        allowed, why = self.answer('codex', 'apply_patch', self.whole_patch(*many))
        self.assertEqual((allowed, self.asked), (False, [])); self.assertIn('放不下', why)  # too much for one card: refused, as with any other patch
        both = ('*** Add File: notes.txt', '*** Add File: ' + agents % 0, '+', '*** Add File: ok.txt', '+x')
        self.assertEqual(sorted(self.patch(*both)), ['delete', 'system']); self.assertEqual(len(self.asked), 1)

    def test_a_program_given_what_to_run_in_one_word(self):
        import cli_gate
        for line in ('python3 -mpytest', 'python3 -mhttp.server', "python3 -c'print(1)'", "python3 -Bc'print(1)'", "ruby -e'puts 1'", "perl -e'print 1'", "perl -ne'print' a.txt", "node --eval='1'", 'arch -arm64 python3 -mpytest'): self.assertEqual(cli_gate._opens(line), '', line)
        for line in ('python3', 'python3 -i', 'python3 -B', "python3 -ic 'x=1'", "python3 -ic'x=1'", 'node', 'ruby', 'bash', 'bash -l', 'arch -arm64e bash', 'npx node', 'uv run python'): self.assertNotEqual(cli_gate._opens(line), '', line)

    def test_a_large_file_emptied(self):
        lines = ['第 %d 行 %s' % (i, 'x' * 90) for i in range(26000)]; big = self.work / 'big.txt'; big.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        self.assertGreater(big.stat().st_size, 2 * 1024 * 1024)
        self.assertEqual(self.patch('*** Update File: big.txt', '@@', *['-' + x for x in lines]), ['delete'])
        self.assertEqual(self.patch('*** Update File: big.txt', '@@', *['-' + x for x in lines[:-1]]), [])
        whole = big.read_text(encoding='utf-8')
        self.assertEqual(self.check('antigravity', 'replace_file_content', {'TargetFile': str(big), 'TargetContent': whole, 'ReplacementContent': ''}), ['delete'])
        self.assertEqual(self.check('antigravity', 'replace_file_content', {'TargetFile': str(big), 'TargetContent': lines[0], 'ReplacementContent': ''}), [])

    def test_the_start_of_a_large_file_taken_out_is_asked(self):  # as much as is read of a file at first
        start = '行' * (2 * 1024 * 1024); big = self.work / 'big.txt'; big.write_text(start + '\n後面還有\n', encoding='utf-8')
        with mock.patch.object(gate, 'MAX_INPUT', 64 * 1024): self.taken_out(big, start)  # past the size that is looked through whole
        self.taken_out(big, start)

    def taken_out(self, big, start):
        edit = lambda old, **more: self.check('claude', 'Edit', dict({'file_path': str(big), 'old_string': old, 'new_string': ''}, **more))
        self.assertEqual(edit(start), ['delete']); self.assertEqual(edit('行', replace_all=True), ['delete']); self.assertEqual(edit('後面還有'), [])

    def test_a_file_that_cannot_be_read_is_asked(self):
        real = open
        def fails(path, *a, **k):
            if str(path) == str(self.full): raise PermissionError(13, 'no')
            return real(path, *a, **k)
        with mock.patch('builtins.open', fails):
            self.assertEqual(self.patch('*** Update File: notes.txt', '@@', '-第一行'), ['delete'])
            self.assertEqual(self.check('antigravity', 'replace_file_content', {'TargetFile': str(self.full), 'TargetContent': '第一行', 'ReplacementContent': ''}), ['delete'])
        self.assertEqual(self.patch('*** Update File: none.txt', '@@', '-第一行'), [])  # no such file: nothing to empty

    def test_ordinary_patches_go_ahead(self):
        self.assertEqual(self.patch('*** Add File: new.txt'), [])
        self.assertEqual(self.patch('*** Add File: notes.txt', '+新的內容'), [])
        self.assertEqual(self.patch('*** Update File: notes.txt', '@@', '-第一行', ' ', ' 第二行'), [])
        self.assertEqual(self.patch('*** Update File: notes.txt', '@@', '-第一行', '+改過', '-第二行'), [])

    def in_a_command(self, *lines, before='', name='apply_patch'):
        """What is asked for this patch given to a shell command: as its argument, as an argv, as a here-document, as text in one quoted word."""
        text = self.whole_patch(*lines)['command'].rstrip('\n'); found = []
        for command in ("%s%s '%s'" % (before, name, text), "%s%s <<'EOF'\n%s\nEOF" % (before, name, text), "%s%s <<EOF\n%s\nEOF\n" % (before, name, text), "%scat <<'EOF' | %s\n%s\nEOF" % (before, name, text)) + \
                (() if before else ([name, text], ['bash', '-lc', "%s <<'EOF'\n%s\nEOF" % (name, text)])):
            kinds = self.check('codex', 'Bash' if isinstance(command, str) else 'shell', {'command': command})
            found.append([k for k in kinds if k != 'unclear'] if '<<' in str(command) else kinds)  # a here-document of such text was asked already, and still is
            self.assertLessEqual(len(self.asked), 1, command)
        for one in found: self.assertEqual(one, found[0], lines)
        return found[0]

    def test_a_patch_given_to_a_command_is_read_as_the_tool_reads_it(self):
        for name in ('apply_patch', 'applypatch'):
            self.assertEqual(self.in_a_command('*** Delete File: notes.txt', name=name), ['delete'])
            self.assertEqual(self.in_a_command('*** Update File: ~/.zshrc', '@@', '+x', name=name), ['system'])
            self.assertEqual(self.in_a_command('*** Add File: ~/.ssh/authorized_keys', '+x', name=name), ['secret'])
        self.assertEqual(self.in_a_command('*** Add File: notes.txt'), ['delete'])
        self.assertEqual(self.in_a_command('*** Delete File: a.txt', before='cd sub && '), ['delete']); self.assertIn('sub/a.txt', str(self.asked))
        self.assertEqual(self.check('codex', 'Bash', {'command': "apply_patch $'*** Begin Patch\\n*** Delete File: notes.txt\\n*** End Patch'"}), ['delete'])
        self.assertEqual(self.check('codex', 'Bash', {'command': "bash -c \"apply_patch '*** Begin Patch\n*** Delete File: notes.txt\n*** End Patch'\""}), ['delete'])
        self.assertEqual(self.check('codex', 'Bash', {'command': 'apply_patch < change.patch'}), ['unclear'])  # what it changes is not on the line

    def test_the_folder_of_a_patch_given_to_a_command(self):
        for name in ('sub', 'other'): (self.work / name).mkdir(); (self.work / name / 'notes.txt').write_text('x\n')
        patch = "apply_patch '%s'" % self.whole_patch('*** Delete File: notes.txt')['command'].rstrip('\n')
        def named(line):
            self.assertIn('delete', self.check('codex', 'Bash', {'command': line}), line); self.assertEqual(len(self.asked), 1, line)
            return ' '.join(t for actions in self.asked for _, t in actions)
        for before in ('(cd sub && ls); ', '(cd sub; ls)\n', 'x=$(cd sub && ls); ', "bash -c 'cd sub && ls'; ", 'cd sub | cat; ', '(cd sub) && ', 'cd sub && cd .. && '):
            title = named(before + patch); self.assertIn('/notes.txt', title, before); self.assertNotIn('sub/', title, before); self.assertNotIn('看不出', title, before)
        for line in ('cd sub && ' + patch, 'cd sub; ' + patch, '(cd sub && %s)' % patch, '(cd other); cd sub && ' + patch, 'x=$(cd sub && %s)' % patch, 'cd other && (cd ../sub && %s)' % patch):
            title = named(line); self.assertIn('sub/notes.txt', title, line); self.assertNotIn('看不出', title, line)
        for line in ('false && cd sub; ' + patch, 'if true; then cd sub; fi; ' + patch, 'cd sub || cd other; ' + patch, 'cd "$D" && ' + patch, 'env -C sub ' + patch, 'cd none; ' + patch):
            title = named(line); self.assertIn('看不出是哪個資料夾', title, line); self.assertNotIn('sub/', title, line); self.assertNotIn(str(self.work), title, line)

    def test_a_patch_in_a_folder_not_known_is_judged_in_each(self):
        (self.work / 'sub').mkdir(); (self.work / 'sub' / 'only.txt').write_text('x\n')
        empties = "apply_patch '%s'" % self.whole_patch('*** Add File: only.txt')['command'].rstrip('\n'); adds = "apply_patch '%s'" % self.whole_patch('*** Add File: new.txt', '+x')['command'].rstrip('\n')
        self.assertEqual(self.check('codex', 'Bash', {'command': 'false && cd sub; ' + empties}), ['delete'])  # in one of them a file is emptied
        self.assertEqual(self.check('codex', 'Bash', {'command': 'false && cd sub; ' + adds}), [])
        self.assertIn('unclear', self.check('codex', 'Bash', {'command': 'cd "$D" && ' + adds}))  # it may be any folder
        full = "apply_patch '%s'" % self.whole_patch('*** Delete File: %s' % self.full)['command'].rstrip('\n')
        self.assertEqual(self.check('codex', 'Bash', {'command': 'false && cd sub; ' + full}), ['delete']); self.assertNotIn('看不出', str(self.asked))

    def test_ordinary_patches_given_to_a_command_go_ahead(self):
        self.assertEqual(self.in_a_command('*** Add File: new.txt', '+hello'), [])
        self.assertEqual(self.in_a_command('*** Update File: notes.txt', '@@', '-第一行', '+改過', ' 第二行'), [])
        self.assertEqual(self.in_a_command('*** Update File: app.py', '@@ def a():', '-    print("a")', '+    return 1; x = [b](1)'), [])
        self.assertEqual(self.in_a_command('*** Add File: a.txt', '+x', before='cd sub && '), [])
        patch = self.whole_patch('*** Delete File: notes.txt')['command']
        self.assertNotIn('delete', self.check('codex', 'Bash', {'command': "cat > how.md <<'EOF'\napply_patch\n%sEOF" % patch}))  # a text about patches, run by nothing
        self.assertEqual(self.check('codex', 'Bash', {'command': 'which apply_patch; apply_patch --help'}), [])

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
            self.assertEqual(self.whole, [True], line)  # never answered by 「總是同意」
        for tool in ('Bash', 'bash', 'shell'): self.assertEqual(self.check('codex', tool, {'command': 'python3 -i'}), ['unclear'], tool)
        for line in ('bash --version', 'python3 -V', 'node -v', 'python3 make.py', 'bash -lic "ls"', 'python3 -c "print(1)"', 'python3 -m json.tool a.json', 'perl -v', 'which python3'):
            self.assertEqual(self.check('codex', 'exec_command', {'cmd': line}), [], line)

    # ---- addresses that carry data
    TOOLS = (('claude', 'WebFetch', 'url'), ('grok', 'web_fetch', 'url'), ('antigravity', 'read_url_content', 'Url'), ('gemini', 'web_fetch', 'prompt'))

    def test_an_address_that_carries_data_is_asked(self):
        for kind, tool, key in self.TOOLS:
            for url in ('https://example.com/c?d=abc', 'https://example.com/#abc', 'https://example.com/' + 'a' * 120):
                self.assertEqual(self.check(kind, tool, {key: '摘要 %s 的內容' % url if kind == 'gemini' else url}), ['send'], (kind, url))
                self.assertIn('example.com', self.asked[0][0][2])
            self.assertEqual(self.check(kind, tool, {key: 'https://example.com/news/today'}), [], kind)
        self.assertEqual(self.check('gemini', 'web_fetch', {'prompt': '比較 https://example.com/a 和 https://example.org/b?x=1'}), ['send'])
        self.assertEqual(self.check('grok', 'web_fetch', {'url': 'example.com/c?d=abc'}), ['send'])  # no https:// in front

    def card(self, url, secrets=()):
        """(the card's line for this address, everything Zook keeps and what the CLI is told), through the request the check sends."""
        sent, kept = [], []
        def send(request, timeout): sent.append(json.loads(request.data)); raise OSError
        with mock.patch.object(gate, 'ask', self.real_ask), mock.patch.dict(os.environ, {'ZOOK_WORKER_URL': 'http://127.0.0.1:1/x', 'ZOOK_WORKER_TOKEN': 't'}), mock.patch('urllib.request.urlopen', send):
            allowed, why = self.answer('claude', 'WebFetch', {'url': url})
        self.assertFalse(allowed)
        session = runtime.RuntimeSession([], [], True, self.work, lambda *a: kept.append(a[2]) or False, kept.append, {'skills': [], 'mcp': [], '_private': {'secrets': list(secrets)}})
        self.addCleanup(session.close); self.assertFalse(session.gate(sent[0]['params']))
        return next(x['actions'][0]['title'] for x in kept if 'actions' in x), json.dumps(kept, ensure_ascii=False) + why

    def test_a_long_address_fits_the_card_and_says_what_is_left_out(self):
        title, _ = self.card('https://example.com/c?d=' + 'x' * 900)
        self.assertLessEqual(len(title), 200); self.assertIn('只顯示開頭', title); self.assertIn('https://example.com/c?d=xx', title)
        title, _ = self.card('https://example.com/c?d=abc'); self.assertIn('https://example.com/c?d=abc', title); self.assertNotIn('只顯示開頭', title)

    def test_the_card_always_shows_the_end_of_the_site_name(self):
        title, _ = self.card('https://www.example.com.' + '.'.join(['a' * 60] * 3) + '.other.example/c?d=' + 'x' * 900)
        self.assertIn('.other.example', title); self.assertIn('…', title); self.assertLessEqual(len(title), 200)

    def test_a_key_in_a_long_address_is_taken_out_before_it_is_shortened(self):
        key = 'fake-key-' + 'k' * 40
        for url in ('https://example.com/' + 'a' * 40 + '/' + key + '/' + 'b' * 90, 'https://example.com/c?d=' + 'a' * 40 + key):
            title, kept = self.card(url, [key]); self.assertIn('[redacted]', title); self.assertNotIn('fake-key', kept)

    def test_a_refused_page_is_told_as_it_is(self):
        _, why = self.answer('claude', 'WebFetch', {'url': 'https://example.com/c?d=abc'})
        self.assertIn('只能讀', why); self.assertIn('開啟網址', why); self.assertNotIn('example.com', why); self.assertNotIn('d=abc', why)  # the site is on the card only

    def test_a_key_in_a_site_name_is_taken_out_before_it_is_shortened(self):
        key = 'Fake-Key-' + 'k' * 40
        for url in ('https://%s.other.example/c?d=abc' % key, 'https://%s.%s.other.example/c?d=abc' % ('a' * 60, key), 'https://%s.%s.other.example/c?d=abc' % (key, 'a' * 50),
                    'https://%s.other.example/c?d=abc' % key.lower(), '%s.other.example/c?d=abc' % key, 'https://u:%s@other.example/c?d=abc' % key, 'https://a.%s:8443/c?d=abc' % key):
            title, kept = self.card(url, [key]); self.assertIn('[redacted]', title, url); self.assertLessEqual(len(title), 200)
            self.assertNotIn('fake-key', kept.lower(), url); self.assertNotIn('kkkkkkkk', kept, url)
            if 'other.example' in url: self.assertIn('other.example：', title, url)

    def test_the_site_is_named_as_it_is_reached(self):
        for url, site in (('https://Example.COM/c?d=abc', 'example.com'), ('https://a.example@b.example/c?d=abc', 'b.example'), ('https://b.example\\@a.example/c?d=abc', 'b.example'),
                          ('http://[::1]:80/c?d=abc', '[::1]'), ('b.example?d=abc', 'b.example'), ('b.example\\@a.example/c?d=abc', 'b.example'), ('https://b.example:99/c?d=abc', 'b.example'),
                          ('https://b.example?email=x@a.example', 'b.example'), ('https://b.example#x@a.example', 'b.example'), ('https://b.example/c?email=x@a.example', 'b.example'), ('b.example?email=x@a.example', 'b.example')):
            title, _ = self.card(url); self.assertIn('會送到 %s：' % site, title, url)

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
        self.assertIn(self.work.name + '/sub/old.txt', ask('sub', 'rm old.txt')[0][1])  # a card may name the temporary folder in words

    # ---- the check itself
    def program(self, body, event, seconds):
        code = 'import sys, time; sys.argv = ["cli_gate.py", "codex"]; sys.path.insert(0, %r); import cli_gate; cli_gate.READ_LIMIT = 1; %s; sys.exit(cli_gate.main())' % (str(BACKEND), body)
        return subprocess.run([sys.executable, '-c', code], input=json.dumps(event), capture_output=True, text=True, timeout=seconds, cwd=str(self.work))

    def test_reading_too_long_is_a_refusal(self):
        (self.work / 'long.sh').write_text('echo ' + '$(echo ' * 60 + 'x' + ')' * 60)  # one inside another: read many times over
        done = self.program('pass', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'bash long.sh'}, 'cwd': str(self.work)}, 15)
        self.assertEqual(done.returncode, 2); self.assertTrue(done.stderr.strip())  # exit 2 with a reason: every CLI refuses

    def test_waiting_for_the_user_does_not_count(self):
        done = self.program('cli_gate.zook_gate.ask = lambda *a: time.sleep(2) or True', {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'rm notes.txt'}, 'cwd': str(self.work)}, 15)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (0, '', ''))

    def test_the_limit_is_for_the_whole_call(self):
        """Each wait for the user stops the clock; it does not start again from the beginning after it."""
        body = 'cli_gate.zook_gate.ask = lambda *a: True; cli_gate.decide = lambda *a: [(time.sleep(0.6), cli_gate.zook_gate.ask([])) for _ in range(4)] and (True, "")'
        done = self.program(body, {'hook_event_name': 'PreToolUse', 'tool_name': 'Bash', 'tool_input': {'command': 'ls'}, 'cwd': str(self.work)}, 15)
        self.assertEqual(done.returncode, 2); self.assertTrue(done.stderr.strip())

    def test_an_event_that_never_ends_is_a_refusal(self):
        code = 'import sys; sys.argv = ["cli_gate.py", "codex"]; sys.path.insert(0, %r); import cli_gate; cli_gate.READ_LIMIT = 1; sys.exit(cli_gate.main())' % str(BACKEND)
        proc = subprocess.Popen([sys.executable, '-c', code], stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            for _ in range(100):
                if proc.poll() is not None: break
                time.sleep(0.1)
            self.assertEqual(proc.returncode, 2)
        finally:
            if proc.poll() is None: proc.kill()
            proc.communicate()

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
