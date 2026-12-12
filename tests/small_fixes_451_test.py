# -*- coding: utf-8 -*-
"""#451 deleting Bots and 復原: the toast's button goes when the toast does, 復原 brings back every Bot to its own place and
opens the one that was open, and the same search typed again waits for its answer. #463: an opened schedule text stays open
when the page is drawn again, and the chat is not redrawn under an open modal."""
import http.client, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / 'frontend/js'
NODE = shutil.which('node') or next((p for p in [os.path.expanduser('~/.local/bin/node'), '/opt/homebrew/bin/node', '/usr/local/bin/node'] if os.access(p, os.X_OK)), None)


def source(name): return (JS / name).read_text(encoding='utf-8')


def function(src, name):
    start = src.index('function ' + name + '(')
    depth, i = 0, src.index('{', start)
    while True:
        depth += {'{': 1, '}': -1}.get(src[i], 0); i += 1
        if not depth: return src[start:i]


def line(src, start):
    i = src.index(start); return src[i:src.index('\n', i)]


def run(code):
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / 'h.js'; f.write_text(code, encoding='utf-8')
        out = subprocess.run([NODE, str(f)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, 'needs node to run the page code')
class PageCode(unittest.TestCase):
    def test_the_undo_button_goes_when_the_toast_does(self):  # #451①
        code = r"""
const kids = [], el = {classList: {set: new Set(), add(c) { this.set.add(c); }, remove(c) { this.set.delete(c); }, toggle(c, on) { on ? this.set.add(c) : this.set.delete(c); }},
  set textContent(v) { kids.length = 0; }, append(b) { b.remove = () => kids.splice(kids.indexOf(b), 1); kids.push(b); },
  querySelector: s => kids.find(b => s === '.' + b.className)};
const $ = () => el, document = {createElement: () => ({})};
const timers = []; global.setTimeout = f => timers.push(f); global.clearTimeout = () => {};
__TOAST__
toast('已刪除 Bot', 8000, {label: '復原', run: () => {}});
const before = kids.length; timers.pop()();
console.log(JSON.stringify([before, kids.length, el.classList.set.has('show')]));
""".replace('__TOAST__', function(source('10-chat.js'), 'toast'))
        self.assertEqual(run(code), [1, 0, False])

    def test_undo_brings_back_every_bot_last_first_and_opens_the_one_that_was_open(self):  # #451②④
        code = r"""
const calls = []; let action;
const state = {selected: 'b', unpicked: false};
const toast = (m, ms, a) => { if (a) action = a; };
const post = async p => { calls.push(p); };
const refresh = async () => {};
__AFTER__
(async () => {
  await afterDeleteBots(['a', 'b', 'c']);
  const gone = state.selected;
  await action.run();
  console.log(JSON.stringify([gone, calls, state.selected]));
})();
""".replace('__AFTER__', 'async ' + function(source('34f-multiselect.js'), 'afterDeleteBots'))
        self.assertEqual(run(code), [None, ['bots/c/restore', 'bots/b/restore', 'bots/a/restore'], 'b'])

    def test_the_same_search_typed_again_waits_for_its_answer(self):  # #451③
        code = r"""
const state = {query: 'abc', searchedFor: '', searchHits: []};
const timers = []; global.setTimeout = f => timers.push(f); global.clearTimeout = () => {};
let answer; const api = () => new Promise(r => { answer = r; }), render = () => {}, $ = () => null;
let searchTimer = null, searchSeq = 0;
__SEARCH__
(async () => {
  searchMessages(); timers.shift()(); const old = answer;                  // the search for abc is on its way
  state.query = ''; searchMessages(); const cleared = state.searchedFor;    // cleared
  state.query = 'abc'; searchMessages();                                    // typed again, not searched yet
  old({hits: []}); await new Promise(r => setImmediate(r));                // the old answer comes back now
  console.log(JSON.stringify([cleared === '', state.searchedFor !== state.query]));
})();
""".replace('__SEARCH__', function(source('34-paging.js'), 'searchMessages'))
        self.assertEqual(run(code), [True, True])  # the sidebar's 找不到 waits while searchedFor differs from the query

    def test_an_opened_schedule_text_stays_open_when_drawn_again(self):  # #463②
        models, actions = source('20-models.js'), source('40-actions.js')
        case = actions[actions.index("case 'sched-more': {"):]; case = case[:case.index('break;')]
        code = r"""
__LONG__
__OPEN__
const esc = s => String(s), toggle = () => '', scheduleTitle = x => x.id, scheduleWhen = () => '', scheduleNext = () => null, nextLabel = () => '',
  scheduleTarget = () => '', scheduleTroubleLine = () => '', formatDate = () => '';
const state = {data: {schedules: [{id: 's1', content: 'x'.repeat(80), on: true}, {id: 's2', content: 'y'.repeat(80), on: true}]}};
__PAGE__
const page = () => schedulesPage().replace(/\s+/g, ' ');
const first = page();
const cls = new Set(['sched-content', 'folded']), text = {classList: {toggle: c => cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)}};
const el = {closest: () => ({querySelector: () => text}), setAttribute() {}}, id = 's1';
switch ('sched-more') { __CASE__ }
const again = page();
console.log(JSON.stringify([(first.match(/ folded/g) || []).length, (again.match(/ folded/g) || []).length, again.includes('data-id="s1" aria-expanded="true">收起'), again.includes('data-id="s2" aria-expanded="false">展開')]));
""".replace('__LONG__', line(models, 'const longText')).replace('__OPEN__', line(models, 'const schedOpen')).replace('__PAGE__', function(models, 'schedulesPage')).replace('__CASE__', case + 'break; }')
        self.assertEqual(run(code), [2, 1, True, True])

    def test_the_chat_is_not_redrawn_while_a_modal_is_open(self):  # #463③
        pages = source('30-pages.js')
        code = r"""
let modalOpen = false, asked = 0, applied = 0;
const document = {querySelector: s => s === '.modal' && modalOpen ? {} : null};
const state = {page: 'chat', loads: 1, data: {rev: 1, bots: [{id: 'b', name: 'old'}], groups: [], jobs: []}};
let during = () => {};
const api = async () => { asked++; during(); return {rev: 2, bots: [{id: 'b', name: 'new'}], groups: [], jobs: []}; };
const applyState = d => { applied++; state.data = d; }, startPollers = () => {};
__KEY__
__SYNC__
(async () => {
  modalOpen = true; await syncFromElsewhere(); const before = [asked, applied];        // open before: nothing is asked
  modalOpen = false; during = () => { modalOpen = true; }; await syncFromElsewhere();  // opened while the answer came
  const mid = [asked, applied];
  modalOpen = false; during = () => {}; await syncFromElsewhere();                     // closed: drawn again
  console.log(JSON.stringify([before, mid, [asked, applied], state.data.bots[0].name]));
})();
""".replace('__KEY__', line(pages, 'const syncKey')).replace('__SYNC__', 'async ' + function(pages, 'syncFromElsewhere'))
        self.assertEqual(run(code), [[0, 0], [1, 0], [2, 1], 'new'])


class UndoPlace(unittest.TestCase):  # #451④: 復原 puts each Bot back where it was in the list
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); root = Path(self.temp.name)
        (root / 'assets').mkdir(); (root / 'assets/index.html').write_text('x')
        env = dict(os.environ, PATH='/usr/bin:/bin', ZOOK_SKIP_UPDATE_CHECK='1', ZOOK_NO_INTRO='1', ZOOK_SCHEDULE_TICK='3600', ZOOK_SHELL_ENV='0', ZOOK_SECRETS_DIR=str(root / 'secrets'))
        self.proc = subprocess.Popen([sys.executable, str(ROOT / 'backend/server.py'), '--port', '0', '--data-dir', str(root / 'data'), '--assets', str(root / 'assets')],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        ready = json.loads(self.proc.stdout.readline()); self.port, self.token = ready['port'], ready['token']

    def tearDown(self):
        self.proc.terminate(); self.proc.wait(timeout=5); self.proc.stdout.close(); self.proc.stderr.close(); self.temp.cleanup()

    def req(self, method, path, body=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=15)
        conn.request(method, path, json.dumps(body).encode() if body is not None else None, {'Authorization': 'Bearer ' + self.token})
        resp = conn.getresponse(); data = resp.read(); conn.close()
        return resp.status, json.loads(data)

    def names(self): return [b['name'] for b in self.req('GET', '/api/state')[1]['bots'] if b['name'] in 'ABCDE']

    def test_restored_bots_go_back_to_their_places(self):
        ids = {n: self.req('POST', '/api/bots', {'name': n})[1]['id'] for n in 'ABCDE'}
        self.assertEqual(self.names(), list('ABCDE'))
        for n in 'BD': self.assertEqual(self.req('DELETE', '/api/bots/' + ids[n])[0], 200)
        self.assertEqual(self.names(), list('ACE'))
        for n in 'DB': self.assertEqual(self.req('POST', '/api/bots/%s/restore' % ids[n], {})[0], 200)  # as 復原 does: last deleted first
        self.assertEqual(self.names(), list('ABCDE'))


class BadPlace(unittest.TestCase):  # #451④: place comes from a file; a value that is not a fair index puts the Bot last, never fails
    def test_any_other_place_goes_last(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('zook_server_for_451', ROOT / 'backend/server.py')
        m = importlib.util.module_from_spec(spec); sys.path.insert(0, str(ROOT / 'backend')); spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as d:
            store = m.Store(Path(d) / 'data'); store.data['bots'][:] = [dict(id='a', name='A', messages=[], chats=[]), dict(id='b', name='B', messages=[], chats=[])]
            for place, at in ((2 ** 63, 2), (10 ** 30, 2), (-1, 2), (True, 2), ('1', 2), (None, 2), (1.0, 2), ([1], 2), (1, 1), (0, 0), (9, 2)):
                store.data['deletedBots'] = [dict(id='d', name='D', messages=[], chats=[], place=place)]
                m.restore_bot(store, 'd')
                self.assertEqual([b['id'] for b in store.data['bots']].index('d'), at, place)
                self.assertNotIn('place', store.find('bots', 'd'))
                store.data['bots'][:] = [b for b in store.data['bots'] if b['id'] != 'd']

    def test_opening_a_search_hit_clears_the_search(self):  # #451③: the same words typed next wait for their search
        self.assertIn("state.query = ''; state.searchedFor = ''; state.searchHits = [];", source('40-actions.js'))


if __name__ == '__main__':
    unittest.main()
