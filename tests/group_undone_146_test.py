"""#146: a closing summary that says something is not done offers 「繼續做」 (the last summary only, nothing running or asked after it)."""
import json, os, shutil, subprocess, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUPS = (ROOT / 'frontend/js/35-groups.js').read_text(encoding='utf-8')
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)


@unittest.skipUnless(NODE, 'needs node to run the page code')
class Undone(unittest.TestCase):
    def run_js(self, messages, sending=(), **group):
        code = GROUPS[GROUPS.index('  const CARD_PARTS'):GROUPS.index('  // A running discussion is read again')]
        stub = 'const groupMsgs = g => g.messages, groupMembers = g => g.members || [1, 2], esc = s => String(s), markdown = s => s; const state = {sending: %s}; const G = %s; const activeGroup = () => G;\n' % (
            json.dumps(list(sending)), json.dumps(dict({'id': 'g', 'status': 'idle', 'messages': messages}, **group), ensure_ascii=False))
        ask = 'const m = G.messages.find(x => x.id === "c"); console.log(JSON.stringify({items: undoneOpen(G, m), ask: undoneAsk(undoneOpen(G, m)), html: groupCardView(m)}));'
        done = subprocess.run([NODE, '-e', stub + code + ask], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    CARD = {'id': 'c', 'role': 'assistant', 'card': {'conclusion': '好', 'undone': '- 給客戶的信\n  - 語氣正式\n2. @Beta 的附件'}}
    ASK = {'id': 'u', 'role': 'user', 'content': '做'}

    def test_counts_the_items_and_asks_the_whole_group(self):
        out = self.run_js([self.ASK, self.CARD, {'id': 's', 'role': 'system', 'content': '存了檔案'}])
        self.assertEqual(out['items'], ['給客戶的信', '@Beta 的附件'])
        self.assertEqual(out['ask'], '@所有人 請把還沒做完的項目做完：\n- 給客戶的信\n- @Beta 的附件')
        self.assertIn('還有 2 項沒做完', out['html']); self.assertIn('data-action="group-undone"', out['html'])

    def test_offered_again_when_its_replies_all_failed(self):
        asked = {'id': 'u2', 'role': 'user', 'content': '@所有人 請把還沒做完的項目做完：\n- 給客戶的信\n- @Beta 的附件'}
        failed = {'id': 'f', 'role': 'assistant', 'status': 'failed', 'content': ''}
        self.assertEqual(len(self.run_js([self.ASK, self.CARD, asked, failed])['items']), 2)
        self.assertEqual(self.run_js([self.ASK, self.CARD, asked, failed, {'id': 'a', 'role': 'assistant', 'status': 'completed', 'content': '補上了'}])['items'], [])

    def test_not_offered_when_it_no_longer_fits(self):
        later = [self.ASK, self.CARD, {'id': 'u2', 'role': 'user', 'content': '算了'}]
        newer = [self.ASK, self.CARD, {'id': 'c2', 'role': 'assistant', 'card': {'conclusion': '好'}}]
        reply = [self.ASK, self.CARD, {'id': 'a', 'role': 'assistant', 'content': '補上了'}]
        clean = [self.ASK, {'id': 'c', 'role': 'assistant', 'card': {'conclusion': '好', 'undone': ''}}]
        for messages, sending, group in ((later, (), {}), (reply, (), {}), (newer, (), {}), (clean, (), {}), ([self.CARD], (), {'status': 'running'}), ([self.CARD], (), {'paused': {'kind': 'free'}}), ([self.CARD], (), {'members': [1]}),
                                         ([self.CARD], ({'where': 'g'},), {})):
            out = self.run_js(messages, sending, **group)
            self.assertEqual(out['items'], []); self.assertNotIn('group-undone', out['html'])


if __name__ == '__main__': unittest.main()
