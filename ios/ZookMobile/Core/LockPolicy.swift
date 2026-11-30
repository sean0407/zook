import Foundation

/// The rules for 「打開時要 Face ID」. Pure, so ios/LockCheck can check them on the Mac (tests/ios_lock_test.py).
/// The setting lives only on this iPhone: nothing the Mac or the pairing link sends can change it.
enum LockPolicy {
    /// What the phone keeps when the user turned the lock off. Anything else (nothing saved yet, a first install,
    /// an upgrade from a version without the switch, unreadable data) counts as on.
    static let offMarker = Data("off".utf8)

    /// Whether Face ID is required, from what the phone saved. Off only when both the Keychain item and the App's own
    /// preferences say off: turning it back on clears either, so one failed write still leaves it on after a restart, and a
    /// reinstall (which empties the preferences) starts on like a first install.
    static func required(stored: Data?, preferenceOff: Bool) -> Bool { !(stored == offMarker && preferenceOff) }

    /// Whether the App opens locked.
    static func lockOnLaunch(required: Bool) -> Bool { required }

    /// Whether coming back to the foreground locks it again: only when required and away longer than `limit` seconds.
    static func lockOnReturn(required: Bool, away: TimeInterval?, limit: TimeInterval = 60) -> Bool {
        guard required, let away = away else { return false }
        return away > limit
    }

    /// The setting after the user flips the switch to `requested`. Turning it on needs nothing; turning it off needs
    /// Face ID or the passcode to have just passed (`verified`), otherwise it stays on.
    static func afterToggle(current: Bool, requested: Bool, verified: Bool) -> Bool {
        if requested { return true }
        if !current { return false }
        return !verified
    }

    /// The setting the App uses after saving: on if the user wanted it on or the saved value still reads on, so a failed
    /// Keychain write can neither turn the lock off nor leave it off after the user turned it on.
    static func afterSave(wanted: Bool, reloaded: Bool) -> Bool { wanted || reloaded }
}
