// Checks which paired Mac takes the phone's messages (#414) on the Mac, no simulator needed; tests/ios_macs_test.py runs it:
//   swiftc ios/ZookMobile/Core/{MacChoice,PairingStore,Models,ZookLink,RemoteCore}.swift ios/MacCheck/main.swift -o maccheck && ./maccheck
import Foundation

var failures = 0
func expect(_ ok: Bool, _ what: String) { if !ok { print("FAIL: \(what)"); failures += 1 } }

func creds(_ room: String) -> Credentials { Credentials(privateKey: "k" + room, relay: "wss://relay", room: room, hostKey: "h" + room, device: "d" + room) }
let office = PairedMac(credentials: creds("office"), name: "辦公室 Mac"), home = PairedMac(credentials: creds("home"), name: "家裡 Mac")

// Upgrading: the one pairing a phone kept before becomes the first in the list; the new format reads back as it was saved.
let old = try! JSONEncoder().encode(creds("office"))
expect(PairingList.decode(old) == [PairedMac(credentials: creds("office"), name: "")], "an old single pairing becomes the first Mac")
expect(PairingList.decode(PairingList.encode([home, office])!) == [home, office], "the list keeps its order")
expect(PairingList.decode(Data("nonsense".utf8)) == nil && PairingList.decode(Data()) == nil, "data that says nothing is not an empty list")
expect(PairingList.decode(PairingList.encode([])!) == [], "an empty list is one")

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

// Sent there, it stays there until the reply is over, whatever the home screens said before (#414).
let now = Date()
let pinned = Pin(mac: home.id, at: now)
expect(MacChoice.route("shared", order: order, online: [office.id, home.id], holders: holders, pin: pinned, now: now) == home.id, "a message sent home keeps the conversation home, office first or not")
expect(MacChoice.route("shared", order: order, online: [office.id], holders: holders, pin: pinned, now: now.addingTimeInterval(30)) == nil, "home out of reach for a moment: nothing goes to the office")
expect(MacChoice.route("shared", order: order, online: [office.id], holders: holders, pin: pinned, now: now.addingTimeInterval(Pin.patience + 1)) == office.id, "home gone past the patience: the office takes it")
expect(MacChoice.route("shared", order: [office.id], online: [office.id], holders: holders, pin: pinned, now: now) == office.id, "a pin to a Mac no longer paired does not count")
let idle = Home(bots: [bot("shared", "2")], groups: [], sections: [], pending: 0)
let busyHome = Home(bots: [bot("shared", "2", running: true)], groups: [], sections: [], pending: 0)
expect(MacChoice.update(pinned, id: "shared", home: idle, from: home.id, askedAt: now.addingTimeInterval(-1)) == pinned, "a home screen asked for before the message changes nothing")
expect(MacChoice.update(pinned, id: "shared", home: idle, from: home.id, askedAt: now.addingTimeInterval(2)) != nil, "idle before the Mac was seen taking the message: still held")
let busySeen = MacChoice.update(pinned, id: "shared", home: busyHome, from: home.id, askedAt: now.addingTimeInterval(2))
expect(busySeen?.seenBusy == true, "seen answering: held, and remembered")
expect(busySeen.flatMap { MacChoice.update($0, id: "shared", home: idle, from: home.id, askedAt: now.addingTimeInterval(4)) } == nil, "idle after answering: let go")
expect(MacChoice.update(pinned, id: "shared", home: idle, from: home.id, askedAt: now.addingTimeInterval(Pin.settle)) == nil, "never seen answering (a quick reply): let go after the settle time")
expect(MacChoice.update(pinned, id: "shared", home: idle, from: office.id, askedAt: now.addingTimeInterval(30)) == pinned, "the other Mac being idle says nothing")
var resent = pinned; resent.since = now.addingTimeInterval(5); resent.heard = resent.since
expect(MacChoice.update(resent, id: "shared", home: idle, from: home.id, askedAt: now.addingTimeInterval(3)) == resent, "pinned again once taken in: a read from before that changes nothing")

// A group with the same id on both (one backup restored on both): its summaries are joined, not dropped.
func group(_ id: String, _ last: String, running: Bool = false, pending: Int = 0) -> GroupSummary {
    GroupSummary(id: id, name: id, botIds: [], running: running, preview: "at " + last, lastAt: last, pending: pending)
}
let groupHomes: [String: Home] = [
    office.id: Home(bots: [], groups: [group("g", "1")], sections: [], pending: 0),
    home.id: Home(bots: [], groups: [group("g", "2", running: true, pending: 2)], sections: [], pending: 2),
]
let joined = MacChoice.merge(groupHomes, order: order, online: [home.id])!
expect(joined.groups.count == 1 && joined.groups[0].running && joined.groups[0].pending == 2 && joined.groups[0].preview == "at 2", "the second Mac's discussion and approvals show though the first is off")

