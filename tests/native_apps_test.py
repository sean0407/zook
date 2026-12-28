# -*- coding: utf-8 -*-
"""The Mac window and the iPhone App, read from their source (neither can be opened in a test run): menus, colors, recovery of
the page, voice input, and what the phone says and keeps."""
import re, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def source(path): return (ROOT / path).read_text(encoding='utf-8')


def body(text, start):
    text = text[text.index(start):]
    return text[:text.index('\n    }\n')]


class MacWindow(unittest.TestCase):
    def setUp(self): self.app = source('native/Zook.swift')

    def test_redo_is_in_the_menu(self): self.assertIn('("重做", "redo:", "Z")', self.app)

    def test_page_is_loaded_again_but_not_forever(self):
        ended = body(self.app, 'func webViewWebContentProcessDidTerminate(')
        self.assertIn('voice.stop()', ended); self.assertIn('if pageCrashes.count <= 3 { signIn(); return }', ended)
        self.assertIn('重新載入', ended)

    def test_colors_follow_light_and_dark(self):
        self.assertNotIn('underPageBackgroundColor = .white', self.app); self.assertNotIn('calibratedWhite: 0.98', self.app)
        self.assertIn('prefers-color-scheme:dark', self.app); self.assertIn('.darkAqua : .aqua); matchBackground()', self.app)

    def test_voice_says_when_it_was_cut_off(self):
        voice = source('native/Voice.swift')
        self.assertIn('!self.stopping, !VoiceInput.nothingSaid(error) { self.finish(failed: "interrupted") }', voice)
        finish = body(voice, 'private func finish(')
        self.assertLess(finish.index('stopAudio()'), finish.index('fail(reason)'))
        self.assertIn("interrupted: '語音辨識中斷，請再試一次。'", source('frontend/js/39-upkeep.js'))

    def test_license_goes_along(self):
        self.assertIn('LICENSE" "$APP/Contents/Resources/LICENSE"', source('scripts/build.sh'))
        self.assertIn('trademarks', source('README.md')); self.assertIn('商標', source('README.zh-TW.md'))


class Phone(unittest.TestCase):
    def setUp(self):
        self.app, self.chat = source('ios/ZookMobile/App.swift'), source('ios/ZookMobile/Views/ChatView.swift')
        self.home, self.pair = source('ios/ZookMobile/Views/HomeView.swift'), source('ios/ZookMobile/Views/PairView.swift')

    def test_directions_use_the_names_on_the_mac(self):
        tab = source('frontend/js/38e-settingtabs.js')
        self.assertIn('配對新手機</button>', tab); self.assertRegex(tab, r"'裝置'")
        self.assertIn('設定 → 裝置 → 配對新手機', self.pair); self.assertIn('設定 → 裝置」', self.home)
        self.assertIn('按「掃描 QR code」', source('frontend/js/20-models.js')); self.assertIn('Label("掃描 QR code"', self.pair)
        for text in (self.pair, self.home): self.assertNotIn('遠端連線', text)
        self.assertNotIn('主動性', self.home)

    def test_a_link_asks_before_pairing(self):
        ask = body(self.pair, 'private func ask(')
        self.assertIn('asking = payload', ask); self.assertNotIn('pair(', ask.replace('PairingPayload(', ''))
        self.assertEqual(len(re.findall(r'(?<!func )\bpair\(', self.pair)), 2 + self.pair.count('model.pair('))  # a scan here, and 配對 in the question
        self.assertIn('Button("配對") { pair(payload.url) }', self.pair); self.assertIn('payload.relay', self.pair)

    def test_unsent_text_outlives_the_screen(self):
        self.assertNotRegex(self.chat, r'@State private var (draft|photos|sendId|sending|heard)\b')
        self.assertIn('kept: model.draft(for: id)', self.home)
        draft = self.app[self.app.index('final class ChatDraft'):]; draft = draft[:draft.index('\n}\n')]
        self.assertNotIn('UserDefaults', draft); self.assertIn('drafts = [:]', body(self.app, 'func forgetAll()')); self.assertIn('forgetAll()', body(self.app, 'func unpair()'))

    def test_a_new_bot_is_sent_with_the_id_of_its_form(self):
        self.assertIn('clientId: formId', self.home); self.assertIn('"clientId": clientId])', source('ios/ZookMobile/Core/Models.swift'))

    def test_only_a_greeted_connection_counts_as_refused(self):
        link = source('ios/ZookMobile/Core/ZookLink.swift')  # the rule itself is run by ios/MacCheck
        self.assertIn('if ZookLink.refused(code: code, hadSession: hadSession, greeted: greeted, after: ContinuousClock.now - began) {', link)
        self.assertIn('began = .now', body(link, 'private func connect()'))


if __name__ == '__main__': unittest.main()
