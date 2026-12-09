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
    static func decode(_ data: Data) -> [PairedMac] {
        if let saved = try? JSONDecoder().decode(Saved.self, from: data) { return saved.macs }
        if let one = try? JSONDecoder().decode(Credentials.self, from: data) { return [PairedMac(credentials: one, name: "")] }
        return []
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

enum MacChoice {
    /// The first Mac in the user's order that is on.
    static func first(order: [String], online: Set<String>) -> String? { order.first { online.contains($0) } }

    /// The Mac that takes a message for a Bot or a group: the first one in order that is on and has it.
    /// nil when no Mac that is on has it: nothing is sent, rather than sent to a Mac that does not know it.
    /// A Mac lately seen answering for it (`running`) keeps it: while that Mac is out of reach for a moment nothing is sent
    /// elsewhere, so two Macs never answer for the same Bot at once. The caller lets an answer that long went unseen go.
    static func route(_ id: String, order: [String], online: Set<String>, holders: [String: Set<String>], running: [String: Set<String>] = [:]) -> String? {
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

    /// One home screen from every Mac's last one, in the user's order. A Bot on several Macs shows once, with its newest
    /// message; what is running or waiting for approval counts only on Macs that are on now.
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
            for var group in home.groups where !out.groups.contains(where: { $0.id == group.id }) {
                if !on { group.running = false; group.pending = 0 }
                out.groups.append(group)
            }
            for name in home.sections where !out.sections.contains(name) { out.sections.append(name) }
            if on { out.pending += home.pending }
        }
        return out
    }
}
