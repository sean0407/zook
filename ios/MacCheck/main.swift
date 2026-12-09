// Checks which paired Mac takes the phone's messages (#414) on the Mac, no simulator needed; tests/ios_macs_test.py runs it:
//   swiftc ios/ZookMobile/Core/{MacChoice,Models,ZookLink,RemoteCore}.swift ios/MacCheck/main.swift -o maccheck && ./maccheck
import Foundation

var failures = 0
func expect(_ ok: Bool, _ what: String) { if !ok { print("FAIL: \(what)"); failures += 1 } }

func creds(_ room: String) -> Credentials { Credentials(privateKey: "k" + room, relay: "wss://relay", room: room, hostKey: "h" + room, device: "d" + room) }
let office = PairedMac(credentials: creds("office"), name: "辦公室 Mac"), home = PairedMac(credentials: creds("home"), name: "家裡 Mac")

// Upgrading: the one pairing a phone kept before becomes the first in the list; the new format reads back as it was saved.
let old = try! JSONEncoder().encode(creds("office"))
expect(PairingList.decode(old) == [PairedMac(credentials: creds("office"), name: "")], "an old single pairing becomes the first Mac")
expect(PairingList.decode(PairingList.encode([home, office])!) == [home, office], "the list keeps its order")
expect(PairingList.decode(Data("nonsense".utf8)).isEmpty, "unreadable data is no pairing")

// Scanning: a new Mac goes last; the same Mac again keeps its place and its name.
var list = PairingList.adding(office, to: [])
list = PairingList.adding(home, to: list)
expect(list.map(\.name) == ["辦公室 Mac", "家裡 Mac"], "a second Mac goes last")
var again = office; again.credentials.privateKey = "new"; again.name = ""
list = PairingList.adding(again, to: list)
expect(list.count == 2 && list[0].credentials.privateKey == "new" && list[0].name == "辦公室 Mac", "pairing the same Mac again replaces it in place")

// 「Mac 優先順序」.
expect(PairingList.placing(home.id, at: 0, in: [office, home]).map(\.id) == [home.id, office.id], "choosing the first Mac swaps")
expect(PairingList.placing("gone", at: 0, in: [office, home]).map(\.id) == [office.id, home.id], "an unknown Mac changes nothing")
expect(PairingList.placing(home.id, at: 5, in: [office, home]).map(\.id) == [office.id, home.id], "a place out of range changes nothing")

// Choosing: the first one in order that is on.
let order = [office.id, home.id]
expect(MacChoice.first(order: order, online: [office.id, home.id]) == office.id, "both on: only the first takes it")
expect(MacChoice.first(order: order, online: [home.id]) == home.id, "the first is off: the next one takes it")
expect(MacChoice.first(order: order, online: []) == nil, "none on: nobody")

// A Bot is sent only to a Mac that has it.
let holders: [String: Set<String>] = [office.id: ["shared", "officeOnly"], home.id: ["shared", "homeOnly"]]
expect(MacChoice.route("shared", order: order, online: [office.id, home.id], holders: holders) == office.id, "a synced Bot: the first Mac")
expect(MacChoice.route("shared", order: order, online: [home.id], holders: holders) == home.id, "a synced Bot, office off: home")
expect(MacChoice.route("homeOnly", order: order, online: [office.id, home.id], holders: holders) == home.id, "a Bot only at home goes home even when office is first")
expect(MacChoice.route("officeOnly", order: order, online: [home.id], holders: holders) == nil, "a Bot only on a Mac that is off is not sent anywhere")
expect(MacChoice.route("shared", order: order, online: [office.id, home.id], holders: holders, running: [home.id: ["shared"]]) == home.id, "a Bot answering at home stays there until done")
expect(MacChoice.route("shared", order: order, online: [office.id], holders: holders, running: [home.id: ["shared"]]) == nil, "its Mac out of reach while answering: not sent to the other one")
expect(MacChoice.onlyOn("officeOnly", order: order, holders: holders) == office.id, "labelled 只在 辦公室 Mac")
expect(MacChoice.onlyOn("shared", order: order, holders: holders) == nil, "a synced Bot has no label")
expect(MacChoice.onlyOn("officeOnly", order: [office.id], holders: holders) == nil, "one Mac paired: no labels")
expect(MacChoice.onlyOn("officeOnly", order: order, holders: [office.id: ["officeOnly"]]) == nil, "a Mac not yet heard from: no label")

// One home screen from both.
func bot(_ id: String, _ last: String, running: Bool = false, pending: Int = 0) -> BotSummary {
    BotSummary(id: id, name: id, color: nil, shape: nil, section: "團隊", pinned: false, model: "", preview: "at " + last, lastAt: last, running: running, pending: pending, jobTitle: nil)
}
let homes: [String: Home] = [
    office.id: Home(bots: [bot("shared", "2026-12-10T09:00"), bot("officeOnly", "1", running: true, pending: 1)], groups: [], sections: ["團隊"], pending: 1),
    home.id: Home(bots: [bot("shared", "2026-12-10T10:00", running: true), bot("homeOnly", "1")], groups: [], sections: ["團隊", "家"], pending: 0),
]
let both = MacChoice.merge(homes, order: order, online: [office.id, home.id])!
expect(both.bots.map(\.id) == ["shared", "officeOnly", "homeOnly"], "every Bot once")
expect(both.bots[0].preview == "at 2026-12-10T10:00" && both.bots[0].running, "a shared Bot shows its newest message and runs if either runs")
expect(both.sections == ["團隊", "家"] && both.pending == 1, "sections joined, approvals counted")
let officeOff = MacChoice.merge(homes, order: order, online: [home.id])!
expect(!officeOff.bots[1].running && officeOff.bots[1].pending == 0 && officeOff.pending == 0, "a Mac that is off shows nothing running or waiting")
expect(MacChoice.merge([:], order: order, online: []) == nil, "nothing heard yet: no home")

if failures > 0 { print("mac choice: \(failures) failed"); exit(1) }
print("mac choice: ok")
