# -*- coding: utf-8 -*-
"""The phone paired with several Macs (#414): the first one in the user's order that is on takes a message, a Bot is only
sent to a Mac that has it, and the one pairing an older phone kept becomes the first in the list.

The rules are in ios/ZookMobile/Core/MacChoice.swift; ios/MacCheck/main.swift checks them. This test compiles both for the
Mac with swiftc and runs the check, and reads the App's code to see it goes through those rules."""
import os, re, shutil, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'ios' / 'ZookMobile' / 'Core'
CHECK = ROOT / 'ios' / 'MacCheck' / 'main.swift'
SWIFTC = '/usr/bin/swiftc'


class MacChoiceCheck(unittest.TestCase):
    def test_rules_compile_and_pass(self):
        files = [CORE / (name + '.swift') for name in ('MacChoice', 'PairingStore', 'Models', 'ZookLink', 'RemoteCore')]
        self.assertTrue(CHECK.exists() and all(f.exists() for f in files))
        if not os.path.exists(SWIFTC) or not shutil.which('xcrun'): self.skipTest('no swiftc on this machine')
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'maccheck')
            env = dict(os.environ, CLANG_MODULE_CACHE_PATH=os.path.join(tmp, 'mc'))
            made = subprocess.run([SWIFTC, '-swift-version', '5'] + [str(f) for f in files] + [str(CHECK), '-o', out], capture_output=True, text=True, timeout=600, env=env)
            self.assertEqual(made.returncode, 0, made.stderr[-2000:])
            ran = subprocess.run([out], capture_output=True, text=True, timeout=60)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            self.assertIn('mac choice: ok', ran.stdout)


