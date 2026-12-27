import LocalAuthentication
import Security
import SwiftUI

@main
struct ZookMobileApp: App {
    @StateObject private var model = AppModel()
    @Environment(\.scenePhase) private var phase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(model)
                .onOpenURL { url in if url.scheme == "zook", model.pairingProblem == nil, model.macs.isEmpty { model.pendingCode = url.absoluteString } }   // once paired, another Mac joins only by scanning in 設定
                .onChange(of: phase) { _, new in model.scene(active: new == .active, background: new == .background) }
        }
    }
}

/// The device's pairings, one for each Mac, kept in the iPhone Keychain (this device only, never synced).
/// The same item as before #414: the one pairing an older phone kept becomes the first in the list (PairingList.decode).
struct PhoneKeychain: PairingKeychain {
    private let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "app.zook.mobile", kSecAttrAccount as String: "pairing"]

    func read() -> KeychainRead {
        var q = query; q[kSecReturnData as String] = true
        var out: AnyObject?
        switch SecItemCopyMatching(q as CFDictionary, &out) {
        case errSecSuccess: return (out as? Data).map { .found($0) } ?? .unreadable
        case errSecItemNotFound: return .missing
        default: return .unreadable
        }
    }

    func write(_ data: Data) -> Bool {
        // Updated in place: a write that fails (the phone locked meanwhile) leaves the pairings that were there.
        let updated = SecItemUpdate(query as CFDictionary, [kSecValueData as String: data] as CFDictionary)
        guard updated == errSecItemNotFound else { return updated == errSecSuccess }
        var q = query; q[kSecValueData as String] = data; q[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        return SecItemAdd(q as CFDictionary, nil) == errSecSuccess
    }

    func remove() -> Bool { [errSecSuccess, errSecItemNotFound].contains(SecItemDelete(query as CFDictionary)) }
}

/// 「打開時要 Face ID」, kept in the iPhone Keychain (this device only: not synced, not restored to another phone) so it
/// is harder to change behind the App's back than a preferences file, plus a flag in the App's own preferences: off only
/// when both say off (LockPolicy.required). Nothing from the Mac or the pairing link reads or writes either.
enum LockSetting {
    private static let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "app.zook.mobile", kSecAttrAccount as String: "requireFaceID"]
    private static let preference = "faceIDOff"

    static func load() -> Bool {
        var q = query; q[kSecReturnData as String] = true
        var out: AnyObject?
        let off = UserDefaults.standard.bool(forKey: preference)
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess else { return LockPolicy.required(stored: nil, preferenceOff: off) }
        return LockPolicy.required(stored: out as? Data, preferenceOff: off)
    }

    /// Saves the value; the caller reads it back with `load()` and keeps the lock on if either says on (LockPolicy.afterSave).
    static func save(_ required: Bool) {
        if required { UserDefaults.standard.removeObject(forKey: preference) }   // first, so turning on sticks even if the Keychain write fails
        let deleted = SecItemDelete(query as CFDictionary)
        guard !required else {   // if the off item could not be removed, overwrite it so it no longer reads as off
            if deleted != errSecSuccess && deleted != errSecItemNotFound { SecItemUpdate(query as CFDictionary, [kSecValueData as String: Data("on".utf8)] as CFDictionary) }
            return
        }
        var q = query; q[kSecValueData as String] = LockPolicy.offMarker; q[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        guard SecItemAdd(q as CFDictionary, nil) == errSecSuccess else { return }
        UserDefaults.standard.set(true, forKey: preference)
    }
}

/// What is typed and picked in one conversation but not sent yet, kept while Zook runs (never written to the phone's storage):
/// leaving the conversation, or the lock, does not lose it. A send still on its way finishes here even when its screen is gone.
@MainActor
final class ChatDraft: ObservableObject {
    @Published var text = ""
    @Published var photos: [Data] = []
    @Published var sending = false
    var sendId = UUID().uuidString  // stays the same while one message is being retried
    var heard: Set<String> = []  // messages the Mac has said 收到 to: kept until it is known how they went
}

