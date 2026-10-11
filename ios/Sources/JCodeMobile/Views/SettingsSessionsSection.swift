import JCodeKit
import SwiftUI

struct SettingsSessionsSection: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Binding var renameDraft: String
    @Binding var showRename: Bool

    var body: some View {
        Section {
            if model.cloudSessions.isEmpty {
                ForEach(model.session.allSessions, id: \.self) { sessionID in
                    sessionRow(sessionID)
                }
            } else {
                ForEach(model.cloudSessions.prefix(10)) { session in
                    Button {
                        model.openSession(session)
                        dismiss()
                    } label: {
                        HStack(spacing: 12) {
                            LiveDot(active: session.alive)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(session.displayTitle)
                                    .font(.subheadline)
                                    .foregroundStyle(Theme.textPrimary)
                                    .lineLimit(1)
                                Text(session.workingDir)
                                    .font(Theme.mono(10))
                                    .foregroundStyle(Theme.textTertiary)
                                    .lineLimit(1)
                            }
                            Spacer(minLength: 8)
                            if session.id == model.session.sessionID {
                                Image(systemName: "checkmark")
                                    .font(Theme.icon(13, weight: .semibold))
                                    .foregroundStyle(Theme.accent)
                                    .accessibilityHidden(true)
                            }
                        }
                        .frame(minHeight: 44)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .listRowBackground(Theme.surface)
                    .accessibilityLabel("Session \(session.displayTitle), \(session.workingDir)")
                    .accessibilityHint("Opens this cached or live session")
                }
            }
            Button {
                renameDraft = model.session.sessionTitle ?? ""
                showRename = true
            } label: {
                actionLabel("Rename current session", systemImage: "pencil", tint: Theme.textPrimary)
            }
            .buttonStyle(.plain)
            .listRowBackground(Theme.surface)
            .accessibilityHint("Opens a field to rename the active session")
            Button { model.compactConversation() } label: {
                actionLabel(
                    "Compact conversation",
                    systemImage: "arrow.down.right.and.arrow.up.left",
                    tint: Theme.textPrimary
                )
            }
            .buttonStyle(.plain)
            .listRowBackground(Theme.surface)
            .accessibilityHint("Summarizes older messages to free context")
            Button {
                model.clearConversation()
                dismiss()
            } label: {
                actionLabel("New session", systemImage: "square.and.pencil", tint: Theme.accent)
            }
            .buttonStyle(.plain)
            .listRowBackground(Theme.surface)
            .accessibilityHint("Clears the conversation and starts fresh")
        } header: {
            Eyebrow("Session")
        }
    }

    private func actionLabel(_ title: String, systemImage: String, tint: Color) -> some View {
        Label {
            Text(title)
                .font(.subheadline.weight(.medium))
        } icon: {
            Image(systemName: systemImage)
        }
        .foregroundStyle(tint)
        .frame(minHeight: 44, alignment: .leading)
        .contentShape(Rectangle())
    }

    private func sessionRow(_ sessionID: String) -> some View {
        let isActive = sessionID == model.session.sessionID
        let title = model.session.title(forSession: sessionID)
        return Button {
            model.switchSession(sessionID)
            dismiss()
        } label: {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 2) {
                    if let title {
                        Text(title)
                            .font(.subheadline)
                            .foregroundStyle(Theme.textPrimary)
                            .lineLimit(1)
                    }
                    Text(shortSessionID(sessionID))
                        .font(Theme.mono(title == nil ? 13 : 10))
                        .foregroundStyle(title == nil ? Theme.textPrimary : Theme.textTertiary)
                        .lineLimit(1)
                }
                Spacer(minLength: 8)
                if isActive {
                    Image(systemName: "checkmark")
                        .font(Theme.icon(13, weight: .semibold))
                        .foregroundStyle(Theme.accent)
                        .accessibilityHidden(true)
                }
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .listRowBackground(Theme.surface)
        .accessibilityLabel("Session \(title ?? shortSessionID(sessionID))")
        .accessibilityValue(isActive ? "Current" : "")
        .accessibilityHint("Switches to this session")
        .accessibilityAddTraits(isActive ? [.isSelected] : [])
    }

    private func shortSessionID(_ id: String) -> String {
        id.count > 24 ? String(id.prefix(24)) + "…" : id
    }
}
