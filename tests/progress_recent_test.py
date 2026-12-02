# -*- coding: utf-8 -*-
"""工作節奏 步驟二: the last few real steps of a running reply (progress.recent) and the small list under the wait line."""
import importlib.util, json, os, shutil, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'
JSDIR = ROOT / 'frontend/js'
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_recent', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


def view(m, calls=None):
    return m.progress_view(dict(id='j', status='running', toolCalls=calls or []))['progress']


class Recent(unittest.TestCase):
    def feed(self, m, kind, lines):
        feed = m.progress_feeder(kind, 'j')
        feed(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in lines).encode('utf-8'))

    def test_claude_order_cap_and_no_command_content(self):
        m = load(); m.progress_start('j', 'claude')
        use = lambda i, name, **inp: dict(type='assistant', message=dict(content=[dict(type='tool_use', id=i, name=name, input=inp)]))
        done = lambda i: dict(type='user', message=dict(content=[dict(type='tool_result', tool_use_id=i, content='x')]))
        lines = []
        for n in range(4): lines += [use('r%d' % n, 'Read', file_path='/x/f%d.md' % n), done('r%d' % n), done('r%d' % n)]  # done twice: counted once
        lines += [use('b', 'Bash', command='curl https://secret.example/token=abc'), done('b'), use('w', 'Write', file_path='/x/out.md'), done('w')]
        self.feed(m, 'claude', lines)
        p = view(m)
        texts = [r['text'] for r in p['recent']]
        self.assertEqual(texts, ['讀取檔案「f1.md」', '讀取檔案「f2.md」', '讀取檔案「f3.md」', '執行指令', '修改檔案「out.md」'])
        self.assertEqual(len(p['recent']), 5)
        ats = [r['at'] for r in p['recent']]; self.assertEqual(ats, sorted(ats))
        self.assertNotIn('secret', json.dumps(p, ensure_ascii=False)); self.assertNotIn('curl', json.dumps(p))
        self.assertEqual(p['step'], '修改檔案「out.md」')  # existing keys unchanged
        self.assertEqual((p['read'], p['write'], p['command']), (4, 1, 1))

    def test_codex_started_then_done_once(self):
        m = load(); m.progress_start('j', 'codex')
        item = lambda t, kind, **more: dict(type=t, item=dict(id=more.pop('id', 'i1'), type=kind, **more))
        self.feed(m, 'codex', [item('item.started', 'command_execution', command='echo SECRET'), item('item.completed', 'command_execution', command='echo SECRET'),
                               item('item.completed', 'command_execution', command='echo SECRET'),
                               item('item.completed', 'file_change', id='i2', changes=[dict(path='/w/a.xlsx')]), item('item.completed', 'agent_message', id='i3', text='好')])
        p = view(m)
        self.assertEqual([r['text'] for r in p['recent']], ['執行指令', '修改檔案「a.xlsx」'])
        self.assertNotIn('SECRET', json.dumps(p))

    def test_zook_tools_once_and_only_completed(self):
        m = load(); m.progress_start('j')
        calls = [dict(id='c1', name='zook_workspace_read', arguments=dict(path='/w/a.txt'), status='completed'),
                 dict(id='c2', name='zook_workspace_write', arguments=dict(path='/w/b.txt'), status='denied'),
                 dict(id='c3', name='zook_native_gate', arguments=dict(title='刪除檔案'), status='completed'),
                 dict(id='c4', name='zook_remember', arguments=dict(content='x'), status='completed')]
        p = view(m, calls); self.assertEqual([r['text'] for r in p['recent']], ['讀取檔案「a.txt」', '記住一件事'])
        p = view(m, calls); self.assertEqual(len(p['recent']), 2)  # looked at again: not added again
        calls[1]['status'] = 'completed'
        p = view(m, calls); self.assertEqual([r['text'] for r in p['recent']][-1], '把內容存成檔案「b.txt」')

    def test_zook_and_cli_steps_in_the_order_they_happened(self):
        m = load(); m.progress_start('j', 'codex'); now = m.time.time()
        stamp = lambda at: m.datetime.datetime.fromtimestamp(at, m.datetime.timezone.utc).isoformat()
        self.feed(m, 'codex', [dict(type='item.completed', item=dict(id='i', type='file_change', changes=[dict(path='/w/a.xlsx')]))])
        calls = [dict(id='c1', name='zook_workspace_read', arguments=dict(path='/w/a.txt'), status='completed', createdAt=stamp(now - 9), doneAt=now - 5)]
        self.assertEqual([r['text'] for r in view(m, calls)['recent']], ['讀取檔案「a.txt」', '修改檔案「a.xlsx」'])  # looked at late, done first

    def test_typed_text_addresses_and_notes_are_not_shown(self):
        m = load(); m.progress_start('j')
        calls = [dict(id='1', name='zook_browser_type', arguments=dict(text='hunter2'), status='completed'),
                 dict(id='2', name='zook_remember', arguments=dict(content='hunter2'), status='completed'),
                 dict(id='3', name='zook_create_schedule', arguments=dict(content='hunter2'), status='completed'),
                 dict(id='4', name='zook_browser_open', arguments=dict(url='https://user:hunter2@a.example/hunter2?k=hunter2'), status='completed')]
        for n in range(1, 5): self.assertNotIn('hunter2', json.dumps(view(m, calls[:n]), ensure_ascii=False))
        self.assertEqual([r['text'] for r in view(m, calls)['recent']], ['在網頁輸入文字', '記住一件事', '建立排程', '用內建瀏覽器開啟 a.example'])

    def test_forgotten_notes_and_questions_are_not_shown_and_repeats_are_kept(self):
        m = load(); m.progress_start('j')
        calls = [dict(id='1', name='zook_forget', arguments=dict(content='hunter2'), status='completed'),
                 dict(id='2', name='zook_ask_user', arguments=dict(question='hunter2'), status='completed')]
        p = view(m, calls); self.assertNotIn('hunter2', json.dumps(p, ensure_ascii=False))
        self.assertEqual([r['text'] for r in p['recent']], ['忘掉一則記憶', '問你一個問題'])
        calls += [dict(id=i, name='zook_workspace_read', arguments=dict(path='/w/a.txt'), status='completed') for i in '34']
        self.assertEqual([r['text'] for r in view(m, calls)['recent']][-2:], ['讀取檔案「a.txt」'] * 2)

    def test_a_slow_zook_step_is_placed_when_it_finished(self):
        m = load(); m.progress_start('j', 'codex'); now = m.time.time()
        self.feed(m, 'codex', [dict(type='item.completed', item=dict(id='i', type='file_change', changes=[dict(path='/w/a.xlsx')]))])
        stamp = m.datetime.datetime.fromtimestamp(now - 60, m.datetime.timezone.utc).isoformat()
        calls = [dict(id='c1', name='zook_workspace_read', arguments=dict(path='/w/a.txt'), status='completed', createdAt=stamp, doneAt=now + 5)]
        self.assertEqual([r['text'] for r in view(m, calls)['recent']], ['修改檔案「a.xlsx」', '讀取檔案「a.txt」'])

    def test_the_last_step_is_the_one_that_finished_last(self):
        m = load(); m.progress_start('j', 'codex'); now = m.time.time()
        calls = [dict(id='c1', name='zook_workspace_read', arguments=dict(path='/w/slow.txt'), status='completed', createdAt=m.NOW(), doneAt=now + 5),
                 dict(id='c2', name='zook_workspace_read', arguments=dict(path='/w/fast.txt'), status='completed', createdAt=m.NOW(), doneAt=now + 1)]
        self.assertEqual(view(m, calls)['step'], '讀取檔案「slow.txt」')

    def test_a_step_finished_earlier_but_seen_late_is_not_the_last_one(self):
        m = load(); m.progress_start('j', 'codex'); now = m.time.time()
        self.feed(m, 'codex', [dict(type='item.completed', item=dict(id='i', type='file_change', changes=[dict(path='/w/a.xlsx')]))])
        self.assertIn('a.xlsx', view(m, [dict(id='c1', name='zook_workspace_read', arguments=dict(path='/w/old.txt'), status='completed', createdAt=m.NOW(), doneAt=now - 30)])['step'])

    def test_what_was_searched_for_is_not_shown(self):
        m = load(); m.progress_start('j', 'codex')
        v = view(m, [dict(id='w', name='web_search', arguments=dict(query='我的密碼 abc'), status='completed', createdAt=m.NOW())])
        self.assertNotIn('密碼', str(v))

    def test_names_a_bot_made_up_are_not_shown(self):
        m = load(); m.progress_start('j')
        calls = [dict(id='1', name='zook_create_bot', arguments=dict(name='hunter2'), status='completed'),
                 dict(id='2', name='zook_update_bot', arguments=dict(bots=[dict(bot_name='hunter2', name='hunter2')]), status='completed'),
                 dict(id='3', name='zook_create_group', arguments=dict(name='hunter2', bot_names=['hunter2']), status='completed'),
                 dict(id='4', name='zook_start_group_discussion', arguments=dict(group_name='hunter2'), status='completed'),
                 dict(id='5', name='zook_feature', arguments=dict(feature='hunter2'), status='completed')]
        p = view(m, calls); self.assertNotIn('hunter2', json.dumps(p, ensure_ascii=False))
        self.assertEqual([r['text'] for r in p['recent']], ['新增 Bot', '修改 Bot', '建立群組', '在群組發起討論', '使用特色功能'])

    def test_start_resets_and_nothing_when_empty(self):
        m = load(); m.progress_start('j')
        self.assertNotIn('recent', view(m))
        self.assertEqual(m.PROGRESS['j']['recent'], [])
        m.progress_start('j'); m.progress_end('j'); self.assertEqual(m.progress_view(dict(id='j', status='running')), {})


