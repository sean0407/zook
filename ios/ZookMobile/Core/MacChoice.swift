// The Macs this phone is paired with (#414), and which one takes each message. No networking here:
// ios/MacCheck/main.swift checks these rules on the Mac (tests/ios_macs_test.py).
import Foundation

/// What the phone keeps to reach one Mac: its relay and room, the Mac's public key, and this phone's own key for that Mac.
struct Credentials: Codable, Equatable {
    var privateKey: String, relay: String, room: String, hostKey: String, device: String
}

/// One paired Mac. The list's order is the user's: the first one that is on takes the messages.
struct PairedMac: Codable, Equatable, Identifiable {
    var credentials: Credentials
    var name: String
    var id: String { credentials.relay + "|" + credentials.room }
}

enum PairingList {
    private struct Saved: Codable { var macs: [PairedMac] }

    /// What is kept in the Keychain. A phone from before #414 kept one Mac on its own: it becomes the first in the list.
    /// nil when it is neither: broken, or from a version this one does not know. That is not an empty list.
    static func decode(_ data: Data) -> [PairedMac]? {
        if let saved = try? JSONDecoder().decode(Saved.self, from: data) { return saved.macs }
        if let one = try? JSONDecoder().decode(Credentials.self, from: data) { return [PairedMac(credentials: one, name: "")] }
        return nil
    }

    static func encode(_ macs: [PairedMac]) -> Data? { try? JSONEncoder().encode(Saved(macs: macs)) }

    /// A Mac scanned again (paired anew) keeps its place; a new one goes last.
    static func adding(_ mac: PairedMac, to list: [PairedMac]) -> [PairedMac] {
        var out = list
        if let at = out.firstIndex(where: { $0.id == mac.id }) { out[at] = PairedMac(credentials: mac.credentials, name: mac.name.isEmpty ? out[at].name : mac.name) }
        else { out.append(mac) }
        return out
    }

    /// 「Mac 優先順序」: puts the chosen Mac at `place`; the one there takes the chosen Mac's old place.
    static func placing(_ id: String, at place: Int, in list: [PairedMac]) -> [PairedMac] {
        guard let from = list.firstIndex(where: { $0.id == id }), list.indices.contains(place) else { return list }
        var out = list; out.swapAt(from, place); return out
    }
}

/// A conversation held by the Mac a message was sent to, from the moment it is sent until that Mac is seen idle on it
/// (#414). `heard` is the last time that Mac was known to be up; `since` when the last message was sent; `seenBusy` whether
/// that Mac has been seen answering since.
struct Pin: Equatable {
    var mac: String, heard: Date, since: Date, seenBusy = false
    init(mac: String, at: Date) { self.mac = mac; heard = at; since = at }
    /// While the Mac holding it is out of reach for less than this, nothing is sent elsewhere; after it, it counts as gone
    /// (shut down) and the conversation goes to the next Mac in order, even if that Mac is in fact still answering.
    static let patience: TimeInterval = 120
    /// Seen idle without ever being seen answering (a reply too quick to catch, a message refused): let go only this long
    /// after sending, so a home screen read before the Mac took the message in does not let go of it.
    static let settle: TimeInterval = 20
}

enum MacChoice {
    /// The first Mac in the user's order that is on.
    static func first(order: [String], online: Set<String>) -> String? { order.first { online.contains($0) } }

    /// The Mac that takes a message for a Bot or a group: the first one in order that is on and has it.
    /// nil when no Mac that is on has it: nothing is sent, rather than sent to a Mac that does not know it.
    /// A Mac lately seen answering for it (`running`) keeps it: while that Mac is out of reach for a moment nothing is sent
    /// elsewhere, so two Macs never answer for the same Bot at once. The caller lets an answer that long went unseen go.
    /// A pinned conversation stays with its Mac while that Mac is on, and waits while it has been out of reach for less than
    /// `Pin.patience`; after that the pin no longer counts.
    static func route(_ id: String, order: [String], online: Set<String>, holders: [String: Set<String>], running: [String: Set<String>] = [:], pin: Pin? = nil, now: Date = Date()) -> String? {
        if let pin = pin, order.contains(pin.mac) {
            if online.contains(pin.mac) { return pin.mac }
            if now.timeIntervalSince(pin.heard) < Pin.patience { return nil }
        }
        if let busy = order.first(where: { running[$0]?.contains(id) == true }) { return online.contains(busy) ? busy : nil }
        return order.first { online.contains($0) && holders[$0]?.contains(id) == true }
    }

