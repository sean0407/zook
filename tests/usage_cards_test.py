# -*- coding: utf-8 -*-
"""#316 (with #301): on the usage page every account of every CLI has a card of its own, and every card has the same blocks in
the same order: the head (account, 預設, one status: 可用／快用完／已用完／無法使用 as a dot and a word), the limit bars
(the same bars in the same order for every account of a CLI, 不提供 where an account has no figure), and at the foot 詳細
(no 自動選用 switch, #359). #424: the reset times, Zook 內, 額度重置券, 下一步 and 綁定 Bot are in each bar's tip (pointer or
keyboard focus); the CLI's title row has its version and 更新; a 列表 view puts every account on one row. API keys and CLIs
without figures use the same card.
The cards of one CLI come together under a title row with ＋ 帳號 and a drag handle (#317: no sentence or help text on top;
the CLIs are put in order by dragging or with the arrow keys on the handle).
The saved order (usageCardOrder) keeps working and stays a list of the same keys (#242)."""
import importlib.util, json, re, shutil, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'frontend/js'
SERVER = ROOT / 'backend/server.py'


def part(text, start, end):
    i = text.index(start); return text[i:text.index(end, i)]


def run(script):
    """Runs the whole cards file in node with a tiny stand-in for the page."""
    models = (JS / '20-models.js').read_text(encoding='utf-8')
    code = '\n'.join([
        "const esc = s => String(s ?? '').replace(/[&<>\"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '\"': '&quot;'})[c]); let state = {};",
        "const document = {addEventListener() {}, querySelectorAll: () => []}, window = {}, requestAnimationFrame = f => f(); let saved = null, shown = null;",
        "const render = () => {}, toast = () => {}, modal = (title, body) => { shown = {title, body}; }, refreshQuota = () => {}, post = async (path, body) => { saved = body; return Object.assign({}, state.data.settings, body); };",
        part(models, '  function fmtReset', '  function botUsageSection'), part(models, '  function dropdown', '  const toggle') + part(models, '  const toggle', '\n'),
        (JS / '32b-cards.js').read_text(encoding='utf-8'),
        script])
    done = subprocess.run(['node', '-e', code], capture_output=True, text=True, timeout=20)
    if done.returncode: raise AssertionError(done.stderr)
    return json.loads(done.stdout)