@MainActor
final class AppModel: ObservableObject {
    /// The paired Macs, in the user's order (「Mac 優先順序」).
    @Published private(set) var macs: [PairedMac] = []
    /// The saved pairings are not known: not shown as unpaired, and nothing is paired, changed or deleted meanwhile.
    @Published private(set) var pairingProblem: PairingProblem?
    private var startingOver = false   // the user chose 重新配對: the next pairing takes the place of a damaged list
    private let store = PairingStore(keychain: PhoneKeychain())
    @Published private(set) var states: [String: LinkState] = [:]
    /// All of them together: online while any Mac is.
    @Published var state: LinkState = .connecting
    @Published var home: Home?
    /// 「打開時要 Face ID」: changed only by `setRequireFaceID` (the switch in 設定).
    @Published private(set) var requireFaceID: Bool
    @Published var locked: Bool
    private var verifying = false
    @Published var pendingCode: String?
    @Published var lastOnline: Date?
    /// The time of the last message the user has seen in each conversation; anything newer shows an unread dot.
    @Published var seen: [String: String] = (UserDefaults.standard.dictionary(forKey: "seen") as? [String: String]) ?? [:]
    /// The conversation on screen, so finishing there does not also send a notification.
    var openChat: String?
    private var drafts: [String: ChatDraft] = [:]
    private var active = true
    private var noticeSeqs: [String: Int] = [:]
    private var background = UIBackgroundTaskIdentifier.invalid
    private var links: [String: ZookLink] = [:]
    /// Each Mac's last home screen, kept while it is off so its Bots can still be told apart.
    private var homes: [String: Home] = [:]
    private var leftAt: Date?
    private var homeTask: Task<Void, Never>?
    /// Macs whose home screen is being read now: each Mac is read on its own, so one that hangs holds up no other.
    private var reading: [String: ZookLink] = [:]   // by link: a read still hanging on a link since replaced holds up nothing
    /// Conversations held by the Mac a message was sent to, until it is seen idle there (MacChoice.route, Pin).
    private var pins: [String: Pin] = [:]

    private var order: [String] { macs.map(\.id) }
    private var online: Set<String> { Set(states.filter { $0.value == .online }.map(\.key)) }
    private var holders: [String: Set<String>] { homes.mapValues { Set($0.bots.map(\.id) + $0.groups.map(\.id)) } }
    /// When each Mac's home was last read. What it was running counts for two minutes after that: a Mac out of reach for a
    /// moment keeps its Bots (no second answer elsewhere); one gone longer (shut down) lets them go to the next Mac.
    private var heardAt: [String: Date] = [:]
    private var running: [String: Set<String>] {
        homes.filter { Date().timeIntervalSince(heardAt[$0.key] ?? .distantPast) < 120 }
            .mapValues { Set($0.bots.filter(\.running).map(\.id) + $0.groups.filter(\.running).map(\.id)) }
    }

    /// The Mac that takes what is not about one conversation (new Bot, schedules, usage, settings): the first one that is on.
    var activeMac: PairedMac? { mac(MacChoice.first(order: order, online: online)) }
    var api: ZookAPI? { activeMac.flatMap { links[$0.id] }.map(ZookAPI.init) }
    /// The Mac that handles one Bot or group: the first one that is on and has it; nil when none of those is on.
    func handler(for id: String) -> PairedMac? { mac(MacChoice.route(id, order: order, online: online, holders: holders, running: running, pin: pins[id])) }
    func api(for id: String) -> ZookAPI? { api(on: handler(for: id)) }
    /// One given Mac, for a screen that shows what that Mac sent (#190).
    func api(on mac: PairedMac?) -> ZookAPI? { mac.flatMap { links[$0.id] }.map(ZookAPI.init) }
    /// Called as a message is sent: the conversation stays with that Mac until its reply is over.
    /// Called again once the Mac has taken the message, so only what is read after that can let go.
    func pin(_ id: String, on mac: PairedMac?) { if let mac = mac { pins[id] = Pin(mac: mac.id, at: Date()) } }
    func unpin(_ id: String) { pins[id] = nil }
    /// 「只在 辦公室 Mac」: the Mac a Bot or group lives on, when it is on only one of several.
    func onlyOn(_ id: String) -> String? { mac(MacChoice.onlyOn(id, order: order, holders: holders)).map(name) }
    func draft(for id: String) -> ChatDraft {
        if let kept = drafts[id] { return kept }
        let new = ChatDraft(); drafts[id] = new
        return new
    }
    func name(_ mac: PairedMac) -> String { mac.name.isEmpty ? "Mac \((macs.firstIndex(of: mac) ?? 0) + 1)" : mac.name }
    func state(of mac: PairedMac) -> LinkState { states[mac.id] ?? .connecting }
    private func mac(_ id: String?) -> PairedMac? { id.flatMap { id in macs.first { $0.id == id } } }

