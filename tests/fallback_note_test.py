# -*- coding: utf-8 -*-
"""A backup's reply shows as done together with its 「這次改用…」 note (發佈回報 2026-12-02: the note came a moment later)."""
import importlib.util, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_fallback_note', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


class FallbackNoteTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.store = load().Store(Path(self.temp.name) / 'data')
        self.bot = dict(id='b1', messages=[dict(id='m1', role='assistant', status='running', content='', auto='Claude code', autoWhy='寫程式')])
        self.store.data.setdefault('bots', []).append(self.bot)

    def tearDown(self): self.temp.cleanup()

    def test_the_note_is_there_when_the_reply_is_done(self):
        self.store.finish_message(dict(botId='b1', messageId='m1', fallbackNote='這次改用 Codex（Claude 額度已用完）'), '好了', 'completed')
        message = self.bot['messages'][0]
        self.assertEqual((message['status'], message['note']), ('completed', '這次改用 Codex（Claude 額度已用完）'))
        self.assertNotIn('auto', message); self.assertNotIn('autoWhy', message)

    def test_no_note_for_the_chosen_model_or_a_failure(self):
        self.store.finish_message(dict(botId='b1', messageId='m1', fallbackNote=None), '好了', 'completed')
        self.assertNotIn('note', self.bot['messages'][0]); self.assertEqual(self.bot['messages'][0]['auto'], 'Claude code')
        self.store.finish_message(dict(botId='b1', messageId='m1', fallbackNote='這次改用 Codex（…）'), '', 'failed')
        self.assertNotIn('note', self.bot['messages'][0])


if __name__ == '__main__':
    unittest.main()
