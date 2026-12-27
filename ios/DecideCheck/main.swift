// Reads what the Mac sends for a group and a Bot with the phone's own types (tests/ios_decide_test.py makes the files).
//   decidecheck <group> <group from an older Mac> <group with nothing waiting> <Bot>
import Foundation

func fail(_ why: String) -> Never { print("FAILED: " + why); exit(1) }
func read<T: Decodable>(_ at: Int) -> T {
    do { return try JSONDecoder().decode(T.self, from: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[at]))) } catch { fail("file \(at): \(error)") }
}

let now: GroupConversation = read(1), older: GroupConversation = read(2), quiet: GroupConversation = read(3), bot: BotConversation = read(4)
guard let plan = now.awaiting?.plan, plan.mark.count == 32, plan.blocked == nil, plan.tasks.map(\.id) == ["t1"], plan.tasks[0].does == "會改檔案", !plan.tasks[0].cut else { fail("the plan") }
guard now.awaiting?.gates.map(\.options) == [["A", "B"]], now.awaiting?.gates.first?.mark.count == 32, now.awaiting?.resume == nil else { fail("the decision") }
guard older.awaiting == nil else { fail("an older Mac sends nothing to decide") }
guard let empty = quiet.awaiting, empty.plan == nil, empty.gates.isEmpty, empty.resume?.runId == "r1" else { fail("the pause") }
guard bot.messages.compactMap(\.asked).flatMap({ $0 }).map(\.answer) == ["三點"], bot.messages.contains(where: { $0.asked == nil }) else { fail("the answered question") }
print("decide: ok")