    init() {
        let required = LockSetting.load()
        requireFaceID = required
        locked = LockPolicy.lockOnLaunch(required: required)
        lastOnline = UserDefaults.standard.object(forKey: "lastOnline") as? Date
        if ProcessInfo.processInfo.environment["ZOOK_UI_TEST_UNLOCKED"] == "1" { locked = false }   // simulator checks only
        if let code = ProcessInfo.processInfo.environment["ZOOK_UI_TEST_PAIR"] { pendingCode = code }
        loadPairings()
    }

    /// Reads the saved pairings and connects; also 「再試一次」, and coming back to the App after they could not be read.
    func loadPairings() {
        do { macs = try store.load(); pairingProblem = nil } catch { pairingProblem = error as? PairingProblem ?? .unreadable; return }
        if !macs.isEmpty { connect() }
    }

    /// 「重新配對」 on damaged pairings, once the user has said so. The damaged list stays until a new pairing is made.
    func startOver() {
        guard pairingProblem == .damaged else { return }
        forgetAll(); startingOver = true; pairingProblem = nil
    }

    /// One lasting connection to every paired Mac (the relay says which ones are on).
    func connect() {
        for mac in macs where links[mac.id] == nil {
            guard let link = try? ZookLink(credentials: mac.credentials) else { continue }
            let id = mac.id
            link.onState = { [weak self, weak link] new in Task { @MainActor in if let link = link { self?.apply(id, link, new) } } }
            links[id] = link; states[id] = .connecting
            link.start()
        }
        updateState()
        guard homeTask == nil else { return }
        homeTask = Task { [weak self] in
            while !Task.isCancelled {
                self?.readHomes()   // not waited for: a Mac that is slow to answer is read again once it has
                try? await Task.sleep(nanoseconds: 3_000_000_000)
            }
        }
    }

    private func updateState() {
        let all = macs.map { states[$0.id] ?? .connecting }
        state = all.contains(.online) ? .online : all.contains(.connecting) ? .connecting : .macOffline
    }

    private func apply(_ id: String, _ link: ZookLink, _ new: LinkState) {
        guard links[id] === link else { return }   // a link already replaced (paired anew) or forgotten says nothing any more
        states[id] = new
        if new == .revoked { forget(id); return }   // that Mac revoked this phone: only it leaves the list
        updateState()
        if new != .online { showHome() }   // what it was running or waiting for no longer counts on the home screen
        if new == .online {
            lastOnline = Date(); UserDefaults.standard.set(lastOnline, forKey: "lastOnline")
            Task { await learnName(id); await refreshHome() }
        }
    }

    /// The Mac's own name, shown in 「目前由 … 處理」 and 「只在 …」.
    private func learnName(_ id: String) async {
        guard let link = links[id], let named = try? await ZookAPI(link: link).settings().mac, !named.isEmpty,
              let at = macs.firstIndex(where: { $0.id == id }), macs[at].name != named else { return }
        macs[at].name = named
        _ = try? store.change { $0.map { var mac = $0; if mac.id == id { mac.name = named }; return mac } }   // not saved now: learned again next time
    }

