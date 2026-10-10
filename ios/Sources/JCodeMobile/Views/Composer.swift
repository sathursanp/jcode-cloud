import SwiftUI

struct Composer: View {
    @Environment(\.compactEdgePads) private var edgePads
    @FocusState private var isFocused: Bool
    @Binding var draft: String
    let isProcessing: Bool
    let isConnected: Bool
    let onSend: () -> Void
    let onInterrupt: () -> Void

    private let commands = ["/plan", "/continue", "/compact", "/new"]

    var body: some View {
        VStack(spacing: 8) {
            tokenReadout
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(commands, id: \.self) { command in
                        Button(command) {
                            draft = command
                            isFocused = true
                        }
                        .font(Theme.mono(10, weight: .medium))
                        .foregroundStyle(Theme.textSecondary)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 6)
                        .background(Theme.surfaceElevated)
                        .clipShape(Capsule())
                        .buttonStyle(.plain)
                        .accessibilityHint("Adds \(command) to the message")
                    }
                }
            }
            .frame(height: 30)
            messageRow
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
        .padding(.bottom, edgePads.bottom)
        .background(alignment: .top) {
            ZStack(alignment: .top) { Theme.background; Hairline() }
                .ignoresSafeArea(edges: .bottom)
        }
    }

    private var tokenReadout: some View {
        HStack(spacing: 5) {
            Image(systemName: "number")
            Text("\(compact(modelTokenInput)) in")
            Text("·").foregroundStyle(Theme.textTertiary)
            Text("\(compact(modelTokenOutput)) out")
            Spacer()
            if draft.hasPrefix("/") {
                Text("SLASH COMMANDS")
                    .font(Theme.mono(9, weight: .semibold))
                    .tracking(0.7)
                    .foregroundStyle(Theme.accent)
            }
        }
        .font(Theme.mono(10))
        .foregroundStyle(Theme.textTertiary)
        .accessibilityElement(children: .combine)
    }

    private var messageRow: some View {
        HStack(alignment: .bottom, spacing: 10) {
            TextField(isProcessing ? "Queue a message..." : "Message", text: $draft, axis: .vertical)
                .lineLimit(1...6)
                .font(.body)
                .foregroundStyle(Theme.textPrimary)
                .tint(Theme.accent)
                .focused($isFocused)
                .accessibilityIdentifier("composer_field")
                .padding(.horizontal, 14)
                .padding(.vertical, 12)
                .background(Theme.surface)
                .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.bubble, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: Theme.Radius.bubble, style: .continuous)
                        .stroke(isFocused ? Theme.accent.opacity(0.45) : Theme.border, lineWidth: 1)
                }
            if isProcessing {
                Button(action: onInterrupt) {
                    Image(systemName: "stop.fill")
                        .font(.subheadline.weight(.bold))
                        .foregroundStyle(Theme.textSecondary)
                        .frame(width: 40, height: 40)
                        .background(Theme.surface)
                        .clipShape(Circle())
                        .overlay { Circle().stroke(Theme.border, lineWidth: 1) }
                        .frame(width: 44, height: 44)
                }
                .buttonStyle(PressableButtonStyle())
                .accessibilityLabel("Stop")
            }
            Button(action: onSend) {
                Image(systemName: isProcessing ? "arrow.up.to.line" : "arrow.up")
                    .font(.subheadline.weight(.bold))
                    .foregroundStyle(canSend ? Theme.background : Theme.textTertiary)
                    .frame(width: 40, height: 40)
                    .background(canSend ? Theme.textPrimary : Theme.surfaceElevated)
                    .clipShape(Circle())
                    .frame(width: 44, height: 44)
            }
            .buttonStyle(PressableButtonStyle())
            .disabled(!canSend)
            .accessibilityLabel(isProcessing ? "Queue message" : "Send message")
        }
    }

    private var canSend: Bool {
        isConnected && !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }
    private var modelTokenInput: UInt64 { model.session.tokenInput }
    private var modelTokenOutput: UInt64 { model.session.tokenOutput }

    private func compact(_ count: UInt64) -> String {
        if count >= 1_000_000 { return String(format: "%.1fM", Double(count) / 1_000_000) }
        if count >= 1_000 { return String(format: "%.1fK", Double(count) / 1_000) }
        return String(count)
    }

    @Environment(AppModel.self) private var model
}