LATER = 'Date.now() / 1000 + 7200'
ISSUE = '這個 Google 登入不能用：Google 已不開放個人免費方案使用 Gemini CLI。要用 Gemini，請在用量頁 Gemini 卡片按「＋ 帳號」加入 Gemini API 金鑰（依用量計費），再到 Bot 的進階設定選用它。'
SETUP = f"""
const fresh = new Date().toISOString(), w = (label, used, at = {LATER}) => ({{label, usedPercent: used, resetsAt: at}});
state = {{data: {{settings: {{provider: 'codex'}}, bots: [
  {{id: 'b1', name: '寫手', provider: 'codex', account: ''}}, {{id: 'b2', name: '跟著預設', provider: ''}}, {{id: 'b3', name: '工程師', provider: 'codex', account: 'w'}},
  {{id: 'b4', name: '還在配', provider: 'auto'}}, {{id: 'b5', name: '研究員', provider: 'antigravity', account: 'agw'}}]}},
  accounts: {{providers: [
  {{id: 'codex', name: 'Codex（OpenAI）', installed: true, canAddLogin: true, canAddKey: true, canInstall: true, canUpdate: true, status: 'logged_in', email: 'a@x', method: 'ChatGPT 帳號',
    version: {{current: '0.142.0', latest: '0.143.1', updateAvailable: true}},
    profiles: [{{id: 'w', name: 'Waifdance', type: 'login', status: 'logged_in', email: 'w@x', method: 'ChatGPT 帳號'}}, {{id: 'k', name: '金鑰', type: 'key', status: 'logged_in'}}, {{id: 'n', name: '新帳號', type: 'login', status: 'not_logged_in'}}]}},
  {{id: 'antigravity', name: 'Antigravity', installed: true, canAddLogin: true, status: 'logged_in', method: 'Google 帳號',
    profiles: [{{id: 'agw', name: 'Waifdance', type: 'login', status: 'logged_in', method: 'Google 帳號'}}]}},
  {{id: 'gemini', name: 'Gemini', installed: true, canAddKey: true, status: 'logged_in', method: 'Google 帳號', issue: {json.dumps(ISSUE, ensure_ascii=False)},
    profiles: [{{id: 'g1', name: 'sean@x', type: 'key', status: 'logged_in'}}]}},
  {{id: 'grok', name: 'Grok', installed: true, status: 'logged_in', profiles: []}},
  {{id: 'claude', name: 'Claude（Anthropic）', installed: true, canInstall: true, status: 'logged_in', email: 'c@x', method: 'Claude 訂閱帳號', version: {{current: '2.4.3', latest: '2.4.3', updateAvailable: false}}, profiles: []}},
  {{id: 'cursor', name: 'Cursor', installed: true, status: 'logged_in', email: 's@x', profiles: []}}]}},
  quota: {{providers: [
  {{id: 'codex', autoOn: true, zookUsage: {{week: {{replies: 6, tokens: 22358000}}}}, quota: {{windows: [w('5 小時', 5), w('每週', 52)], updatedAt: fresh}}, profiles: [
    {{id: 'w', autoOn: true, quota: {{windows: [w('5 小時', 100), w('每週', 66)], resetCredits: 1, updatedAt: fresh}}}}, {{id: 'k', apiBilling: true, autoOn: false, autoBilled: true, quota: {{windows: [w('每週', 18)], updatedAt: fresh}}}}, {{id: 'n'}}]}},
  {{id: 'antigravity', autoOn: true, quota: {{windows: [w('Gemini 模型 · 每週', 100), w('Claude 與 GPT 模型 · 每週', 0)], updatedAt: fresh}}, profiles: [
    {{id: 'agw', autoOn: true, quota: {{windows: [w('Claude 與 GPT 模型 · 每週', 0), w('Gemini 模型 · 每週', 90.4), w('Gemini 模型 · 5 小時', 10)], updatedAt: fresh}}}}]}},
  {{id: 'gemini', autoOn: false, quota: {{windows: [], updatedAt: fresh}}, profiles: [{{id: 'g1', apiBilling: true, autoOn: false, autoBilled: true}}]}},
  {{id: 'grok', autoOn: true, quota: {{windows: [w('每週', 100, null)], updatedAt: fresh}}, profiles: []}},
  {{id: 'claude', autoOn: true, quota: {{windows: [w('每週', 85)], updatedAt: fresh}}, profiles: []}},
  {{id: 'cursor', autoOn: false, noQuotaApi: true, profiles: []}}]}}}};
const P = state.accounts.providers, keysOf = fams => fams.map(f => [f.key, f.rows.map(r => r.key)]);
const cardOf = (html, key) => {{ const i = html.indexOf('data-row-key="' + key + '"'); if (i < 0) throw new Error('no card ' + key); return html.slice(html.lastIndexOf('<article', i), html.indexOf('</article>', i)); }};
"""
KEYS = ['codex', 'codex::w', 'codex::k', 'codex::n', 'antigravity', 'antigravity::agw', 'gemini', 'gemini::g1', 'grok', 'claude', 'cursor']
BLOCKS = ['class="uc-head', 'class="uc-quota', 'class="account-foot']
TIP = re.compile(r'<div class="bar-tip".*?</div>', re.S)


