import SwiftUI

/// Shown instead of the pairing screen while the saved pairings are not known: this phone may well be paired.
/// Locked, it only waits; damaged for good, the user may start over, after being told what that replaces.
struct PairingProblemView: View {
    let problem: PairingProblem
    let retry: () -> Void, startOver: () -> Void
    @State private var asking = false

    var body: some View {
        VStack(spacing: 18) {
            Image(systemName: problem == .damaged ? "exclamationmark.triangle" : "key.slash").font(.system(size: 40)).foregroundStyle(.secondary)
            Text(problem.localizedDescription).font(.headline).multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
            Button("再試一次", action: retry).buttonStyle(.borderedProminent).controlSize(.large)
            if problem == .damaged { Button("重新配對") { asking = true }.controlSize(.large) }
        }
        .padding(.horizontal, 28)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .alert("要重新配對嗎？", isPresented: $asking) {
            Button("重新配對", role: .destructive) { startOver() }
            Button("取消", role: .cancel) {}
        } message: { Text("新的配對會取代這支 iPhone 上原有的 Mac 清單。每台 Mac 都要重新產生配對碼，再掃描一次。") }
    }
}
