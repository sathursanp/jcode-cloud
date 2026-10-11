import PhotosUI
import SwiftUI

/// Slash commands offered by the + menu and by the suggestion list above the card.
struct ComposerCommand: Identifiable, Equatable {
    let name: String
    let hint: String
    var id: String { name }

    static let all: [ComposerCommand] = [
        ComposerCommand(name: "/plan", hint: "Plan before changing anything"),
        ComposerCommand(name: "/continue", hint: "Pick up interrupted work"),
        ComposerCommand(name: "/compact", hint: "Summarise the conversation"),
        ComposerCommand(name: "/new", hint: "Start a new session"),
    ]
}

/// Fill for the round controls: a white overlay that sits a shade lighter than the card.
enum ComposerChrome {
    static let controlFill = Color.white.opacity(0.08)
}

/// "+" menu: photos, files, then slash commands that fill the draft.
struct ComposerPlusMenu: View {
    @Binding var photoItems: [PhotosPickerItem]
    let onFiles: () -> Void
    let onCommand: (ComposerCommand) -> Void

    var body: some View {
        Menu {
            PhotosPicker(selection: $photoItems, maxSelectionCount: 8, matching: .images) {
                Label("Photos", systemImage: "photo.on.rectangle")
            }
            Button(action: onFiles) {
                Label("Files", systemImage: "folder")
            }
            Divider()
            ForEach(ComposerCommand.all) { command in
                Button(command.name) { onCommand(command) }
            }
        } label: {
            Image(systemName: "plus")
                .font(Theme.icon(18, weight: .medium))
                .foregroundStyle(Theme.textPrimary)
                .frame(width: 44, height: 44)
                .background(ComposerChrome.controlFill, in: Circle())
                .contentShape(Circle())
        }
        .menuIndicator(.hidden)
        .accessibilityLabel("Add attachment or command")
    }
}

/// Capsule showing the model (white) and reasoning effort (grey). Opens the model picker.
struct ComposerModelPill: View {
    let modelName: String
    let effort: String?
    let action: () -> Void

    private var effortLabel: String? {
        guard let effort, !effort.isEmpty else { return nil }
        return effort.capitalized
    }

    var body: some View {
        Button(action: action) {
            HStack(spacing: 6) {
                Text(modelName)
                    .foregroundStyle(Theme.textPrimary)
                if let effortLabel {
                    Text(effortLabel)
                        .foregroundStyle(Theme.textSecondary)
                }
            }
            .font(Theme.sans(17))
            .lineLimit(1)
            .truncationMode(.middle)
            .padding(.horizontal, 16)
            .frame(height: 44)
            .background(ComposerChrome.controlFill, in: Capsule())
            .contentShape(Capsule())
        }
        .buttonStyle(PressableButtonStyle())
        .accessibilityLabel(effortLabel.map { "Model \(modelName), effort \($0)" } ?? "Model \(modelName)")
        .accessibilityHint("Opens model and reasoning effort options")
    }
}

/// Dictation toggle. Listening shows an accent tint and a pulse ring (static under Reduce Motion).
struct ComposerMicButton: View {
    let isListening: Bool
    let action: () -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var pulse = false

    var body: some View {
        let animate = isListening && !reduceMotion
        Button(action: action) {
            ZStack {
                Circle()
                    .stroke(Theme.accent, lineWidth: 2)
                    .scaleEffect(pulse && animate ? 1.35 : 1)
                    .opacity(isListening ? (animate && pulse ? 0 : 0.6) : 0)
                Circle()
                    .fill(isListening ? Theme.accentTint : ComposerChrome.controlFill)
                Image(systemName: isListening ? "mic.fill" : "mic")
                    .font(Theme.icon(17, weight: .medium))
                    .foregroundStyle(isListening ? Theme.accent : Theme.textPrimary)
            }
            .frame(width: 44, height: 44)
            .contentShape(Circle())
        }
        .buttonStyle(PressableButtonStyle())
        .accessibilityLabel(isListening ? "Stop dictation" : "Dictate")
        .onChange(of: animate, initial: true) { _, running in
            pulse = false
            guard running else { return }
            withAnimation(.easeOut(duration: 1.2).repeatForever(autoreverses: false)) {
                pulse = true
            }
        }
    }
}

/// Accent send circle with a white arrow. Also shows Stop (idle turn-running control) or Queue.
struct ComposerSendButton: View {
    enum Mode: Equatable { case send, queue, stop }

    let mode: Mode
    let enabled: Bool
    let action: () -> Void

    private var label: String {
        switch mode {
        case .send: "Send message"
        case .queue: "Queue message"
        case .stop: "Stop"
        }
    }

    var body: some View {
        Button(action: action) {
            Image(systemName: mode == .stop ? "stop.fill" : "arrow.up")
                .font(Theme.icon(17, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .frame(width: 44, height: 44)
                .background(Theme.accent, in: Circle())
                .contentShape(Circle())
                .opacity(enabled ? 1 : 0.35)
        }
        .buttonStyle(PressableButtonStyle())
        .disabled(!enabled)
        .accessibilityLabel(label)
    }
}
