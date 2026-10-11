import SwiftUI

struct Composer: View {
    @Environment(\.compactEdgePads) private var edgePads
    @Environment(AppModel.self) private var model
    @FocusState private var isFocused: Bool
    @Binding var draft: String
    let isProcessing: Bool
    let isConnected: Bool
    let modelLabel: String
    let onModelTap: () -> Void
    let onSend: () -> Void
    let onInterrupt: () -> Void

    private let commands = ["/plan", "/continue", "/compact", "/new"]

    var body: some View {
        VStack(spacing: 8) {
            chipRow
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(commands, id: \.self) { command in
                        Button(command) {
                            draft = command
                            isFocused = true
                        }
                        .font(Theme.mono(11))
                        .foregroundStyle(Theme.textSecondary)
                        .padding(.horizontal, 10)
                        .frame(height: 28)
                        .overlay { Capsule().stroke(Theme.border, lineWidth: 1) }
                        .buttonStyle(.plain)
                        .accessibilityHint("Adds \(command) to the message")
                    }
                }
            }
            .frame(height: 30)
            messageField
            actionRow
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
        .padding(.bottom, edgePads.bottom)
        .background(alignment: .top) {
            ZStack(alignment: .top) {
                Theme.background
                Rectangle().fill(Theme.borderSoft).frame(height: 1)
            }
            .ignoresSafeArea(edges: .bottom)
        }
    }

    /// Model·effort chip (opens the picker) and token in/out readouts.
    private var chipRow: some View {
        HStack(spacing: 6) {
            Button(action: onModelTap) {
                Text(modelLabel)
                    .font(Theme.sans(11))
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                    .padding(.horizontal, 10)
                    .frame(height: 28)
                    .overlay { Capsule().stroke(Theme.border, lineWidth: 1) }
                    .padding(.vertical, 8)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityHint("Opens model and reasoning effort options")
            HStack(spacing: 6) {
                tokenChip("\(compact(modelTokenInput)) in")
                tokenChip("\(compact(modelTokenOutput)) out")
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 0)
            if draft.hasPrefix("/") {
                Text("SLASH COMMANDS")
                    .font(Theme.mono(9, weight: .semibold))
                    .tracking(0.7)
                    .foregroundStyle(Theme.accent)
            }
        }
    }

    private func tokenChip(_ text: String) -> some View {
        Text(text)
            .font(Theme.mono(11))
            .foregroundStyle(Theme.textSecondary)
            .padding(.horizontal, 10)
            .frame(height: 28)
            .overlay { Capsule().stroke(Theme.border, lineWidth: 1) }
    }

    private var messageField: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
        return TextField(isProcessing ? "Queue a message..." : "Message", text: $draft, axis: .vertical)
            .lineLimit(1...6)
            .font(.subheadline)
            .foregroundStyle(Theme.textPrimary)
            .tint(Theme.accent)
            .focused($isFocused)
            .accessibilityIdentifier("composer_field")
            .padding(.horizontal, 12)
            .padding(.vertical, 10)
            .background(Theme.surfaceElevated, in: shape)
            .overlay {
                shape.stroke(isFocused ? Theme.accent : Theme.border, lineWidth: isFocused ? 2 : 1)
            }
    }

    /// Stop (quiet) while a turn runs, then the white pill send. Both sit right-aligned under the field.
    private var actionRow: some View {
        HStack(spacing: 10) {
            Spacer(minLength: 0)
            if isProcessing {
                Button("Stop", action: onInterrupt)
                    .buttonStyle(.quiet)
                    .accessibilityLabel("Stop")
            }
            Button(action: onSend) {
                Text(isProcessing ? "Interrupt + send ↗" : "Send")
            }
            .buttonStyle(.pill)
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
}
