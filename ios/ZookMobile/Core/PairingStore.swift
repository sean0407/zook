import Foundation

/// What reading the saved pairings gave. `unreadable` is everything but "found" and "surely nothing there": the phone is
/// locked, was not unlocked since it started, or the Keychain did not answer.
enum KeychainRead { case found(Data), missing, unreadable }

protocol PairingKeychain {
    func read() -> KeychainRead
    func write(_ data: Data) -> Bool
    func remove() -> Bool
}

/// Why the saved pairings are not known. Neither is "not paired".
enum PairingProblem: LocalizedError {
    case unreadable, damaged   // not now (the phone is locked); read, but it says nothing

    var errorDescription: String? { self == .unreadable ? "暫時讀不到配對資料，請解鎖手機後再試" : "配對資料讀不出來" }
}

/// The saved list of paired Macs. Every change starts from the list as it is saved now, so one that cannot be read is never
/// replaced or deleted, and a damaged one only by the new pairing after the user chose 重新配對 (`startingOver`).
/// No simulator needed: ios/MacCheck checks it with a stand-in Keychain.
struct PairingStore {
    let keychain: PairingKeychain

    func load(startingOver: Bool = false) throws -> [PairedMac] {
        switch keychain.read() {
        case .found(let data):
            if let macs = PairingList.decode(data) { return macs }
            if startingOver { return [] }
            throw PairingProblem.damaged
        case .missing: return []
        case .unreadable: throw PairingProblem.unreadable
        }
    }

    /// Reads, changes and saves the list; returns it as saved. When it throws, what was there stays.
    func change(startingOver: Bool = false, _ edit: ([PairedMac]) -> [PairedMac]) throws -> [PairedMac] {
        let new = edit(try load(startingOver: startingOver))
        let saved = new.isEmpty ? keychain.remove() : PairingList.encode(new).map(keychain.write) ?? false
        guard saved else { throw PairingProblem.unreadable }
        return new
    }
}