    private func forget(_ id: String) {
        links.removeValue(forKey: id)?.stop(); states[id] = nil; homes[id] = nil; noticeSeqs[id] = nil; heardAt[id] = nil; pins = pins.filter { $0.value.mac != id }
        macs.removeAll { $0.id == id }
        _ = try? store.change { $0.filter { $0.id != id } }   // not saved now: that Mac refuses this phone again next time
        if macs.isEmpty { unpair() } else { updateState(); home = MacChoice.merge(homes, order: order, online: online) }
    }

    /// Reads every Mac that is on, each on its own; returns once those started here are read.
    func refreshHome() async {
        await withTaskGroup(of: Void.self) { group in for task in readHomes() { group.addTask { await task.value } } }
    }

    @discardableResult private func readHomes() -> [Task<Void, Never>] {
        guard !locked else { return [] }
        Notifier.shared.prepare()
        return macs.compactMap { mac in
            guard states[mac.id] == .online, let link = links[mac.id], reading[mac.id] !== link else { return nil }
            reading[mac.id] = link
            return Task { await read(mac.id, link); if reading[mac.id] === link { reading[mac.id] = nil } }
        }
    }

    private func read(_ id: String, _ link: ZookLink) async {
        let api = ZookAPI(link: link), askedAt = Date()
        guard let fresh = try? await api.home(), links[id] === link else { return }   // not a Mac forgotten or paired anew meanwhile
        homes[id] = fresh; heardAt[id] = Date()
        for (item, pin) in pins where pin.mac == id {
            pins[item] = MacChoice.update(pin, id: item, home: fresh, from: id, askedAt: askedAt)
        }
        // Only what the Mac sends for the phone: a reply finished or failed, an approval or a question waits (each can be turned off in the Mac's 設定).
        let after = noticeSeqs[id] ?? -1
        if let list = try? await api.notices(after: max(after, 0)), links[id] === link {
            if after >= 0 {
                for item in list.items where !(active && item.targetId != nil && openChat == item.targetId) { Notifier.shared.show(item.title, item.body) }
            }
            noticeSeqs[id] = list.seq
        }
        showHome()
    }

    private func showHome() {
        guard let merged = MacChoice.merge(homes, order: order, online: online) else { return }
        if UserDefaults.standard.object(forKey: "seen") == nil {   // first run: nothing counts as unread yet
            for bot in merged.bots { seen[bot.id] = bot.lastAt ?? "" }
            for group in merged.groups { seen[group.id] = group.lastAt ?? "" }
            UserDefaults.standard.set(seen, forKey: "seen")
        }
        if merged != home { home = merged }
    }

    /// 全部停止 on every Mac that is on.
    func stopAll() async throws {
        var failed: Error?
        for mac in macs where states[mac.id] == .online {
            guard let link = links[mac.id] else { continue }
            do { try await ZookAPI(link: link).stopAll() } catch { failed = error }   // the others are still stopped
        }
        if let failed = failed { throw failed }
    }

    /// 「Mac 優先順序」.
    func place(_ id: String, at place: Int) {
        guard let saved = try? store.change({ PairingList.placing(id, at: place, in: $0) }) else { return }
        macs = saved; connect()
        home = MacChoice.merge(homes, order: order, online: online)
    }

    /// Compared with what the Mac that would show the conversation has (the one markSeen reads), not the newest of all the
    /// Macs: a Mac with its own newer time (another conversation open there, not synced) would otherwise keep the dot forever.
    func unread(_ id: String, _ lastAt: String?) -> Bool {
        guard let lastAt = seenMark(id, on: handler(for: id)) ?? lastAt, !lastAt.isEmpty else { return false }
        return seen[id] != lastAt
    }

