// Checks the 「打開時要 Face ID」 rules on the Mac (no simulator needed); tests/ios_lock_test.py compiles and runs it:
//   swiftc ios/ZookMobile/Core/LockPolicy.swift ios/LockCheck/main.swift -o lockcheck && ./lockcheck
import Foundation

var failures = 0
func expect(_ ok: Bool, _ what: String) { if !ok { print("FAIL: \(what)"); failures += 1 } }

// Nothing saved (first install or an upgrade) counts as on; only the exact off marker is off.
expect(LockPolicy.required(stored: nil, preferenceOff: false), "nothing saved is on")
expect(LockPolicy.required(stored: Data(), preferenceOff: true), "empty data is on")
expect(LockPolicy.required(stored: Data("OFF".utf8), preferenceOff: true), "other data is on")
expect(LockPolicy.required(stored: Data("on".utf8), preferenceOff: true), "the on marker is on")
expect(!LockPolicy.required(stored: LockPolicy.offMarker, preferenceOff: true), "both say off: off")
// Turning it on clears either; one of them left over (a failed write, a reinstall) still counts as on.
expect(LockPolicy.required(stored: LockPolicy.offMarker, preferenceOff: false), "keychain off only: on")
expect(LockPolicy.required(stored: nil, preferenceOff: true), "preference off only: on")

// Launch.
expect(LockPolicy.lockOnLaunch(required: true), "on: opens locked")
expect(!LockPolicy.lockOnLaunch(required: false), "off: opens unlocked")

// Coming back to the foreground.
expect(LockPolicy.lockOnReturn(required: true, away: 61), "on: away over 60s locks")
expect(!LockPolicy.lockOnReturn(required: true, away: 60), "on: away 60s does not lock")
expect(!LockPolicy.lockOnReturn(required: true, away: nil), "on: never left does not lock")
expect(!LockPolicy.lockOnReturn(required: false, away: 3600), "off: away an hour does not lock")

// Flipping the switch.
expect(LockPolicy.afterToggle(current: true, requested: false, verified: false), "on -> off without Face ID stays on")
expect(!LockPolicy.afterToggle(current: true, requested: false, verified: true), "on -> off after Face ID is off")
expect(LockPolicy.afterToggle(current: false, requested: true, verified: false), "off -> on needs no Face ID")
expect(LockPolicy.afterToggle(current: true, requested: true, verified: false), "on stays on")
expect(!LockPolicy.afterToggle(current: false, requested: false, verified: false), "off stays off")

// After saving: a failed write never ends up off unless both the request and the saved value say off.
expect(LockPolicy.afterSave(wanted: true, reloaded: false), "turned on but the off item stayed: still on")
expect(LockPolicy.afterSave(wanted: false, reloaded: true), "turned off but the write failed: still on")
expect(!LockPolicy.afterSave(wanted: false, reloaded: false), "turned off and saved: off")
expect(LockPolicy.afterSave(wanted: true, reloaded: true), "on and saved: on")

if failures > 0 { print("lock policy: \(failures) failed"); exit(1) }
print("lock policy: ok")