class AppUsesTheRules(unittest.TestCase):
    def setUp(self):
        self.app = (ROOT / 'ios/ZookMobile/App.swift').read_text(encoding='utf-8')
        self.chat = (ROOT / 'ios/ZookMobile/Views/ChatView.swift').read_text(encoding='utf-8')

    def test_pairings_stay_in_the_keychain_and_old_ones_upgrade(self):
        store = self.app[self.app.index('struct PhoneKeychain'):]; store = store[:store.index('\n}\n')]
        self.assertIn('PairingList.decode(', (CORE / 'PairingStore.swift').read_text(encoding='utf-8')); self.assertIn('kSecAttrAccessibleWhenUnlockedThisDeviceOnly', store)
        self.assertNotRegex(self.app, r'UserDefaults[^\n]*(privateKey|credentials)', 'keys never leave the Keychain')

    def test_a_list_that_cannot_be_read_is_not_an_unpaired_phone(self):
        read = self.app[self.app.index('func read() -> KeychainRead'):]; read = read[:read.index('\n    }\n')]
        self.assertIn('case errSecItemNotFound: return .missing', read); self.assertIn('default: return .unreadable', read)
        root = (ROOT / 'ios/ZookMobile/Views/RootView.swift').read_text(encoding='utf-8')
        self.assertLess(root.index('model.locked'), root.index('model.pairingProblem')); self.assertLess(root.index('model.pairingProblem'), root.index('PairView()'))
        store = (CORE / 'PairingStore.swift').read_text(encoding='utf-8')
        self.assertIn('暫時讀不到配對資料，請解鎖手機後再試', store); self.assertIn('"配對資料讀不出來"', store)
        self.assertIn('model.pairingProblem == nil, model.macs.isEmpty { model.pendingCode', self.app, 'a link does not start pairing meanwhile')
        # Every change goes through the store, which reads first; only the phone's Keychain itself writes or deletes the item.
        model = self.app[self.app.index('final class AppModel'):]
        self.assertNotIn('SecItem', model); self.assertNotIn('PhoneKeychain().', model); self.assertEqual(model.count('PhoneKeychain()'), 1)
        body = lambda name: model[model.index(name):][:model[model.index(name):].index('\n    }\n')]
        pair = body('func pair(code')
        self.assertLess(pair.index('try store.load('), pair.index('ZookLink.pair('), 'a one-time code is not used up while the list cannot be read')
        self.assertLess(pair.index('try store.change('), pair.index('macs = '))
        unpair = body('func unpair()'); self.assertLess(unpair.index('try store.change'), unpair.index('forgetAll()'), 'not shown as unpaired while the pairings are still saved')
        self.assertIn('return }', unpair[unpair.index('catch'):unpair.index('forgetAll()')])
        self.assertIn('if active, pairingProblem != nil { loadPairings() }', body('func scene('))

    def test_broken_pairings_are_replaced_only_after_asking(self):
        view = (ROOT / 'ios/ZookMobile/Views/PairingProblemView.swift').read_text(encoding='utf-8')
        self.assertIn('Button("再試一次"', view); self.assertRegex(view, r'if problem == \.damaged \{ Button\("重新配對"\) \{ asking = true \}')
        alert = view[view.index('.alert('):]; self.assertIn('role: .destructive) { startOver() }', alert); self.assertEqual(view.count('startOver()'), 1, 'only from the question')
        for words in ('取代', 'Mac 清單', '重新產生配對碼'): self.assertIn(words, alert)
        self.assertEqual(self.app.count('startingOver = true'), 1); self.assertIn('startingOver = true', self.app[self.app.index('func startOver()'):][:300])

    def test_messages_go_through_the_choice(self):
        self.assertIn('MacChoice.route(', self.app); self.assertIn('MacChoice.first(', self.app)
        self.assertNotRegex(self.chat, r'model\.api\b(?!\()', 'a conversation talks to the Mac chosen for it, not just the first one')
        self.assertIn('pin: pins[id]', self.app)
        for name in ('private func send()', 'private func pick('):
            body = self.chat[self.chat.index(name):]; body = body[:body.index('\n    }\n')]
            self.assertIn('model.pin(id, on: target)', body[:body.index('Task {')], name + ' pins before sending')
            self.assertIn('model.pin(id, on: target)', body[body.index('Task {'):], name + ' pins again once the Mac took it')

    def test_each_mac_is_read_on_its_own(self):
        refresh = self.app[self.app.index('func refreshHome()'):]; refresh = refresh[:refresh.index('\n    }\n')]
        self.assertIn('withTaskGroup', refresh); self.assertNotIn('for mac in macs', refresh)
        self.assertIn('reading[mac.id] !== link', self.app)

    def test_a_failed_send_lets_go_and_the_open_conversation_goes_along(self):
        failed = self.chat[self.chat.index('func failed(_ error: Error)'):]; failed = failed[:failed.index('\n    }\n')]
        self.assertIn('case .notSent?: model.unpin(id)', failed); self.assertIn('where status != 502: model.unpin(id)', failed)
        self.assertEqual(failed.count('unpin'), 2, 'only a message that surely did not go lets go')
        link = (ROOT / 'ios/ZookMobile/Core/ZookLink.swift').read_text(encoding='utf-8')
        request = link[link.index('func request('):]; request = request[:request.index('for frame in frames')]
        self.assertNotIn('LinkError.macOffline', request, 'before anything is written out the error says notSent')
        self.assertIn('sendId = UUID().uuidString  // refused', failed, 'a refused message is a new one when tried again')

    def test_what_you_see_is_what_you_send(self):
        # #190: the phone names what is on its screen, sends only once it shows the Mac that takes it, and asks again after 收到.
        models = (ROOT / 'ios/ZookMobile/Core/Models.swift').read_text(encoding='utf-8')
        self.assertIn('body["chatId"] = shown.chat; body["lastId"] = shown.last', models)
        self.assertIn('openChat.map { ($0, messages.last { $0.status != "queued" }?.id ?? "") }', self.chat)
        self.assertIn('shownOn == model.handler(for: id)?.id', self.chat); self.assertIn('|| sending || !ready)', self.chat)
        refresh = self.chat[self.chat.index('private func refresh()'):]; refresh = refresh[:refresh.index('\n    }\n')]
        self.assertEqual(refresh.count('guard model.handler(for: id) == from else { return }'), 2, 'a late read from the Mac before is dropped')
        self.assertIn('shownOn = from?.id', refresh)
        for name in ('private func send()', 'private func pick('):
            body = self.chat[self.chat.index(name):]; body = body[:body.index('\n    }\n')]
            self.assertIn('ready, let api = model.api(on: target)', body); self.assertIn('try await deliver(api', body)
        deliver = self.chat[self.chat.index('private func deliver('):]; deliver = deliver[:deliver.index('\n    }\n')]
        self.assertIn('clientId: clientId, shown: shown', deliver); self.assertIn('return false', deliver)
        self.assertIn('catch LinkError.notSent where heard.contains(clientId) { throw LinkError.macOffline }', deliver, 'once the Mac said 收到, a cut-off ask keeps it held')
        self.assertLess(deliver.index('catch LinkError.notSent where heard'), deliver.index('heard.insert(clientId)'))
        send = self.chat[self.chat.index('private func send()'):]; send = send[:send.index('\n    }\n')]
        self.assertNotIn('draft = ""', send, 'what is typed while it goes stays'); self.assertIn('draft.hasPrefix(typed)', send)
        schedules = (ROOT / 'ios/ZookMobile/Views/SchedulesView.swift').read_text(encoding='utf-8')
        self.assertIn('let mac = from', schedules); self.assertNotIn('model.api else', schedules); self.assertIn('await load(on: mac)', schedules)
        self.assertIn('openChat = view.openChatId', self.chat); self.assertIn('once = picks[key] ?? UUID().uuidString', self.chat)

    def test_seen_is_what_the_shown_mac_has(self):
        unread = self.app[self.app.index('func unread('):]; self.assertIn('seenMark(id, on: handler(for: id))', unread[:300])
        body = self.chat[self.chat.index('private func refresh()'):]
        self.assertLess(body.index('model.seenMark('), body.index('try await api.'), 'the seen time is taken before the conversation is read')
        self.assertIn('model.markSeen(id, at: seenAt)', body); self.assertIn('MacChoice.lastAt(id, in: homes[$0.id])', self.app)


if __name__ == '__main__': unittest.main()