    /// The Mac a Bot or a group lives on when it is on only one of several (not synced to the others); otherwise nil.
    /// Said only once every paired Mac has been heard from, so a Mac not yet seen does not make everything look one-sided.
    static func onlyOn(_ id: String, order: [String], holders: [String: Set<String>]) -> String? {
        guard order.count > 1, order.allSatisfy({ holders[$0] != nil }) else { return nil }
        let having = order.filter { holders[$0]?.contains(id) == true }
        return having.count == 1 ? having[0] : nil
    }

    /// The pin after a home screen read from its Mac (asked for at `askedAt`); nil once it is let go: seen idle after having
    /// been seen answering, or idle `Pin.settle` after the message was sent. A read from another Mac changes nothing.
    static func update(_ pin: Pin, id: String, home: Home, from mac: String, askedAt: Date) -> Pin? {
        guard mac == pin.mac, askedAt > pin.since else { return pin }
        var out = pin; out.heard = max(pin.heard, askedAt)
        let bot = home.bots.first { $0.id == id }, group = home.groups.first { $0.id == id }
        let busy = (bot.map { $0.running || $0.pending > 0 } ?? false) || (group.map { $0.running || $0.pending > 0 } ?? false)
        if busy { out.seenBusy = true; return out }
        if bot == nil && group == nil { return nil }   // gone from that Mac
        return pin.seenBusy || askedAt.timeIntervalSince(pin.since) >= Pin.settle ? nil : out
    }

    /// The newest message time one Mac has for a Bot or group: what is marked as seen after reading it there.
    static func lastAt(_ id: String, in home: Home?) -> String? {
        home?.bots.first { $0.id == id }?.lastAt ?? home?.groups.first { $0.id == id }?.lastAt
    }

    /// One home screen from every Mac's last one, in the user's order. A Bot on several Macs shows once, with its newest
    /// message, and so does a group with the same id on several (restored from one backup); what is running or waiting for
    /// approval counts only on Macs that are on now, added up from every one of them.
    static func merge(_ homes: [String: Home], order: [String], online: Set<String>) -> Home? {
        let present = order.filter { homes[$0] != nil }
        guard !present.isEmpty else { return nil }
        var out = Home(bots: [], groups: [], sections: [], pending: 0)
        for mac in present {
            let home = homes[mac]!, on = online.contains(mac)
            for var bot in home.bots {
                if !on { bot.running = false; bot.pending = 0 }
                if let at = out.bots.firstIndex(where: { $0.id == bot.id }) {
                    var kept = out.bots[at]
                    if (bot.lastAt ?? "") > (kept.lastAt ?? "") { kept.lastAt = bot.lastAt; kept.preview = bot.preview }
                    kept.running = kept.running || bot.running; kept.pending += bot.pending
                    out.bots[at] = kept
                } else { out.bots.append(bot) }
            }
            for var group in home.groups {
                if !on { group.running = false; group.pending = 0 }
                if let at = out.groups.firstIndex(where: { $0.id == group.id }) {
                    var kept = out.groups[at]
                    if (group.lastAt ?? "") > (kept.lastAt ?? "") { kept.lastAt = group.lastAt; kept.preview = group.preview }
                    kept.running = kept.running || group.running; kept.pending += group.pending
                    out.groups[at] = kept
                } else { out.groups.append(group) }
            }
            for name in home.sections where !out.sections.contains(name) { out.sections.append(name) }
            if on { out.pending += home.pending }
        }
        return out
    }
}
