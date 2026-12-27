import SwiftUI

/// Shown instead of the pairing screen while the saved pairings cannot be read: this phone may well be paired.
struct PairingUnreadableView: View {
    let retry: () -> Void

    var body: some View {
        VStack(spacing: 18) {
            Image(systemName: "key.slash").font(.system(size: 40)).foregroundStyle(.secondary)
            Text(PairingStore.unreadable).font(.headline).multilineTextAlignment(.center).fixedSize(horizontal: false, vertical: true)
            Button("再試一次", action: retry).buttonStyle(.borderedProminent).controlSize(.large)
        }
        .padding(.horizontal, 28)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}
