# -*- coding: utf-8 -*-
"""#364 #382 (2026-11-30): 設定 has five tabs and what it no longer offers is fixed. A value an older version saved is dropped or
carried over at load, never an error: 主動性 and 存取範圍 like Grok Bot, the conversation switches on, a phone valid 30 days, backups
kept 14, the 思考強度 and 分工給小幫手 the Bots followed written into each Bot."""
import importlib.util, json, os, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVER = ROOT / 'backend/server.py'


def load():
    spec = importlib.util.spec_from_file_location('zook_server_for_364', SERVER)
    module = importlib.util.module_from_spec(spec); sys.path.insert(0, str(SERVER.parent)); spec.loader.exec_module(module)
    return module


def frontend(): return ''.join(p.read_text(encoding='utf-8') for p in sorted((ROOT / 'frontend/js').glob('*.js')))


OLD = dict(permissionMode='manual', access='folder', accessFolder='/tmp', effort='deep', features=dict(multi=True, image=True),
           voiceLang='ja-JP', streamReplies=False, queueWhenBusy=False, autoCompact=False, keepCli=False, backgroundRuns=False, choiceButtons=False,
           autoUpdateCheck=False, browserAutomation=True, usageCardSort='auto', remoteExpiry=dict(days=0, since='2020-01-01T00:00:00+00:00'),
           backup=dict(auto=True, every='weekly', keep=3))


class FixedAtLoad(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.m = load()

    def store(self, settings, bots):
        self.dir = tempfile.TemporaryDirectory(); self.addCleanup(self.dir.cleanup)
        data = self.m.seeds(); data['settings'].update(json.loads(json.dumps(settings))); data['bots'] = bots
        (Path(self.dir.name) / 'swarmr.json').write_text(json.dumps(data), encoding='utf-8')
        return self.m.Store(self.dir.name)

    def test_old_values_dropped_and_defaults_carried_into_bots(self):
        bots = [dict(id='a', name='A', provider='codex', permissionMode='manual', access='folder', accessFolder='/tmp'),
                dict(id='b', name='B', provider='codex', effort='quick', features=dict(multi=False))]
        store = self.store(OLD, bots)
        st = store.data['settings']
        for key in ('permissionMode', 'access', 'accessFolder', 'effort', 'voiceLang', 'streamReplies', 'queueWhenBusy', 'autoCompact', 'keepCli',
                    'backgroundRuns', 'choiceButtons', 'autoUpdateCheck', 'browserAutomation', 'usageCardSort'):
            self.assertNotIn(key, st, key)
        self.assertEqual(st['features'], dict(image=True))  # 分工給小幫手 is each Bot's own now; 圖片生成 stays one setting
        a, b = store.find('bots', 'a'), store.find('bots', 'b')
        self.assertEqual((a['effort'], a['features']['multi']), ('deep', True))  # it followed 設定: unchanged in what it does
        self.assertEqual((b['effort'], b['features']['multi']), ('quick', False))  # its own choice stays
        self.assertEqual(st['remoteExpiry']['days'], 30); self.assertNotEqual(st['remoteExpiry']['since'], '2020-01-01T00:00:00+00:00')  # counts from now
        self.assertEqual(self.m.backup_settings(store)['keep'], 14)
        # Like Grok Bot: the whole Mac and only the safety boundary asks, whatever an older version saved on the Bot.
        self.assertEqual((self.m.permission_mode(store, a), self.m.bot_scope(a)), ('bypass', ('full', '')))
        held = dict(a, localLimit=True)  # held in by this Mac (a restored backup, another Mac): still its workspace until lifted here
        self.assertEqual((self.m.permission_mode(store, held), self.m.bot_scope(held)), ('manual', ('workspace', '')))

    def test_switches_stay_on_whatever_is_saved(self):
        store = self.store(dict(streamReplies=False, keepCli=False, backgroundRuns=False, autoCompact=False, queueWhenBusy=False, choiceButtons=False), [])  # saved off by an older version
        self.assertTrue(all(f(store) for f in (self.m.stream_on, self.m.live_on, self.m.bg_on, self.m.compact_on, self.m.queue_on, self.m.choices_on)))
        self.assertEqual(self.m.usage_detect_every(store), 30)

    def test_auto_detect_never_right_at_start(self):
        store = self.store({}, []); store.data['usageDetectedAt'] = 1000.0  # long ago
        app = type('App', (), {})(); app.store = store
        self.assertFalse(self.m._detect_usage_due(app, 1000.0 + 3600))  # first look after start: counts from now
        self.assertFalse(self.m._detect_usage_due(app, 1000.0 + 3600 + 600))
        self.assertTrue(self.m._detect_usage_due(app, 1000.0 + 3600 + 1801))

    def test_old_keys_in_a_change_are_ignored_not_an_error(self):
        st = {}
        self.m.update(st, {'permissionMode': 'manual', 'access': 'folder', 'voiceLang': 'xx', 'remoteExpiryDays': 7, 'autoUpdateCheck': False, 'effort': 'deep'}, 'settings')
        self.assertEqual(st, {})
        with self.assertRaises(ValueError): self.m.update({}, {'backup': {'keep': 7}}, 'settings')  # no longer offered


class SettingsPage(unittest.TestCase):
    def test_five_tabs_and_no_fixed_choices(self):
        js = frontend()
        self.assertIn("[['general', '一般'], ['personal', '個人化'], ['model', '模型'], ['device', '裝置'], ['data', '資料控管']]", js)
        for gone in ("'主動性'", "data-permission-mode", "data-bot-default", "data-remote-expiry", "data-voice-lang", "data-keep-cli", "data-auto-update", "data-browser-automation", "data-card-sort", "data-usage-auto", "data-dir-filter", "know-search-form"):
            self.assertNotIn(gone, js, gone)
        self.assertIn('只用在你自己的裝置，不要給別人用你的訂閱。', js)  # #360
        self.assertIn("<h2 class=\"settings-h\">自訂指示</h2>", js)
        menu = js[js.index("['usage','◷','各模型使用量']"):]; menu = menu[:menu.index(']].map')]
        for gone in ("'memory'", "'activity'", "'settings'"): self.assertNotIn(gone, menu)  # 記憶 and 活動紀錄 are in 設定; the gear opens 設定


if __name__ == '__main__': unittest.main()
