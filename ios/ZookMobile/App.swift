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
                .onOpenURL { url in if url.scheme == "zook" { model.pendingCode = url.absoluteString } }
                .onChange(of: phase) { _, new in model.scene(active: new == .active, background: new == .background) }
        }
    }
}

/// The device's pairing, kept in the iPhone Keychain (this device only, never synced).
enum CredentialStore {
    private static let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "app.zook.mobile", kSecAttrAccount as String: "pairing"]

    static func load() -> Credentials? {
        var q = query; q[kSecReturnData as String] = true
        var out: AnyObject?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess, let data = out as? Data else { return nil }
        return try? JSONDecoder().decode(Credentials.self, from: data)
    }

    static func save(_ credentials: Credentials) {
        guard let data = try? JSONEncoder().encode(credentials) else { return }
        SecItemDelete(query as CFDictionary)
        var q = query; q[kSecValueData as String] = data; q[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        SecItemAdd(q as CFDictionary, nil)
    }

    static func clear() { SecItemDelete(query as CFDictionary) }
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

@MainActor
final class AppModel: ObservableObject {
    @Published var credentials: Credentials?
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
    private var active = true
    private var noticeSeq = -1
    private var background = UIBackgroundTaskIdentifier.invalid
    private var link: ZookLink?
    private var leftAt: Date?
    private var homeTask: Task<Void, Never>?

    var api: ZookAPI? { link.map(ZookAPI.init) }

    init() {
        let required = LockSetting.load()
        requireFaceID = required
        locked = LockPolicy.lockOnLaunch(required: required)
        credentials = CredentialStore.load()
        lastOnline = UserDefaults.standard.object(forKey: "lastOnline") as? Date
        if ProcessInfo.processInfo.environment["ZOOK_UI_TEST_UNLOCKED"] == "1" { locked = false }   // simulator checks only
        if let code = ProcessInfo.processInfo.environment["ZOOK_UI_TEST_PAIR"] { pendingCode = code }
        if credentials != nil { connect() }
    }

    func connect() {
        link?.stop(); link = nil; home = nil
        guard let credentials = credentials, let link = try? ZookLink(credentials: credentials) else { return }
        link.onState = { [weak self] new in Task { @MainActor in self?.apply(new) } }
        self.link = link; state = .connecting
        link.start()
        homeTask?.cancel()
        homeTask = Task { [weak self] in
            while !Task.isCancelled {
                await self?.refreshHome()
                try? await Task.sleep(nanoseconds: 3_000_000_000)
            }
        }
    }

    private func apply(_ new: LinkState) {
        state = new
        if new == .online { lastOnline = Date(); UserDefaults.standard.set(lastOnline, forKey: "lastOnline"); Task { await refreshHome() } }
        if new == .revoked { unpair() }
    }

    func refreshHome() async {
        guard !locked, state == .online, let api = api else { return }
        guard let fresh = try? await api.home() else { return }
        if UserDefaults.standard.object(forKey: "seen") == nil {   // first run: nothing counts as unread yet
            for bot in fresh.bots { seen[bot.id] = bot.lastAt ?? "" }
            for group in fresh.groups { seen[group.id] = group.lastAt ?? "" }
            UserDefaults.standard.set(seen, forKey: "seen")
        }
        Notifier.shared.prepare()
        // Only what the Mac sends for the phone: a reply finished or failed, an approval or a question waits (each can be turned off in the Mac's 設定).
        if let list = try? await api.notices(after: max(noticeSeq, 0)) {
            if noticeSeq >= 0 {
                for item in list.items where !(active && item.targetId != nil && openChat == item.targetId) { Notifier.shared.show(item.title, item.body) }
            }
            noticeSeq = list.seq
        }
        if fresh != home { home = fresh }
    }

    func unread(_ id: String, _ lastAt: String?) -> Bool {
        guard let lastAt = lastAt, !lastAt.isEmpty else { return false }
        return seen[id] != lastAt
    }

    /// Called while a conversation is open: what is in it now has been seen.
    func markSeen(_ id: String) {
        let lastAt = home?.bots.first { $0.id == id }?.lastAt ?? home?.groups.first { $0.id == id }?.lastAt
        guard let lastAt = lastAt, seen[id] != lastAt else { return }
        seen[id] = lastAt; UserDefaults.standard.set(seen, forKey: "seen")
    }

    func pair(code: String) async throws {
        let name = UIDevice.current.name
        let made = try await ZookLink.pair(code: code, deviceName: name)
        CredentialStore.save(made); credentials = made
        connect()
    }

    func unpair() {
        homeTask?.cancel(); link?.stop(); link = nil
        CredentialStore.clear(); credentials = nil; home = nil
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
