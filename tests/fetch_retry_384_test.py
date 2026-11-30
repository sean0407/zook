#!/usr/bin/env python3
"""#384: a dropped connection on a read is tried once more; a write is never sent twice; what is left is said plainly."""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)
CHAT = (ROOT / 'frontend/js/10-chat.js').read_text(encoding='utf-8')


def run(fails, method):
    """The shared api() with a fetch that drops the first `fails` connections; returns what the caller saw."""
    start = CHAT.find('  const OFFLINE'); start = start if start >= 0 else CHAT.index('  async function api(')
    src = CHAT[start:CHAT.index('  const post =', start)]
    code = f'''
let calls = 0;
global.fetch = async () => {{ calls++; if (calls <= {fails}) throw new TypeError('Failed to fetch'); return {{ok: true, status: 200, json: async () => ({{fine: true}})}}; }};
{src}
api('usage', {json.dumps({'method': method} if method else {})}).then(b => console.log(JSON.stringify({{calls, body: b}})), e => console.log(JSON.stringify({{calls, error: e.message}})));
'''
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / 'h.js'; f.write_text(code, encoding='utf-8')
        out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
    if out.returncode != 0: raise AssertionError(out.stderr)
    return json.loads(out.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, 'node not found')
class FetchRetryTest(unittest.TestCase):
    def test_read_retried_once(self):
        self.assertEqual(run(1, None), {'calls': 2, 'body': {'fine': True}})

    def test_read_failing_twice_is_plain(self):
        self.assertEqual(run(5, None), {'calls': 2, 'error': '連不上 Zook，請稍後再試'})

    def test_write_not_retried(self):
        self.assertEqual(run(1, 'POST'), {'calls': 1, 'error': '連不上 Zook，請稍後再試'})

    def test_usage_page_offers_retry(self):
        self.assertIn('data-action="page" data-id="${esc(state.page)}">重試', CHAT)
        for f in ('32-usage.js', '32b-cards.js'): self.assertIn('offlineText(', (ROOT / 'frontend/js' / f).read_text(encoding='utf-8'))  # 20-models.js's local all-CLI record is gone (#364)


if __name__ == '__main__':
    unittest.main()
