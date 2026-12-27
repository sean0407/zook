import Foundation

/// What reading the saved pairings gave. `unreadable` is everything but "found" and "surely nothing there": the phone is
/// locked, was not unlocked since it started, or the Keychain did not answer.
enum KeychainRead { case found(Data), missing, unreadable }

protocol PairingKeychain {
    func read() -> KeychainRead
    func write(_ data: Data) -> Bool
    func remove() -> Bool
}

/// The saved list of paired Macs. Every change starts from the list as it is saved now, so a list that cannot be read is
/// never replaced or deleted. No simulator needed: ios/MacCheck checks it with a stand-in Keychain.
struct PairingStore {
    static let unreadable = "暫時讀不到配對資料，請解鎖手機後再試"
    let keychain: PairingKeychain

    /// nil when it cannot be read now, which is not the same as no pairings.
    func load() -> [PairedMac]? {
        switch keychain.read() {
        case .found(let data): return PairingList.decode(data)
        case .missing: return []
        case .unreadable: return nil
        }
    }

    /// Reads, changes and saves the list; returns it as saved. nil when it could not be read or saved: what was there stays.
    func change(_ edit: ([PairedMac]) -> [PairedMac]) -> [PairedMac]? {
        guard let now = load() else { return nil }
        let new = edit(now)
        if new.isEmpty { return keychain.remove() ? new : nil }
        guard let data = PairingList.encode(new), keychain.write(data) else { return nil }
        return new
    }
}