@unittest.skipUnless(NODE, 'needs node to run the page code')
class Page(unittest.TestCase):
    def run_js(self, expr):
        src = (JSDIR / '37g-recent.js').read_text(encoding='utf-8')
        code = "const esc = s => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/\"/g,'&quot;');\n" + src + "\nconsole.log(JSON.stringify(%s));" % expr
        out = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=20)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_recent_steps(self):
        rec = lambda *t: "{progress: {recent: %s}}" % json.dumps([dict(text=x, at=i) for i, x in enumerate(t)], ensure_ascii=False)
        got = self.run_js("[recentSteps(%s), recentSteps(%s), recentSteps({}), recentSteps(null), recentSteps({progress: {recent: 'x'}}), recentList(%s)]" % (
            rec('a', 'b', 'c', 'd'), rec('a'), rec('<b>x</b>')))
        self.assertEqual(got[0], ['d', 'c', 'b'])  # up to 3, most recent first
        self.assertEqual(got[1], ['a']); self.assertEqual(got[2:5], [[], [], []])
        self.assertEqual(got[5], '<div class="wait-recent"><div>&lt;b&gt;x&lt;/b&gt;</div></div>')

    def test_a_page_is_named_by_its_site_only(self):
        text = (JSDIR / '37b-progress.js').read_text(encoding='utf-8'); at = text.index('function browsingStep'); src = text[at:text.index('function waitLine')]
        out = subprocess.run([NODE, '-e', src + "\nconsole.log(browsingStep({browsing: {url: 'https://a.example/p?k=hunter2', title: 'https://a.example/p?k=hunter2'}}));"], capture_output=True, text=True, timeout=20)
        self.assertEqual(out.stdout.strip(), '正在看網頁：a.example')

    def test_wait_line_uses_it_only_when_running(self):
        text = (JSDIR / '37b-progress.js').read_text(encoding='utf-8')
        self.assertIn('stopping ? `<button', text); self.assertIn(': recentList(j)', text)


if __name__ == '__main__': unittest.main()
