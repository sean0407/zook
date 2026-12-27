# -*- coding: utf-8 -*-
"""The phone reads what the Mac sends for a group's decisions and for answered questions, and still reads an older Mac that sends
neither (ios/DecideCheck). What the App's code sends back is checked by reading it."""
import importlib.util, json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'ios' / 'ZookMobile' / 'Core'
SWIFTC = '/usr/bin/swiftc'
spec = importlib.util.spec_from_file_location('zook_ios_decide', ROOT / 'backend/server.py'); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)


class PhoneReadsTheMac(unittest.TestCase):
    def test_new_and_older_macs(self):
        if not os.path.exists(SWIFTC) or not shutil.which('xcrun'): self.skipTest('no swiftc on this machine')
        with tempfile.TemporaryDirectory() as tmp:
            store = m.Store(Path(tmp) / 'data'); bot = store.data['bots'][0]
            bot['messages'] = [dict(id='u', role='user', content='排會議', createdAt=m.NOW()), dict(id='a', role='assistant', content='好', status='completed', botId=bot['id'], createdAt=m.NOW(), asked=[dict(id='q', question='幾點？', answer='三點')])]
            run = m.task_new_run('做企劃', bot['id'], 'user'); run.update(awaitingConfirm=True, gates=[dict(id='g', question='選哪個？', options=['A', 'B'], tasks=[1], status='pending')])
            run['tasks'] = [dict(id='t1', n=1, title='寫', spec='寫一段', doneWhen='寫好', assignee=bot['id'], status='ready', attempts=[], changes='files', confirmed=False)]
            group = dict(id='g1', name='組', botIds=[bot['id']], messages=[], status='running', runId='r1', taskRun=run)
            now = m.mobile_group(store, group); older = {k: v for k, v in now.items() if k != 'awaiting'}
            quiet = m.mobile_group(store, dict(id='g1', name='組', botIds=[bot['id']], messages=[], status='idle', paused=dict(runId='r1')))
            files = []
            for i, view in enumerate((now, older, quiet, m.mobile_bot(store, bot))):
                files.append(os.path.join(tmp, '%d.json' % i)); Path(files[-1]).write_text(json.dumps(view, ensure_ascii=False), encoding='utf-8')
            out = os.path.join(tmp, 'decidecheck'); env = dict(os.environ, CLANG_MODULE_CACHE_PATH=os.path.join(tmp, 'mc'))
            made = subprocess.run([SWIFTC, '-swift-version', '5'] + [str(CORE / (n + '.swift')) for n in ('MacChoice', 'Models', 'ZookLink', 'RemoteCore')] + [str(ROOT / 'ios/DecideCheck/main.swift'), '-o', out],
                                  capture_output=True, text=True, timeout=600, env=env)
            self.assertEqual(made.returncode, 0, made.stderr[-2000:])
            ran = subprocess.run([out] + files, capture_output=True, text=True, timeout=60); self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)


class PhoneSendsWhatItShows(unittest.TestCase):
    def test_the_calls(self):
        models = (CORE / 'Models.swift').read_text(encoding='utf-8'); chat = (ROOT / 'ios/ZookMobile/Views/ChatView.swift').read_text(encoding='utf-8')
        self.assertIn('"mark": plan.mark', models); self.assertIn('["answer": option, "mark": gate.mark]', models); self.assertIn('["runId": shown.runId]', models)
        for word in ('"discard"', '/retry', '/accept'): self.assertNotIn(word, models + chat)
        self.assertIn('/stop", ["mark": plan.mark]', models); self.assertRegex(chat, r'PlanCard\(.*stop: \{ settle\(plan\.mark\)')
        settle = chat[chat.index('private func settle('):]; self.assertIn('guard ready, let api = api', settle[:settle.index('Task {')])  # only to the Mac the card came from


if __name__ == '__main__': unittest.main()
