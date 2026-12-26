# -*- coding: utf-8 -*-
"""A redraw nobody asked for does not take away what the user is in the middle of: words being composed with an input method, a
button held down, words selected in the conversation, a field being typed in, and what is typed and not sent in each conversation."""
import json, os, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'frontend/js'
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)


def source(name): return (JS / name).read_text(encoding='utf-8')


def part(text, start, end):
    a = text.index(start)
    return text[a:text.index(end, a) + len(end)]


# render() itself (20-models.js) and 22-redraw.js on a small page: a message box, a settings field, a button and the conversation.
PAGE = r"""
const later = (ms = 5) => new Promise(r => setTimeout(r, ms));
const listeners = {};  // type -> [{fn, capture}]
const on = capture => (type, fn, how) => (listeners[type] = listeners[type] || []).push({fn, capture: how === true, at: capture});
class Event { constructor(type, init = {}) { this.type = type; Object.assign(this, {button: 0}, init); } preventDefault() {} stopPropagation() { this.stopped = true; } stopImmediatePropagation() { this.stopped = this.now = true; } }
function fire(target, type, init = {}) {
  const e = new Event(type, init); e.target = target;
  const run = list => { for (const l of list) { if (e.now) return; l.fn(e); } }, all = listeners[type] || [];
  run(all.filter(l => l.capture && l.at === 'window')); if (e.stopped) return e;
  run(all.filter(l => l.capture && l.at === 'document')); if (e.stopped) return e;
  if (target.own?.[type]) { const own = target.own[type]; target.own[type] = own.filter(l => !l.once); own.forEach(l => l.fn(e)); }
  if (target.isConnected !== false) run(all.filter(l => !l.capture));
  return e;
}
class El {
  constructor(id, value = '', o = {}) { Object.assign(this, {id, value, defaultValue: value, isConnected: true, dataset: {}, own: {}, selectionStart: 0, selectionEnd: 0, scrollTop: 0, scrollHeight: 0, clientHeight: 0, style: {}, kind: 'text'}, o); }
  get attributes() { return Object.entries(this.dataset).map(([k, v]) => ({name: 'data-' + k, value: v})); }
  focus() { document.activeElement = this; }
  setSelectionRange(a, b) { this.selectionStart = a; this.selectionEnd = b; }
  addEventListener(type, fn, o) { (this.own[type] = this.own[type] || []).push({fn, once: !!o?.once}); }
  dispatchEvent(e) { fire(this, e.type); }
  matches(sel) { return sel.startsWith('input') ? this.kind === 'text' : sel.startsWith('button') ? this.kind === 'button' && !!this.keyboard : false; }
  closest(sel) { return sel.startsWith('button') && this.kind === 'button' ? this : null; }
  contains(x) { return x === this; }
  scrollTo() {} querySelector() { return null; } insertAdjacentHTML() {}
}
const CSS = {escape: s => s};
let page = {}, relay = 'wss://old', selection = '';
const body = {id: 'body'}, document = {activeElement: body, body, addEventListener: on('document'), querySelectorAll: () => [], querySelector: () => null};
const store = {}, sessionStorage = {getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = v; }, removeItem: k => delete store[k]};
const window = {addEventListener: on('window'), getSelection: () => ({isCollapsed: !selection, anchorNode: page.conversation, focusNode: page.conversation, toString: () => selection})};
let drawn = 0;
const build = () => ({'chat-input': new El('chat-input'), relay: Object.assign(new El('', relay), {dataset: {remoteRelay: ''}}), rules: new El('rules-box'), open: new El('', '', {kind: 'button', dataset: {action: 'toggle-detail'}}), conversation: new El('conversation')});
const app = {
  contains: el => Object.values(page).includes(el), querySelector: s => $(s),
  set innerHTML(_) {  // what a browser does: the field in use is told it changed and was left, then everything is new
    const a = document.activeElement;
    if (a !== body && a.kind === 'text' && a.value !== a.defaultValue && a.id !== 'chat-input') fire(a, 'change');
    if (a !== body) fire(a, 'focusout');
    Object.values(page).forEach(x => { x.isConnected = false; }); document.activeElement = body; page = build(); drawn++;
  },
};
function $(s) { return s === '[data-remote-relay]' ? page.relay : s.startsWith('button[data-action="toggle-detail"]') ? page.open : s.startsWith('#') ? page[s.slice(1)] || (s === '#rules-box' ? page.rules : null) : null; }
const state = {page: 'chat', selected: 'a', data: {settings: {}}, folds: {}};
const expired = false, applyLook = () => {}, sidebar = () => '', chat = () => '', groupChat = () => '', activeGroup = () => null, activeBot = () => ({name: 'A'}), esc = s => s, sideScrollKeep = () => () => {}, updateMentionMenu = () => {}, updateInputMirror = () => {}, saveLastOpen = () => {}, keepFocus = () => true, updateChatNav = () => {}, settingsAfterRender = () => {}, loadModels = () => {}, drawOverviewChart = () => {};
const pendingKey = () => 'bot:' + state.selected;
__FOCUS__
__RENDER__
__HOLD__
app.innerHTML = ''; render(); drawn = 0;
const type = (el, value) => { el.focus(); el.value = value; el.setSelectionRange(value.length, value.length); fire(el, 'input'); };
(async () => { const out = {};
__STEPS__
  console.log(JSON.stringify(out)); process.exit(0); })().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(NODE, 'needs node')
class RedrawHold(unittest.TestCase):
    def run_page(self, steps):
        models, hold = source('20-models.js'), JS / '22-redraw.js'
        code = PAGE.replace('__RENDER__', part(models, '  function render(keepScroll', '\n  }\n')).replace('__HOLD__', source('22-redraw.js') if hold.exists() else '')
        code = code.replace('__FOCUS__', '' if hold.exists() else 'const focusedControl = () => null, restoreControlFocus = () => {};').replace('__STEPS__', steps)
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'h.js'; f.write_text(code, encoding='utf-8')
            out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
        if out.returncode: raise AssertionError(out.stderr)
        return json.loads(out.stdout.strip().splitlines()[-1])

    def test_waits_while_words_are_composed_then_draws_once(self):
        out = self.run_page(r"""
          const box = page['chat-input']; box.focus(); fire(box, 'compositionstart'); box.value = '請幫我ㄓㄨ'; fire(box, 'input', {isComposing: true});
          render(true); render(true); out.during = drawn; out.same = page['chat-input'] === box;
          box.value = '請幫我注'; let heard = ''; page['chat-input'].addEventListener('input', () => { heard = box.value; });
          fire(box, 'compositionend'); await later(20);
          out.after = drawn; out.value = page['chat-input'].value; out.focus = document.activeElement === page['chat-input']; out.heard = heard;""")
        self.assertEqual(out, {'during': 0, 'same': True, 'after': 1, 'value': '請幫我注', 'focus': True, 'heard': '請幫我注'})

    def test_words_left_half_composed_hold_the_page_for_a_minute_at_most(self):
        out = self.run_page(r"""
          const real = Date.now; let ahead = 0; Date.now = () => real() + ahead;
          const box = page['chat-input']; box.focus(); fire(box, 'compositionstart'); ahead = 50000;
          box.value = '請幫我ㄓㄨ'; fire(box, 'compositionupdate'); fire(box, 'input', {isComposing: true});
          ahead = 100000; render(true); out.typing = drawn;  // 50 seconds after the last key
          ahead = 111000; render(true); out.left = drawn; out.value = page['chat-input'].value; out.focus = document.activeElement === page['chat-input'];""")
        self.assertEqual(out, {'typing': 0, 'left': 1, 'value': '請幫我ㄓㄨ', 'focus': True})

    def test_opening_another_conversation_does_not_wait(self):
        out = self.run_page(r"""
          const box = page['chat-input']; box.focus(); fire(box, 'compositionstart'); state.selected = 'b'; render(); out.drawn = drawn;
          render(true); out.next = drawn;  // the box being composed in is gone: nothing left to wait for""")
        self.assertEqual(out, {'drawn': 1, 'next': 2})

    def test_waits_while_the_button_is_down_so_the_click_still_lands(self):
        out = self.run_page(r"""
          fire(page.open, 'pointerdown'); render(true); out.during = drawn; const pressed = page.open;
          fire(pressed, 'pointerup'); out.landed = pressed.isConnected; await later(20); out.after = drawn;
          fire(page.open, 'pointerdown'); render(true); fire(page.open, 'pointercancel'); await later(20); out.cancelled = drawn;""")
        self.assertEqual(out, {'during': 0, 'landed': True, 'after': 1, 'cancelled': 2})

    def test_waits_while_words_are_selected_but_not_for_what_the_user_does_next(self):
        out = self.run_page(r"""
          selection = '電話'; fire(document, 'selectionchange'); fire(page.conversation, 'click'); render(true); out.selected = drawn;
          selection = ''; fire(document, 'selectionchange'); await later(20); out.cleared = drawn;
          selection = '  '; fire(document, 'selectionchange'); render(true); out.blank = drawn;
          selection = '電話'; fire(document, 'selectionchange'); fire(page.open, 'click'); render(true); out.acted = drawn;""")
        self.assertEqual(out, {'selected': 0, 'cleared': 1, 'blank': 2, 'acted': 3})

    def test_files_dropped_a_moved_bot_and_esc_are_drawn_at_once_with_words_selected(self):
        out = self.run_page(r"""
          out.now = [];
          for (const [type, init] of [['drop', {}], ['dragend', {}], ['keydown', {key: 'Escape'}], ['keydown', {key: 'a'}], ['keydown', {key: 'Escape', isComposing: true}]]) {
            selection = '電話'; fire(document, 'selectionchange'); const before = drawn; fire(page.open, type, init); render(true); out.now.push(drawn - before);
            selection = ''; fire(document, 'selectionchange'); await later(20);
          }""")
        self.assertEqual(out, {'now': [1, 1, 1, 0, 0]})

    def test_a_field_keeps_its_words_and_the_keyboard_and_is_not_saved_by_a_redraw(self):
        out = self.run_page(r"""
          const saved = []; document.addEventListener('change', e => { if (e.target.dataset.remoteRelay !== undefined) saved.push(e.target.value); });
          type(page.relay, 'wss://ne'); page.relay.setSelectionRange(3, 3); render(true);
          out.value = page.relay.value; out.focus = document.activeElement === page.relay; out.at = page.relay.selectionStart; out.early = [...saved];
          page.relay.value = 'wss://new'; fire(page.relay, 'focusout'); out.saved = saved;""")
        self.assertEqual(out, {'value': 'wss://ne', 'focus': True, 'at': 3, 'early': [], 'saved': ['wss://new']})

    def test_a_button_used_with_the_keyboard_keeps_it(self):
        out = self.run_page(r"""
          page.open.keyboard = true; page.open.focus(); render(true); out.keyboard = document.activeElement === page.open;
          document.activeElement = body; page.open.focus(); render(true); out.mouse = document.activeElement === page.open;""")
        self.assertEqual(out, {'keyboard': True, 'mouse': False})

    def test_the_keyboard_goes_back_to_the_same_button_among_several_alike(self):
        out = self.run_page(r"""
          // Buttons of the page as the browser would find them: by every [data-...] the selector names.
          const button = data => new El('', '', {kind: 'button', keyboard: true, dataset: data});
          let list = []; const find = sel => list.filter(b => [...sel.matchAll(/\[data-([a-z-]+)="([^"]*)"\]/g)].every(m => b.dataset[m[1]] === m[2]));
          app.querySelector = sel => find(sel)[0] || null;
          const back = (...all) => { list = all.map(button); document.activeElement = list[1]; const k = focusedControl(); list = all.map(button); document.activeElement = body; restoreControlFocus(k); return list.indexOf(document.activeElement); };
          out.name = back({action: 'connector-go', name: '甲'}, {action: 'connector-go', name: '乙'});
          out.pane = back({action: 'open-privacy', pane: 'a'}, {action: 'open-privacy', pane: 'b'});
          out.step = back({action: 'reply-version', id: '1', step: '-1'}, {action: 'reply-version', id: '1', step: '1'});
          out.id = back({action: 'open', id: '1'}, {action: 'open', id: '2'});""")
        self.assertEqual(out, {'name': 1, 'pane': 1, 'step': 1, 'id': 1})

    def test_each_conversation_keeps_its_own_unsent_words_through_a_reload(self):
        out = self.run_page(r"""
          type(page['chat-input'], '給甲的話'); state.selected = 'b'; render(); out.other = page['chat-input'].value;
          type(page['chat-input'], '給乙的話'); state.selected = 'a'; render(); out.back = page['chat-input'].value;
          out.kept = JSON.parse(store['zook-drafts'] || '{}');
          page['chat-input'].value = ''; render(true); out.sent = [page['chat-input'].value, JSON.parse(store['zook-drafts'] || '{}')];""")
        self.assertEqual(out, {'other': '', 'back': '給甲的話', 'kept': {'bot:a': '給甲的話', 'bot:b': '給乙的話'}, 'sent': ['', {'bot:b': '給乙的話'}]})

    def test_esc_that_closes_the_word_list_closes_nothing_else(self):
        out = self.run_page(r"""
          let closed = 0; document.addEventListener('keydown', e => { if (e.key === 'Escape') closed++; }, true);
          fire(page.relay, 'keydown', {key: 'Escape', isComposing: true}); fire(page.relay, 'keydown', {key: 'Escape', keyCode: 229}); out.composing = closed;
          fire(page.relay, 'keydown', {key: 'Escape', keyCode: 27}); out.plain = closed;""")
        self.assertEqual(out, {'composing': 0, 'plain': 1})

    def test_half_composed_rules_are_not_saved(self):
        code = "const calls = []; let saveRules = {timer: 0}, state = {data: {settings: {rules: '舊的'}}}, soon = () => {}, clearTimeout = () => {}, setTimeout = (f, ms) => { calls.push(ms); return 1; }, fn;\n" \
               "const document = {addEventListener: (t, f) => { fn = f; }};\n" + part(source('38c-settings.js'), "  document.addEventListener('input', e => {\n    if (e.target.name === 'modelCustom'", '\n  });\n') + \
               "const box = v => ({name: 'rules', value: v, closest: () => ({})});\nfn({target: box('用ㄈㄢ'), isComposing: true}); const during = [state.rulesDraft, calls.length]; fn({target: box('用繁')});\nconsole.log(JSON.stringify([during, state.rulesDraft, calls.length, state.rulesBase]));"
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'h.js'; f.write_text(code, encoding='utf-8')
            out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr); self.assertEqual(json.loads(out.stdout), [['用ㄈㄢ', 0], '用繁', 1, '舊的'])  # and what it was before typing began goes with it

    def test_a_cli_signed_out_redraws_the_conversation(self):
        line = next(l for l in source('30-pages.js').splitlines() if l.strip().startswith('const syncKey'))
        code = line + "\nconst d = signedIn => ({bots: [], groups: [], schedules: [], jobs: [], rings: [{id: 'codex', signedIn, issue: '', week: 40}]});\n" \
                      "const used = d(true); used.rings[0].week = 39;\nconsole.log(JSON.stringify([syncKey(d(null)) === syncKey(d(false)), syncKey(d(true)) === syncKey(used)]));"
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'h.js'; f.write_text(code, encoding='utf-8')
            out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(out.stdout), [False, True])  # the figures alone still redraw nothing


if __name__ == '__main__':
    unittest.main()
