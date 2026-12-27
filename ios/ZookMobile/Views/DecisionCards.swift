import SwiftUI

/// What a group waits for: 「照這個做」, a decision, or 「繼續」. The Mac takes each only as shown here (mobile_group_refused);
/// everything else about the group's work is done on the Mac.
struct PlanCard: View {
    let plan: GroupPlan, busy: Bool
    let confirm: () -> Void, stop: () -> Void
    @State private var open: Set<String> = []

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("主持人排好了 \(plan.tasks.count) 項工作，確認後才開始").font(.subheadline.weight(.semibold))
            ForEach(plan.tasks) { task in
                VStack(alignment: .leading, spacing: 6) {
                    Button { if open.remove(task.id) == nil { open.insert(task.id) } } label: {
                        HStack(alignment: .firstTextBaseline, spacing: 8) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("\(task.n). \(task.title)").font(.subheadline).foregroundStyle(.primary)
                                Text("\(task.who) · \(task.does)").font(.caption).foregroundStyle(.secondary)
                            }
                            .multilineTextAlignment(.leading).frame(maxWidth: .infinity, alignment: .leading)
                            Image(systemName: open.contains(task.id) ? "chevron.up" : "chevron.down").font(.caption).foregroundStyle(.secondary)
                        }.contentShape(Rectangle())
                    }.buttonStyle(.plain)
                    if open.contains(task.id) {
                        Text(task.spec).font(.footnote)
                        if task.cut { Text("內容較長，只顯示前面；全文在 Mac 上。").font(.caption).foregroundStyle(.orange) }
                        Text("怎樣算完成：\(task.doneWhen)").font(.footnote)
                    }
                }
                Divider()
            }
            if let blocked = plan.blocked { Text(blocked).font(.footnote.weight(.semibold)) }
            HStack {
                if plan.blocked == nil { Button("照這個做") { confirm() }.buttonStyle(.borderedProminent) }
                Button("不要，停止") { stop() }.buttonStyle(.bordered)
                if busy { ProgressView().controlSize(.small) }
            }.disabled(busy)
        }
        .modifier(CardFrame(tint: .orange))
    }
}

struct GateCard: View {
    let gate: GroupGate, busy: Bool
    let answer: (String) -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(gate.question).font(.subheadline.weight(.semibold))
            Text(gate.note).font(.caption).foregroundStyle(.secondary)
            ForEach(gate.options, id: \.self) { option in
                Button { answer(option) } label: { Text(option).multilineTextAlignment(.leading) }.buttonStyle(.bordered).buttonBorderShape(.roundedRectangle(radius: 16))
            }
            if busy { ProgressView().controlSize(.small) }
        }
        .disabled(busy).modifier(CardFrame(tint: .blue))
    }
}

struct ResumeCard: View {
    let resume: GroupResume, busy: Bool
    let go: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(resume.text).font(.subheadline)
            HStack { Button("繼續") { go() }.buttonStyle(.borderedProminent); if busy { ProgressView().controlSize(.small) } }
        }
        .disabled(busy).modifier(CardFrame(tint: .blue))
    }
}

/// A question already answered, kept under its reply to read back.
struct AnsweredCard: View {
    let asked: AnsweredQuestion

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(asked.question).font(.footnote).foregroundStyle(.secondary)
            Text("你回答：\(asked.answer)").font(.footnote.weight(.semibold))
        }
        .modifier(CardFrame(tint: .gray)).padding(.trailing, 32)
    }
}

private struct CardFrame: ViewModifier {
    let tint: Color
    func body(content: Content) -> some View {
        content.fixedSize(horizontal: false, vertical: true)  // long words wrap, never cut with 「…」
            .padding(14).frame(maxWidth: .infinity, alignment: .leading).background(tint.opacity(0.12), in: RoundedRectangle(cornerRadius: 16))
    }
}
