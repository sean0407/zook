// What the phone shows. These mirror the backend's /api/mobile/* views.
import Foundation

struct BotSummary: Codable, Identifiable, Equatable {
    var id: String, name: String, color: String?, shape: String?, section: String, pinned: Bool, model: String, preview: String, lastAt: String?, running: Bool, pending: Int, jobTitle: String?
}

struct GroupSummary: Codable, Identifiable, Equatable {
    var id: String, name: String, botIds: [String], running: Bool, preview: String, lastAt: String?, pending: Int
}

struct Home: Codable, Equatable {
    var bots: [BotSummary], groups: [GroupSummary], sections: [String], pending: Int
}

struct ChatMessage: Codable, Identifiable, Equatable {
    var id: String, role: String, content: String, status: String, createdAt: String?, botId: String?, botName: String?, note: String?, author: String?, attachments: Int?, options: [String]?, asked: [AnsweredQuestion]?
}

/// A question answered during a reply, on the Mac or here. An older Mac sends none.
struct AnsweredQuestion: Codable, Identifiable, Equatable { var id: String, question: String, answer: String }

/// A question a Bot asks in the middle of its work. Answering it approves nothing.
struct BotQuestion: Codable, Identifiable, Equatable {
    var id: String, botName: String, question: String, options: [String]
}

struct Approval: Codable, Identifiable, Equatable {
    var id: String, jobId: String, botId: String, botName: String, category: String, text: String
}

struct ActivityItem: Codable, Identifiable, Equatable {
    var id: String, text: String, state: String, createdAt: String?, `where`: String?
}

struct BotHeader: Codable, Equatable { var id: String, name: String, color: String?, shape: String?, model: String? }

struct ChatSummary: Codable, Identifiable, Equatable { var id: String, title: String, updatedAt: String?, open: Bool }

struct BotConversation: Codable, Equatable {
    var bot: BotHeader, messages: [ChatMessage], running: Bool, activeJobId: String?, approvals: [Approval], activity: [ActivityItem], chats: [ChatSummary]?, questions: [BotQuestion]?, openChatId: String?
}

struct ScheduleItem: Codable, Identifiable, Equatable { var id: String, content: String, when: String, target: String, on: Bool, group: Bool, note: String? }
struct ScheduleList: Codable, Equatable { var schedules: [ScheduleItem], elsewhere: [ScheduleItem]? }
struct Notice: Codable, Equatable { var seq: Int, title: String, body: String, targetId: String? }
struct NoticeList: Codable, Equatable { var seq: Int, items: [Notice] }
private struct UploadedPhoto: Codable { var id: String }

struct GroupHeader: Codable, Equatable { var id: String, name: String }

struct GroupConversation: Codable, Equatable {
    var group: GroupHeader, members: [BotHeader], messages: [ChatMessage], running: Bool, speaking: [String], approvals: [Approval], awaiting: GroupAwaiting?
}

/// What the group waits for the user to say. An older Mac sends none, and then nothing of it is shown.
struct GroupAwaiting: Codable, Equatable {
    var plan: GroupPlan?
    var gates: [GroupGate]
    var resume: GroupResume?
}
/// `mark` names the plan as shown: the Mac confirms or stops only that one. `blocked`: why it can only be confirmed on the Mac.
struct GroupPlan: Codable, Equatable { var mark: String, tasks: [PlannedTask], blocked: String? }
struct PlannedTask: Codable, Identifiable, Equatable { var id: String, n: Int, title: String, who: String, does: String, spec: String, doneWhen: String, cut: Bool }
/// `mark` names this asking of the decision: the Mac takes no answer to one it has opened again or changed since.
struct GroupGate: Codable, Identifiable, Equatable { var id: String, mark: String, question: String, options: [String], note: String }
struct GroupResume: Codable, Equatable { var runId: String, text: String }

struct QuotaWindow: Codable, Equatable { var label: String, usedPercent: Double }
struct ProviderQuota: Codable, Equatable { var windows: [QuotaWindow]? }
struct ProviderUsage: Codable, Identifiable, Equatable {
    var id: String, name: String, status: String?, email: String?, quota: ProviderQuota?
}
struct QuotaView: Codable, Equatable { var providers: [ProviderUsage]; var usageDetectEvery: Int? }
/// 自動偵測使用量 as the Mac has it now, and when its last detection ended (no CLI runs to answer).
struct UsageDetectStatus: Codable, Equatable { var usageDetectEvery: Int; var doneAt: Double; var running: Bool }

struct ProviderOption: Codable, Identifiable, Equatable { var id: String, name: String, installed: Bool }

/// What the Mac is set to. Shown on the phone, changed only on the Mac.
struct SwitchItem: Codable, Identifiable, Equatable { var id: String, name: String, on: Bool }
struct PairedDevice: Codable, Identifiable, Equatable { var id: String, name: String, lastSeenAt: String? }
struct MacSettings: Codable, Equatable {
    var mac: String, webSearch: Bool, model: String
    var connectors: [SwitchItem], skills: [SwitchItem], devices: [PairedDevice], thisDevice: String?
}
struct ProviderList: Codable, Equatable { var providers: [ProviderOption] }

/// Typed calls on top of a link.
struct ZookAPI {
    let link: ZookLink

    private func get<T: Decodable>(_ path: String) async throws -> T {
        let (status, data) = try await link.request("GET", path)
        guard status == 200 else { throw LinkError.server(status, ZookAPI.message(data)) }
        return try JSONDecoder().decode(T.self, from: data)
    }