// Seen: only what the Mac read from has.
expect(MacChoice.lastAt("shared", in: homes[office.id]) == "2026-12-10T09:00", "seen as the office has it")
expect(MacChoice.lastAt("g", in: groupHomes[home.id]) == "2", "groups too")
expect(MacChoice.lastAt("x", in: nil) == nil, "nothing read: nothing seen")

// Closed by the Mac: only a prompt answer to the greeting speaks about the pairing.
func refused(_ seconds: Double, code: Int = 4001, hadSession: Bool = false, greeted: Bool = true) -> Bool {
    ZookLink.refused(code: code, hadSession: hadSession, greeted: greeted, after: .seconds(seconds))
}
expect(refused(1), "closed right after the greeting: the Mac does not know this phone")
expect(!refused(1, greeted: false) && !refused(1, hadSession: true) && !refused(1, code: 1006), "not greeted yet, already talking, or a lost connection: no refusal")
expect(!refused(greetingSeconds) && !refused(greetingSeconds + 60), "a greeting that reached the Mac too late is not a refusal")

// The saved list: "cannot be read now" is not "nothing saved" (a locked phone must not look unpaired, nor lose its Macs).
final class FakeKeychain: PairingKeychain {
    var item: Data?, readable = true, writable = true, touched = 0
    func read() -> KeychainRead { !readable ? .unreadable : item.map { .found($0) } ?? .missing }
    func write(_ data: Data) -> Bool { touched += 1; if writable { item = data }; return writable }
    func remove() -> Bool { touched += 1; if writable { item = nil }; return writable }
}
let chain = FakeKeychain(), saved = PairingStore(keychain: chain)
func problem(_ act: () throws -> [PairedMac]) -> PairingProblem? { do { _ = try act(); return nil } catch { return error as? PairingProblem } }
func result(_ act: () throws -> [PairedMac]) -> [PairedMac]? { try? act() }
expect(result { try saved.load() } == [], "nothing saved: no pairing")
expect(result { try saved.change { PairingList.adding(office, to: $0) } } == [office] && result { try saved.load() } == [office], "the first pairing is saved")
chain.readable = false; chain.touched = 0
let before = chain.item
expect(problem { try saved.load() } == .unreadable, "cannot be read: not an empty list")
for startingOver in [false, true] {
    expect(problem { try saved.change(startingOver: startingOver) { PairingList.adding(home, to: $0) } } == .unreadable, "cannot be read: a new pairing is not saved")
}
expect(problem { try saved.change { _ in [] } } == .unreadable, "cannot be read: nothing is unpaired")
expect(chain.touched == 0 && chain.item == before, "cannot be read: neither written nor deleted")
chain.readable = true
expect(result { try saved.change { PairingList.adding(home, to: $0) } } == [office, home], "readable again: added to what was saved")
expect(result { try saved.load() } == [office, home], "both Macs are kept")
expect(result { try saved.change(startingOver: true) { PairingList.adding(home, to: $0) } } == [office, home], "a list that reads after all is kept, even when starting over")
chain.writable = false
expect(problem { try saved.change { _ in [] } } != nil && result { try saved.load() } == [office, home], "a write that fails says so and leaves the list")
chain.writable = true
expect(result { try saved.change { _ in [] } } == [] && chain.item == nil, "unpaired from every Mac: the item is gone")

// Read, but it says nothing: kept as it is until the user chose 重新配對.
let broken = Data("{\"macs\":[{\"name\"".utf8)
chain.item = broken; chain.touched = 0
expect(problem { try saved.load() } == .damaged, "broken: not an empty list, and not a locked phone")
expect(problem { try saved.change { PairingList.adding(home, to: $0) } } == .damaged && problem { try saved.change { _ in [] } } == .damaged, "broken: neither paired over nor unpaired")
expect(chain.touched == 0 && chain.item == broken, "broken: neither written nor deleted")
expect(result { try saved.load(startingOver: true) } == [] && chain.item == broken, "choosing 重新配對 alone deletes nothing")
expect(result { try saved.change(startingOver: true) { PairingList.adding(home, to: $0) } } == [home] && result { try saved.load() } == [home], "the new pairing takes its place")
expect(PairingProblem.unreadable.localizedDescription != PairingProblem.damaged.localizedDescription, "two different screens")
chain.item = old
expect(result { try saved.load() } == [PairedMac(credentials: creds("office"), name: "")], "one Mac kept by an older version still reads")

if failures > 0 { print("mac choice: \(failures) failed"); exit(1) }
print("mac choice: ok")
