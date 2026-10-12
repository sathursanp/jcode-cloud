import SwiftUI

/// Shown above the transcript when another device owns this session.
///
/// The transcript stays visible underneath. Reconnecting takes the session
/// over, so the device the user acts on always wins.
struct ElsewhereCard: View {
    let onReconnect: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(alignment: .center, spacing: 12) {
                Image(systemName: "laptopcomputer.and.iphone")
                    .font(Theme.icon(18, weight: .semibold))
                    .foregroundStyle(Theme.accent)
                    .frame(width: 40, height: 40)
                    .background(Theme.accentTint, in: RoundedRectangle(cornerRadius: 10))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Open on another device")
                        .font(Theme.sans(15, weight: .semibold))
                        .foregroundStyle(Theme.textPrimary)
                    Text("Paused here. No retry loop.")
                        .font(Theme.sans(13))
                        .foregroundStyle(Theme.textSecondary)
                }
                Spacer(minLength: 0)
            }
            Button(action: onReconnect) {
                Text("Reconnect here")
                    .font(Theme.sans(15, weight: .semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .frame(maxWidth: .infinity, minHeight: 44)
                    .background(Theme.accent, in: RoundedRectangle(cornerRadius: 12))
            }
            .buttonStyle(PressableButtonStyle(scale: 0.98))
            .accessibilityLabel("Reconnect here")
            .accessibilityHint("Takes this session over from the other device")
        }
        .padding(16)
        .background(Theme.surfaceElevated, in: RoundedRectangle(cornerRadius: 16))
        .overlay(RoundedRectangle(cornerRadius: 16).stroke(Theme.border, lineWidth: 1))
        .padding(.horizontal, 16)
    }
}
