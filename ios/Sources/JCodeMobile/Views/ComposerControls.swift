import JCodeKit
import PhotosUI
import SwiftUI

/// Slash commands offered by the + menu and by the suggestion list above the card.
struct ComposerCommand: Identifiable, Equatable {
    let name: String
    let hint: String
    var id: String { name }

    static let all: [ComposerCommand] = [
        ComposerCommand(name: "/goal", hint: "Keep working until a judge says it's done"),
        ComposerCommand(name: "/plan", hint: "Plan before changing anything"),
        ComposerCommand(name: "/continue", hint: "Pick up interrupted work"),
        ComposerCommand(name: "/compact", hint: "Summarise the conversation"),
        ComposerCommand(name: "/model", hint: "Switch model"),
        ComposerCommand(name: "/effort", hint: "Set reasoning effort"),
        ComposerCommand(name: "/rename", hint: "Rename this session"),
        ComposerCommand(name: "/handoff", hint: "Continue this session in a Discord thread"),
    ]
}

/// Fill for the round controls: an overlay that sits a shade off the card (white in dark, black in light).
/// Visual controls are 36 pt; `hitArea()` pads the tap target to 44 pt without growing the visual.
enum ComposerChrome {
    static let controlFill = Color(light: .black.withAlphaComponent(0.05), dark: .white.withAlphaComponent(0.08))
    static let controlSize: CGFloat = 36
    static let hitSize: CGFloat = 44
}

extension View {
    /// Expands the tappable area to at least 44 pt around a smaller visual.
    fileprivate func composerHitArea() -> some View {
        frame(minWidth: ComposerChrome.hitSize, minHeight: ComposerChrome.hitSize)
            .contentShape(Rectangle())
    }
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
                .font(Theme.icon(15, weight: .medium))
                .foregroundStyle(Theme.textPrimary)
                .frame(width: ComposerChrome.controlSize, height: ComposerChrome.controlSize)
                .background(ComposerChrome.controlFill, in: Circle())
                .composerHitArea()
        }
        .menuIndicator(.hidden)
        .accessibilityLabel("Add attachment or command")
    }
}

/// Capsule showing the model name (white) and reasoning effort (grey). Without an effort it shows the
/// model's tier instead. Opens the model picker. One line; the text shrinks slightly rather than truncating.
struct ComposerModelPill: View {
    let modelID: String
    let effort: String?
    let action: () -> Void

    private var effortLabel: String? {
        guard let effort, !effort.isEmpty else { return nil }
        return effort.capitalized
    }

    var body: some View {
        let display = ModelDisplayName.parts(modelID)
        let detail = effortLabel ?? display.tier
        Button(action: action) {
            HStack(spacing: 6) {
                Text(display.name)
                    .foregroundStyle(Theme.textPrimary)
                if let detail {
                    Text(detail)
                        .foregroundStyle(Theme.textSecondary)
                }
            }
            .font(Theme.sans(15))
            .lineLimit(1)
            .minimumScaleFactor(0.85)
            .padding(.horizontal, 14)
            .frame(height: ComposerChrome.controlSize)
            .background(ComposerChrome.controlFill, in: Capsule())
            .composerHitArea()
        }
        .buttonStyle(PressableButtonStyle())
        .accessibilityLabel(detail.map { "Model \(display.name), \($0)" } ?? "Model \(display.name)")
        .accessibilityValue(modelID)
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
                    .font(Theme.icon(15, weight: .medium))
                    .foregroundStyle(isListening ? Theme.accent : Theme.textPrimary)
            }
            .frame(width: ComposerChrome.controlSize, height: ComposerChrome.controlSize)
            .composerHitArea()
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
                .font(Theme.icon(15, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .frame(width: ComposerChrome.controlSize, height: ComposerChrome.controlSize)
                .background(Theme.accent, in: Circle())
                .opacity(enabled ? 1 : 0.35)
                .composerHitArea()
        }
        .buttonStyle(PressableButtonStyle())
        .disabled(!enabled)
        .accessibilityLabel(label)
    }
}