@unittest.skipUnless(shutil.which('node'), 'node is needed to run the page code')
class Cards(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = run(SETUP + "console.log(JSON.stringify(accountCards()))")
        cls.cards = run(SETUP + f"const html = accountCards(); console.log(JSON.stringify(Object.fromEntries({json.dumps(KEYS)}.map(k => [k, cardOf(html, k)]))))")

    def test_one_card_per_account_grouped_by_cli(self):
        self.assertEqual(self.html.count('<article'), len(KEYS))
        self.assertEqual(re.findall(r'data-row-key="([^"]+)"', self.html), KEYS)
        self.assertNotIn('family-card', self.html); self.assertNotIn('acct-row', self.html)  # no more cards with several accounts in them (#242)
        self.assertEqual(re.findall(r'class="usage-family" data-card-key="([^"]+)"', self.html), ['codex', 'antigravity', 'gemini', 'grok', 'claude', 'cursor'])

    def test_every_card_has_the_same_blocks_in_the_same_order(self):
        for key, card in self.cards.items():
            at = [card.find(b) for b in BLOCKS]
            self.assertTrue(all(i >= 0 for i in at), (key, at))
            self.assertEqual(at, sorted(at), key)
            self.assertEqual(card.count('class="status-badge'), 1, key)
            # the badge sits beside the account name in the head, not on a row of its own (#316 follow-up)
            name_row = re.search(r'<div class="uc-name-row">(.*?)</div>', card).group(1)
            self.assertIn('class="uc-name"', name_row); self.assertIn('class="status-badge', name_row)
            self.assertLess(card.index('class="status-badge'), card.index('</header>')); self.assertNotIn('uc-status', card)
            self.assertEqual(card.count('role="switch"'), 0, key)  # no 自動選用 switch (#359)
            self.assertEqual(card.count('data-action="account-detail"'), 1, key)
            self.assertNotIn('data-action="profile-add"', card)  # ＋ 帳號 is on the CLI's title row

    def test_status_badges(self):
        badge = {k: re.search(r'class="status-badge [a-z]+"[^>]*>([^<]+)<', c).group(1) for k, c in self.cards.items()}
        self.assertEqual(badge, {'codex': '可用', 'codex::w': '已用完', 'codex::k': '可用', 'codex::n': '無法使用', 'antigravity': '已用完', 'antigravity::agw': '快用完',
                                 'gemini': '無法使用', 'gemini::g1': '可用', 'grok': '已用完', 'claude': '快用完', 'cursor': '可用'})
        for k in ('codex::w', 'grok'): self.assertIn('下一步', ''.join(TIP.findall(self.cards[k])), k)  # used up: what to do next, on the bars
        for k in ('codex', 'claude', 'cursor', 'codex::k'): self.assertNotIn('下一步', self.cards[k], k)  # only when needed

    def test_head_says_account_status_and_default(self):  # #424: the CLI's name is on its title row; the sign-in method is behind 詳細
        c = self.cards
        self.assertIn('Waifdance', c['codex::w']); self.assertNotIn('ChatGPT 帳號', c['codex::w'])
        self.assertIn('✓ 預設', c['codex']); self.assertNotIn('uc-default', c['codex::w'])
        self.assertNotIn('Google 帳號', c['antigravity::agw'])

    def test_card_keeps_only_account_status_default_and_bars(self):  # #424
        for key, card in self.cards.items():
            bare = TIP.sub('', card)
            for gone in ('重置', 'Zook 內', '綁定 Bot', '下一步', '額度重置券', '安裝／更新完成'): self.assertNotIn(gone, bare, (key, gone))
        tip = ''.join(TIP.findall(self.cards['codex']))
        self.assertIn('後重置', tip); self.assertIn('Zook 內：7 天 6 則', tip); self.assertIn('綁定 Bot：2 個（寫手、跟著預設）', tip)
        self.assertIn('額度重置券 1 張', ''.join(TIP.findall(self.cards['codex::w'])))
        for row in re.findall(r'<div class="quota-row[^"]*"[^>]*>', self.cards['codex']): self.assertIn('tabindex="0"', row)  # the keyboard reaches the tip too
        css = (ROOT / 'frontend/style.css').read_text(encoding='utf-8')
        self.assertRegex(css, r'\.quota-row:hover > \.bar-tip, \.quota-row:focus-visible > \.bar-tip'); self.assertRegex(css, r'\.bar-tip \{ *display:none')
        badges = re.search(r'/\* #424: the status is a dot.*?(?=\n/\*|\Z)', css, re.S).group(0)
        self.assertNotRegex(badges, r'\.status-badge\.[a-z]+ \{[^}]*background')  # no coloured boxes, only the dot
        self.assertEqual(sorted(re.findall(r'\.status-badge\.([a-z]+)::before', badges)), ['ok', 'out'])  # green and red; the rest grey

    def test_version_and_update_on_the_title_row(self):  # #424
        head = lambda k: part(self.html, f'data-card-key="{k}"', '<article')
        self.assertIn('0.142.0 → 0.143.1 可更新', head('codex'))
        self.assertRegex(head('codex'), r'<button class="secondary small-btn cli-update" data-action="provider-install" data-id="codex" data-command="">更新</button>')
        self.assertIn('<span class="cli-version">2.4.3（已是最新）</span>', head('claude')); self.assertNotIn('cli-update', head('claude'))  # #428
        got = run(SETUP + "console.log(JSON.stringify(versionInfo({version: {current: '0.175.0', latest: '', updateAvailable: false}})))")
        self.assertEqual(got, '<span class="cli-version">0.175.0</span>')  # #428: no newest version found, the current one as it is
        self.assertNotIn('cli-version', head('grok'))  # no version known: nothing said
        self.assertEqual(self.html.count('cli-update'), 1)

    def test_the_title_row_keeps_saying_updated(self):  # the toast is gone after 4 seconds, and an update can take minutes
        got = run(SETUP + """const v = (install, updateAvailable = false) => versionInfo({id: 'codex', canInstall: true, install: install && {was: '0.179.0', ...install}, version: {current: '0.180.0', latest: updateAvailable ? '0.181.0' : '0.180.0', updateAvailable}});
          console.log(JSON.stringify({done: v({state: 'succeeded', kind: 'update'}), fresh: v({state: 'succeeded', kind: 'install'}), failed: v({state: 'failed', kind: 'update'}),
            running: v({state: 'running', kind: 'update'}), never: v(null), newer: v({state: 'succeeded', kind: 'update'}, true),
            same: v({state: 'succeeded', kind: 'update', was: '0.180.0'}), unsaid: v({state: 'succeeded', kind: 'update', was: ''}),
            blind: versionInfo({id: 'cursor', install: {state: 'succeeded', kind: 'update', was: '1.2.0'}, version: {current: '1.2.0', latest: '', updateAvailable: false}}),
            words: installWords({id: 'cursor', name: 'Cursor', install: {state: 'succeeded', kind: 'update', was: '1.2.0'}, version: {current: '1.2.0'}})}))""")
        self.assertEqual(got['done'], '<span class="cli-version cli-updated">✓ 已更新到 0.180.0</span>')
        for k in ('fresh', 'failed', 'running', 'never', 'same', 'unsaid'): self.assertEqual(got[k], '<span class="cli-version">0.180.0（已是最新）</span>', k)
        rows = run(SETUP + "globalThis.localStorage = {getItem: () => 'list'}; Object.assign(P.find(p => p.id === 'claude'), {install: {state: 'succeeded', kind: 'update', was: '2.4.2'}}); console.log(JSON.stringify(accountCards()))")
        self.assertEqual(rows.count('✓ 已更新</span>'), 1)  # the list says it too, only on that CLI
        self.assertEqual(got['blind'], '<span class="cli-version">1.2.0</span>')  # no newest version is known for this CLI: only a version that changed was updated
        self.assertEqual(got['words'], 'Cursor 沒有更新，目前是 1.2.0')
        self.assertIn('0.180.0 → 0.181.0 可更新', got['newer']); self.assertNotIn('已更新', got['newer'])  # still behind: never says it is updated

    def test_a_limit_that_resets_does_not_ask_for_credits(self):  # 0.25.113
        got = run(SETUP + """const v = outReset => viewLevel({level: 'out', limitNow: true, limitCode: 'workspace_owner_credits_depleted', outReset, windows: [{label: '5 小時', left: 0, resetsAt: outReset}, {label: '每週', left: 73}]}).why;
          console.log(JSON.stringify([v(Date.now() / 1000 + 7200), v(null)]))""")
        self.assertEqual(got[0], '額度用完了，等重置後才能再用'); self.assertIn('加值', got[1])

    def test_update_all_waits_for_a_slow_one_to_end(self):  # 0.25.113: it gave up after 400 looks and called a running update failed
        got = run(SETUP + """let looks = 0; globalThis.setTimeout = f => setImmediate(f);
          globalThis.loadAccounts = async () => { looks++; state.accounts = {providers: [{id: 'codex', install: {state: looks < 1000 ? 'running' : 'succeeded'}}, {id: 'grok', install: {state: 'running'}}]}; };
          (async () => { await loadAccounts(); await updatesEnd(['codex']); console.log(JSON.stringify([looks, state.accounts.providers[0].install.state])); })()""")
        self.assertEqual(got, [1000, 'succeeded'])  # Grok was not part of it
        self.assertIn('await updatesEnd(list.map(p => p.id));', (JS / '40-actions.js').read_text(encoding='utf-8'))

    def test_a_running_install_says_how_far_it_is(self):  # a slow download looked like a hang
        got = run(SETUP + """const run = (progress, id = 'claude', kind = 'update') => flowView({state: 'running', kind, progress, log: []}, 'install', id);
          Object.assign(P.find(p => p.id === 'claude'), {install: {state: 'running', kind: 'update', progress: {received: 84234567, elapsed: 200}}});
          globalThis.localStorage = {getItem: () => 'list'}; console.log(JSON.stringify({far: run({received: 84234567, elapsed: 200}), near: run({received: 2340000, elapsed: 8}), none: run({received: 0, elapsed: 4}), old: run(undefined),
            codex: run({received: 0, elapsed: 4}, 'codex'), first: run({received: 0, elapsed: 4}, 'codex', 'install'), why: accountCards()}))""")
        self.assertIn('已下載約 84 MB・已過 3 分 20 秒', got['far']); self.assertIn('已下載約 2.3 MB・已過 8 秒', got['near'])
        self.assertIn('>已過 4 秒<', got['none']); self.assertNotIn('已過', got['old']); self.assertNotIn('已下載', got['none'])
        self.assertIn('可能會下載兩次', got['codex']); self.assertNotIn('兩次', got['first'] + got['far'])
        self.assertRegex(got['why'], '正在安裝／更新<span[^>]*>・已下載約 84 MB・已過 3 分 20 秒</span>')  # the list says it too

    def test_a_finished_install_is_a_toast_not_a_line_on_the_card(self):  # #424
        got = run(SETUP + """const before = {providers: [{id: 'codex', install: {state: 'running'}}, {id: 'grok', install: {state: 'running'}}, {id: 'claude', install: {state: 'succeeded'}}]};
          const after = {providers: [{id: 'codex', name: 'Codex（OpenAI）', install: {state: 'succeeded', kind: 'update'}, version: {current: '0.143.1'}}, {id: 'grok', name: 'Grok', install: {state: 'succeeded', kind: 'install'}},
            {id: 'claude', name: 'Claude', install: {state: 'succeeded', kind: 'update'}}]};
          console.log(JSON.stringify({done: installDone(before, after), none: installDone(after, after), card: flowView({state: 'succeeded'}, 'install', 'codex')}))""")
        self.assertEqual(got['done'], 'Codex 已更新到 0.143.1；已安裝 Grok')  # only what was running before; claude had already finished
        self.assertEqual(got['none'], ''); self.assertEqual(got['card'], '')
        chat = (JS / '10-chat.js').read_text(encoding='utf-8'); actions = (JS / '40-actions.js').read_text(encoding='utf-8')
        self.assertEqual(chat.count('toast(done, 4000)'), 2); self.assertIn('ok.map(installWords)', actions)

    def test_list_view(self):  # #424
        html = run(SETUP + "globalThis.localStorage = {getItem: () => 'list'}; console.log(JSON.stringify(accountCards()))")
        self.assertNotIn('<article', html)
        head = re.findall(r'<span role="columnheader">([^<]*)</span>', html)
        self.assertEqual(head, ['模型', '帳號', '狀態', '預設', 'Bot', '5 小時', '每週', '詳細'])
        rows = re.findall(r'<div class="ul-row" role="row" data-row-key="([^"]+)">(.*?)(?=<div class="ul-row"|$)', html, re.S)
        self.assertEqual([k for k, _ in rows], KEYS)
        row = dict(rows)
        names = {'codex': 'Codex', 'antigravity': 'Antigravity', 'gemini': 'Gemini', 'grok': 'Grok', 'claude': 'Claude', 'cursor': 'Cursor'}
        for k, r in row.items(): self.assertRegex(r, '<span class="ul-prov" role="cell">' + names[k.split('::')[0]], k)  # every row says its model
        bots = {k: re.search(r'class="ul-bots" role="cell">(\d+)<', r).group(1) for k, r in row.items()}
        self.assertEqual((bots['codex'], bots['codex::w'], bots['claude']), ('2', '1', '0'))
        self.assertIn('沒有 5 小時額度', row['claude']); self.assertIn('剩餘 15%', row['claude'])
        self.assertIn('API計費', row['codex::k']); self.assertNotIn('quota-row', row['codex::k']); self.assertNotIn('依用量計費', row['codex::k']); self.assertIn('不提供額度資料', row['cursor'])
        self.assertIn('cli-update', row['codex']); self.assertNotIn('cli-update', row['codex::w'])
        self.assertIn('✓ 預設', row['codex']); self.assertNotIn('✓ 預設', row['codex::w'])
        self.assertIn('class="bar-tip"', row['codex']); self.assertIn('data-action="account-detail"', row['grok'])

    def test_list_fits_a_1024_window(self):  # #427: at 1024 wide the content area is 688px; below 1280 the list's columns shrink to fit it
        css = (ROOT / 'frontend/style.css').read_text(encoding='utf-8')
        self.assertIn('.ul-row { display:grid; grid-template-columns:minmax(110px, .9fr) minmax(130px, 1.3fr) 76px 64px 40px minmax(120px, 1fr) minmax(120px, 1fr) 64px; align-items:center; gap:12px; padding:10px 14px;', css)  # 1280 and wider unchanged
        narrow = re.search(r'@media \(max-width: 1279px\) \{ \.ul-row \{ grid-template-columns:([^;]+); gap:(\d+)px; padding:\d+px (\d+)px; \} \.ul-prov \{ min-width:0; overflow-wrap:anywhere; \} \}', css)
        cols = re.findall(r'(?:minmax\()?(\d+)px', narrow.group(1))
        self.assertEqual(len(cols), 8)
        self.assertLessEqual(sum(map(int, cols)) + 7 * int(narrow.group(2)) + 2 * int(narrow.group(3)) + 2, 688)

    def test_top_of_the_page(self):  # #424: 顯示方式, 偵測使用量, 全部更新, ＋ 新增模型; 全部更新 is no longer under 進階
        models = (JS / '20-models.js').read_text(encoding='utf-8')
        top = part(models, '<div class="page-top-actions">', '</div>`:')
        at = [top.find(x) for x in ("dropdown('usageView'", 'data-action="detect-usage"', 'data-action="update-all"', 'data-action="provider-add"')]
        self.assertTrue(all(i >= 0 for i in at) and at == sorted(at), at); self.assertIn("'全部更新'", top)
        self.assertEqual(models.count('data-action="update-all"'), 1)
        usage = (JS / '32-usage.js').read_text(encoding='utf-8')
        self.assertIn("localStorage.setItem('zook-usage-view', e.target.value)", usage)
        got = run(SETUP + "globalThis.localStorage = {getItem: () => null}; const a = usageView(); globalThis.localStorage = {getItem: () => 'list'}; console.log(JSON.stringify([a, usageView(), USAGE_VIEWS.map(v => v.name)]))")
        self.assertEqual(got, ['cards', 'list', ['顯示方式：卡片', '顯示方式：列表']])

    def test_same_bars_in_the_same_order_for_one_cli(self):
        bars = lambda card: re.findall(r'class="quota-row[^"]*"[^>]*><div class="quota-label"><span>([^<]+)</span>', card)
        self.assertEqual(bars(self.cards['codex']), ['5 小時', '每週']); self.assertEqual(bars(self.cards['codex::w']), ['5 小時', '每週'])
        agy = bars(self.cards['antigravity'])
        self.assertEqual(agy, bars(self.cards['antigravity::agw']))
        self.assertEqual(agy, ['Gemini 模型 · 5 小時', 'Gemini 模型 · 每週', 'Claude 與 GPT 模型 · 每週'])
        first = part(self.cards['antigravity'], 'Gemini 模型 · 5 小時', 'Gemini 模型 · 每週')
        self.assertIn('不提供', first)  # the default account has no five-hour figure for Gemini: said, not left out

    def test_api_keys_and_cursor_use_the_same_card(self):
        key = self.cards['codex::k']
        self.assertIn('<b>API計費</b>', key); self.assertNotIn('quota-row', key); self.assertNotIn('依用量計費', key)  # #437
        cur = self.cards['cursor']
        self.assertIn('這個 CLI 不提供額度資料', cur); self.assertNotIn('quota-row', cur)
        self.assertIn('API計費', self.cards['gemini::g1'])

    def test_one_thin_bar_and_one_type_in_cards_and_list(self):  # #437: 4–6px bars; 剩餘 x% the same size and weight in both views
        css = (ROOT / 'frontend/style.css').read_text(encoding='utf-8')
        rule = lambda sel: re.search(re.escape(sel) + r' \{([^}]*)\}', css).group(1)
        self.assertRegex(rule('.uc-quota .quota-track, .ul-cell .quota-track'), r'height:[4-6]px')
        self.assertIn('font-size:12px', rule('.uc-quota .quota-label, .ul-cell .quota-label'))
        self.assertIn('font-weight:600', rule('.uc-quota .quota-label b, .ul-cell .quota-label b'))

    def test_gemini_says_one_line_and_explains_in_detail(self):
        g = self.cards['gemini']
        self.assertNotIn('Google 已不開放', g)  # the long explanation is not on the card
        self.assertIn('這個 Google 登入不能用', g)
        self.assertNotIn('Google 已不開放', self.cards['gemini::g1'])
        shown = run(SETUP + "accountDetail('gemini', ''); console.log(JSON.stringify(shown))")
        self.assertIn('Google 已不開放個人免費方案使用 Gemini CLI', shown['body'])

    def test_add_account_is_on_the_cli_title_row(self):
        head = part(self.html, 'data-card-key="codex"', '<article')
        self.assertIn('data-action="profile-add" data-id="codex"', head)
        self.assertEqual(self.html.count('data-action="profile-add"'), 3)  # codex, antigravity, gemini can add accounts

    def test_bound_bots(self):
        c = self.cards
        self.assertIn('綁定 Bot：2 個', c['codex']); self.assertIn('寫手', c['codex']); self.assertIn('跟著預設', c['codex'])  # a Bot without its own model follows the default
        self.assertIn('綁定 Bot：1 個', c['codex::w']); self.assertIn('綁定 Bot：1 個', c['antigravity::agw'])
        self.assertIn('綁定 Bot：0 個', c['claude']); self.assertNotIn('還在配', self.html)  # 自動選擇 is not bound to an account

    def test_no_summary_or_help_text_on_top(self):  # #317: the user took out the overview sentence and the paragraph under it
        for gone in ('usage-summary', 'usage-help', '現在能用', '一個帳號一張卡', '自動選用」打開時'): self.assertNotIn(gone, self.html, gone)
        cards = (JS / '32b-cards.js').read_text(encoding='utf-8')
        self.assertNotIn('usageSummary', cards); self.assertNotIn('一個帳號一張卡', cards)
        self.assertIn('綁定 Bot：', self.cards['codex'])

    def test_each_cli_has_a_drag_handle_that_takes_the_keyboard(self):  # #317
        heads = re.findall(r'<div class="usage-family-head"[^>]*>(.*?)<h3', self.html)
        self.assertEqual(len(heads), 6)
        for h in heads:
            self.assertIn('class="drag-handle"', h); self.assertIn('tabindex="0"', h); self.assertIn('role="button"', h); self.assertIn('上下鍵', h)
        fams = "const fams = [{key: 'claude', rows: ['claude', 'claude::sub']}, {key: 'codex', rows: ['codex', 'codex::w']}, {key: 'grok', rows: ['grok']}];"
        got = run(SETUP + fams + """console.log(JSON.stringify([usageOrderStep(fams, 'codex', -1), usageOrderStep(fams, 'codex', 1),
          usageOrderStep(fams, 'claude', -1), usageOrderStep(fams, 'grok', 1), usageOrderStep(fams, 'gone', 1)]))""")
        self.assertEqual(got[0], ['codex', 'codex::w', 'claude', 'claude::sub', 'grok'])
        self.assertEqual(got[1], ['claude', 'claude::sub', 'grok', 'codex', 'codex::w'])
        self.assertEqual(got[2:], [None, None, None])  # already first / last / not shown: nothing to save

    def test_a_new_cli_comes_last(self):  # #317: a CLI added after the order was saved goes after the saved ones
        got = run(SETUP + "state.data.settings = {usageCardOrder: ['claude', 'codex', 'codex::w', 'codex::k', 'codex::n', 'grok', 'gemini', 'gemini::g1', 'antigravity', 'antigravity::agw']}; console.log(JSON.stringify(keysOf(usageFamilies(P)).map(f => f[0])))")
        self.assertEqual(got, ['claude', 'codex', 'grok', 'gemini', 'antigravity', 'cursor'])

    def test_saved_order_still_applies(self):
        got = run(SETUP + "state.data.settings = {usageCardOrder: ['grok', 'codex::w', 'claude', 'codex', 'gone::x'], usageCardSort: 'custom'}; console.log(JSON.stringify(keysOf(usageFamilies(P)).slice(0, 3)))")
        self.assertEqual(got, [['grok', ['grok']], ['codex', ['codex::w', 'codex', 'codex::k', 'codex::n']], ['claude', ['claude']]])

    def test_dragging_saves_the_same_list_of_keys(self):
        fams = "const fams = [{key: 'claude', rows: ['claude', 'claude::sub']}, {key: 'codex', rows: ['codex', 'codex::w', 'codex::k']}, {key: 'grok', rows: ['grok']}];"
        got = run(SETUP + fams + """console.log(JSON.stringify([
          usageOrderAfterMove(fams, 'card', 'grok', 'claude', false), usageOrderAfterMove(fams, 'row', 'codex::k', 'codex', false), usageOrderAfterMove(fams, 'row', 'codex::k', 'claude', true)]))""")
        self.assertEqual(got[0], ['grok', 'claude', 'claude::sub', 'codex', 'codex::w', 'codex::k'])
        self.assertEqual(got[1], ['claude', 'claude::sub', 'codex::k', 'codex', 'codex::w', 'grok'])
        self.assertIsNone(got[2])  # an account does not move to another CLI
        self.assertIn('draggable="true"', self.cards['codex::w'])  # a CLI with several accounts: its cards can be dragged
        self.assertNotIn('draggable="true"', self.cards['grok'])

    def test_layout_is_an_even_grid(self):
        css = (ROOT / 'frontend/style.css').read_text(encoding='utf-8')
        grid = re.search(r'\.usage-grid \{([^}]*)\}', css).group(1)
        self.assertIn('grid-template-columns:repeat(auto-fill, minmax(', grid); self.assertNotIn('align-items:start', grid)
        self.assertRegex(css, r'@media \(max-width: *\d+px\) \{ *\.usage-grid \{ *grid-template-columns: *1fr')
        self.assertRegex(css, r'\.usage-family-head \{[^}]*grid-column: *1 */ *-1')
        fam = re.search(r'\.usage-family \{([^}]*)\}', css).group(1)  # #317: a CLI is one box, so the drop mark goes above or below the whole group
        self.assertNotIn('display:contents', fam.replace(' ', '')); self.assertIn('subgrid', fam)
        self.assertRegex(css, r'\.usage-family\.drop-before'); self.assertRegex(css, r'\.usage-family\.drop-after')
        cards = (JS / '32b-cards.js').read_text(encoding='utf-8')
        self.assertNotIn('<select', cards); self.assertNotIn('usageCardSort', cards)  # #364: no sort menu


class InstallKind(unittest.TestCase):  # #424: the toast says 已安裝 or 已更新到, so the install says which it was
    def test_the_install_says_whether_it_installs_or_updates(self):
        handler = (ROOT / 'backend/zook/handler.py').read_text(encoding='utf-8'); accounts = (ROOT / 'backend/zook/accounts.py').read_text(encoding='utf-8')
        self.assertIn("args, what = install_args(provider), 'update' if find_cli(provider) else 'install'", handler); self.assertRegex(handler, r"LoginFlow\(provider, args, [^\n]*kind=what\)")
        self.assertIn("log=self.lines[-8:], kind=self.kind)", accounts)


class BackendBilling(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('zook_server_for_cards', SERVER)
        cls.m = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(cls.m)

    def test_api_key_sign_ins_count_as_billed(self):
        for method in ('API 金鑰', 'Anthropic Console', 'api_key'): self.assertTrue(self.m.api_billed_method(method), method)
        for method in ('Claude 訂閱帳號', 'ChatGPT 帳號', '', None): self.assertFalse(self.m.api_billed_method(method), method)
        src = (ROOT / 'backend/zook/accounts.py').read_text(encoding='utf-8')
        self.assertRegex(src, r"'api_key': 'API 金鑰'")
        handler = (ROOT / 'backend/zook/handler.py').read_text(encoding='utf-8')
        self.assertNotIn("in ('Anthropic Console', 'API 金鑰')", handler)


if __name__ == '__main__': unittest.main()