    /// Called while a conversation is open: what is in it now has been seen, as the Mac it was read from has it; a newer
    /// message only on another Mac stays unread.
    /// `lastAt` is that Mac's time read before the conversation was: never newer than what is on screen.
    func seenMark(_ id: String, on mac: PairedMac?) -> String? { mac.flatMap { MacChoice.lastAt(id, in: homes[$0.id]) } }
    func markSeen(_ id: String, at lastAt: String?) {
        guard let lastAt = lastAt, seen[id] != lastAt else { return }
        seen[id] = lastAt; UserDefaults.standard.set(seen, forKey: "seen")
    }

    func pair(code: String) async throws {
        _ = try store.load(startingOver: startingOver)   // before the code, which works once, is used
        let name = UIDevice.current.name
        let made = PairedMac(credentials: try await ZookLink.pair(code: code, deviceName: name), name: "")
        let saved = try store.change(startingOver: startingOver) { PairingList.adding(made, to: $0) }
        links.removeValue(forKey: made.id)?.stop(); states[made.id] = nil; noticeSeqs[made.id] = nil   // the same Mac paired again: reconnect with the new keys
        macs = saved; startingOver = false
        connect()
    }

    /// Unpairs this phone from every Mac. Pairings that cannot be deleted now are not shown as gone.
    func unpair() {
        do { _ = try store.change { _ in [] } } catch { pairingProblem = error as? PairingProblem ?? .unreadable; return }
        forgetAll()
    }

    /// Everything about the Macs that this phone holds while it runs.
    private func forgetAll() {
        homeTask?.cancel(); homeTask = nil
        for link in links.values { link.stop() }
        links = [:]; states = [:]; homes = [:]; noticeSeqs = [:]; heardAt = [:]; pins = [:]; drafts = [:]
        macs = []; home = nil
    }

    func scene(active: Bool, background: Bool) {
        self.active = active
        if background {   // keep listening for a short while, so a reply that is about to finish still notifies
            if self.background == .invalid {
                self.background = UIApplication.shared.beginBackgroundTask { [weak self] in
                    Task { @MainActor in if let task = self?.background, task != .invalid { UIApplication.shared.endBackgroundTask(task); self?.background = .invalid } }
                }
            }
        } else if active, self.background != .invalid { UIApplication.shared.endBackgroundTask(self.background); self.background = .invalid }
        if background { leftAt = Date() }
        if active, LockPolicy.lockOnReturn(required: requireFaceID, away: leftAt.map { Date().timeIntervalSince($0) }) { locked = true }
        if active { leftAt = nil }
        if active, pairingProblem != nil { loadPairings() }
    }

    /// Face ID (or the device passcode) before anything is shown.
    func unlock() {
        let context = LAContext()
        var error: NSError?
        guard context.canEvaluatePolicy(.deviceOwnerAuthentication, error: &error) else { locked = false; return }   // no passcode set on this device
        context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: "解鎖 Zook") { ok, _ in
            Task { @MainActor in if ok { self.locked = false; await self.refreshHome() } }
        }
    }

    /// The 「打開時要 Face ID」 switch. Turning it on is immediate; turning it off first asks for Face ID or the passcode,
    /// and a failure, a cancel, or a phone that cannot ask keeps it on.
    func setRequireFaceID(_ on: Bool) {
        guard !verifying, on != requireFaceID else { objectWillChange.send(); return }
        func store(verified: Bool) {
            let wanted = LockPolicy.afterToggle(current: requireFaceID, requested: on, verified: verified)
            LockSetting.save(wanted)
            requireFaceID = LockPolicy.afterSave(wanted: wanted, reloaded: LockSetting.load())
        }
        if on { store(verified: false); return }
        let context = LAContext()
        var error: NSError?
        guard context.canEvaluatePolicy(.deviceOwnerAuthentication, error: &error) else { objectWillChange.send(); return }
        verifying = true; objectWillChange.send()
        context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: "關閉「打開時要 Face ID」") { ok, _ in
            Task { @MainActor in
                self.verifying = false
                store(verified: ok)
                self.objectWillChange.send()
            }
        }
    }
}