    private func post(_ path: String, _ body: [String: Any]) async throws {
        let (status, data) = try await link.request("POST", path, body: try JSONSerialization.data(withJSONObject: body))
        guard (200..<300).contains(status) else { throw LinkError.server(status, ZookAPI.message(data)) }
    }

    static func message(_ data: Data) -> String {
        (((try? JSONSerialization.jsonObject(with: data)) as? [String: Any])?["error"] as? String) ?? "沒有成功，請再試一次。"
    }

    func home() async throws -> Home { try await get("/api/mobile/home") }
    func bot(_ id: String) async throws -> BotConversation { try await get("/api/mobile/bots/" + id) }
    func group(_ id: String) async throws -> GroupConversation { try await get("/api/mobile/groups/" + id) }
    func quota() async throws -> QuotaView { try await get("/api/quota") }
    /// 自動偵測使用量: minutes between detections on the Mac, 0 is off.
    func setUsageDetect(every: Int) async throws { try await post("/api/quota/auto", ["every": every]) }
    func usageDetectStatus() async throws -> UsageDetectStatus { try await get("/api/quota/auto") }
    /// `shown`: the conversation on the screen and its last message. The Mac takes the message only while its open conversation is
    /// still that, as shown, and never opens another one (#190). True when the Mac has only said 「收到」: whether it goes in is
    /// decided after, and sending the same again (same clientId) hears how it went.
    @discardableResult
    func send(toBot id: String, _ text: String, photos: [String] = [], clientId: String = UUID().uuidString, shown: (chat: String, last: String)? = nil) async throws -> Bool {
        var body: [String: Any] = ["botId": id, "content": text, "attachments": photos, "clientId": clientId]
        if let shown = shown { body["chatId"] = shown.chat; body["lastId"] = shown.last }
        let (status, data) = try await link.request("POST", "/api/chat", body: try JSONSerialization.data(withJSONObject: body))
        guard (200..<300).contains(status) else { throw LinkError.server(status, ZookAPI.message(data)) }
        return ((try? JSONSerialization.jsonObject(with: data)) as? [String: Any])?["accepted"] as? Bool == true
    }
    /// Sends one photo (already made small) to the Mac and returns its id, to attach to the next message.
    func upload(photo: Data) async throws -> String {
        let (status, data) = try await link.request("POST", "/api/mobile/photos", body: try JSONSerialization.data(withJSONObject: ["data": photo.base64EncodedString()]), timeout: 90)
        guard (200..<300).contains(status) else { throw LinkError.server(status, ZookAPI.message(data)) }
        return try JSONDecoder().decode(UploadedPhoto.self, from: data).id
    }
    /// This Mac's schedules, and the other Macs' (shown only: they run on their own Mac).
    func schedules() async throws -> ScheduleList { try await get("/api/mobile/schedules") }
    /// `action` is pause, resume or delete. Making and changing schedules stays on the Mac.
    func schedule(_ id: String, _ action: String) async throws { try await post("/api/mobile/schedules/" + id, ["action": action]) }
    func openChat(bot id: String, chat: String) async throws { try await post("/api/mobile/bots/" + id + "/chats", ["chatId": chat]) }
    func newChat(bot id: String) async throws { try await post("/api/mobile/bots/" + id + "/chats", ["new": true]) }
    func notices(after seq: Int) async throws -> NoticeList { try await get("/api/notifications?after=\(seq)") }
    func send(toGroup id: String, _ text: String, clientId: String = UUID().uuidString) async throws { try await post("/api/groups/" + id + "/messages", ["content": text, "clientId": clientId]) }
    func answer(_ question: String, _ text: String) async throws { try await post("/api/questions/" + question, ["answer": text]) }
    func decide(_ approval: String, approve: Bool) async throws { try await post("/api/approvals/" + approval, ["decision": approve ? "approve" : "deny"]) }
    /// 「照這個做」 for the plan as shown, a decision's option, and 「繼續」 for the pause as shown: the Mac refuses anything that has moved on (409).
    func confirm(_ plan: GroupPlan, group id: String) async throws { try await post("/api/groups/" + id + "/tasks/confirm", ["tasks": plan.tasks.map(\.id), "mark": plan.mark]) }
    /// 「不要，停止」 on the plan's card: never a later round.
    func stop(_ plan: GroupPlan, group id: String) async throws { try await post("/api/groups/" + id + "/stop", ["mark": plan.mark]) }
    func decide(gate: GroupGate, _ option: String, group id: String) async throws { try await post("/api/groups/" + id + "/gates/" + gate.id, ["answer": option, "mark": gate.mark]) }
    func resume(_ shown: GroupResume, group id: String) async throws { try await post("/api/groups/" + id + "/continue", ["runId": shown.runId]) }
    func providers() async throws -> [ProviderOption] { let list: ProviderList = try await get("/api/providers"); return list.providers }
    /// `provider` empty means the Mac's default model. Sent again with the same `clientId`, the Bot is made only once.
    func createBot(name: String, instructions: String, provider: String, color: String, shape: String, clientId: String) async throws {
        try await post("/api/mobile/bots", ["name": name, "instructions": instructions, "provider": provider, "color": color, "shape": shape, "clientId": clientId])
    }
    func settings() async throws -> MacSettings { try await get("/api/mobile/settings") }
    func stop(job id: String) async throws { try await post("/api/jobs/" + id + "/cancel", [:]) }
    func stop(group id: String) async throws { try await post("/api/groups/" + id + "/stop", [:]) }
    /// 全部停止: every running reply and group discussion on the Mac, and the messages waiting in line.
    func stopAll() async throws { try await post("/api/stop-all", [:]) }
}
