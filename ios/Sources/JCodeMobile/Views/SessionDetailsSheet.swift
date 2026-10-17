import JCodeKit
import SwiftUI
import UIKit

/// Behind a tap on the chat title: the session's live activity and connection (as the web chat
/// header shows them), its facts, inline rename, and the Discord handoff.
/// Sized by the caller (medium and large detents, drag indicator).
struct SessionDetailsSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Environment(\.openURL) private var openURL
    @State private var editing = false
    @State private var titleDraft = ""
    @State private var copiedID = false
    @State private var copiedLink = false
    @FocusState private var titleFocused: Bool

    private static let discord = Color(hex: 0x5865F2)

    private var sessionID: String? { model.parentSessionID ?? model.session.sessionID }
    private var summary: CloudSessionSummary? {
        guard let sessionID else { return nil }
        return model.cloudSessions.first { $0.id == sessionID }
    }
    private var title: String { model.session.sessionTitle ?? summary?.displayTitle ?? "Session" }
    private var handoff: HandoffState? { sessionID.flatMap { model.handoffs[$0] } }

    var body: some View {
        VStack(spacing: 0) {
            topBar
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    VStack(alignment: .leading, spacing: 6) {
                        if editing { titleEditor } else { titleButton }
                        sessionIDRow
                    }
                    statusRow
                    if let note = connection.note {
                        Text(note)
                            .font(Theme.sans(12))
                            .foregroundStyle(Theme.textSecondary)
                    }
                    factsCard
                    handoffSection
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                .padding(.bottom, 24)
            }
        }
        .background(Theme.background.ignoresSafeArea())
    }

    // MARK: Top bar

    private var topBar: some View {
        ZStack {
            Text("Session")
                .modifier(Theme.cardTitle)
                .foregroundStyle(Theme.textPrimary)
                .accessibilityAddTraits(.isHeader)
            HStack {
                Button { dismiss() } label: {
                    Image(systemName: "xmark")
                        .font(Theme.icon(15, weight: .semibold))
                        .foregroundStyle(Theme.textSecondary)
                        .frame(width: 36, height: 36)
                        .overlay { Circle().stroke(Theme.border, lineWidth: 1) }
                        .frame(width: 44, height: 44)
                        .contentShape(Circle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Close")
                Spacer(minLength: 8)
            }
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
    }

    // MARK: Title and rename

    private var titleButton: some View {
        Button(action: startEditing) {
            HStack(spacing: 8) {
                Text(title)
                    .font(Theme.sans(20, weight: .semibold))
                    .tracking(-0.4)
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(2)
                    .multilineTextAlignment(.leading)
                Image(systemName: "pencil")
                    .font(Theme.icon(12, weight: .semibold))
                    .foregroundStyle(Theme.textSecondary)
                    .frame(width: 26, height: 26)
                    .background(Theme.surfaceElevated, in: Circle())
            }
            .frame(minHeight: 44, alignment: .leading)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(title)
        .accessibilityHint("Renames this session")
        .accessibilityIdentifier("session_details_title")
    }

    private var titleEditor: some View {
        VStack(alignment: .leading, spacing: 8) {
            TextField("Session title", text: $titleDraft)
                .font(Theme.sans(17, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .focused($titleFocused)
                .submitLabel(.done)
                .onSubmit(saveTitle)
                .onAppear { titleFocused = true }
                .padding(.horizontal, 12)
                .frame(minHeight: 44)
                .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                        .stroke(Theme.accent, lineWidth: 1)
                }
                .accessibilityIdentifier("session_details_title_field")
            HStack(spacing: 8) {
                Text("Leave empty to reset")
                    .font(Theme.sans(11))
                    .foregroundStyle(Theme.textTertiary)
                Spacer(minLength: 8)
                Button("Cancel") { editing = false }
                    .font(Theme.sans(13))
                    .foregroundStyle(Theme.textSecondary)
                    .frame(minHeight: 44)
                Button("Save", action: saveTitle)
                    .font(Theme.sans(13, weight: .semibold))
                    .foregroundStyle(.white)
                    .padding(.horizontal, 16)
                    .padding(.vertical, 7)
                    .background(Theme.accent, in: Capsule())
                    .frame(minHeight: 44)
            }
            .buttonStyle(.plain)
        }
    }

    private func startEditing() {
        titleDraft = model.session.sessionTitle ?? ""
        editing = true
    }

    private func saveTitle() {
        model.renameSession(titleDraft)
        editing = false
    }

    private var sessionIDRow: some View {
        HStack(spacing: 8) {
            Text(sessionID ?? "No session")
                .font(Theme.mono(11))
                .foregroundStyle(Theme.textTertiary)
                .lineLimit(1)
                .truncationMode(.middle)
            if let sessionID {
                Button {
                    UIPasteboard.general.string = sessionID
                    copiedID = true
                } label: {
                    Text(copiedID ? "Copied" : "Copy")
                        .font(Theme.sans(11, weight: .medium))
                        .foregroundStyle(Theme.accent)
                        .frame(minHeight: 32)
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Copy session ID")
            }
        }
    }

    // MARK: Activity and connection

    private var isWorking: Bool {
        model.session.isProcessing || (model.session.transcript.last?.isStreaming ?? false)
    }

    private var activityText: String {
        guard isWorking else { return "Idle" }
        let phase = model.session.turnPhase
            ?? ((model.session.transcript.last?.isStreaming ?? false) ? "streaming" : nil)
        return phase.map { "Working · \($0)" } ?? "Working"
    }

    /// Both chips stay on one line: the phase text truncates, the timer and connection never shrink.
    private var statusRow: some View {
        HStack(spacing: 6) {
            HStack(spacing: 6) {
                LiveDot(active: isWorking)
                Text(activityText)
                    .lineLimit(1)
                    .truncationMode(.tail)
                if isWorking, let startedAt = model.session.turnStartedAt {
                    TimelineView(.periodic(from: .now, by: 1)) { context in
                        Text(TranscriptTurnGrouper.formatElapsed(as: context.date.timeIntervalSince(startedAt)))
                            .font(Theme.mono(11))
                            .monospacedDigit()
                            .foregroundStyle(Theme.textSecondary)
                    }
                    .fixedSize()
                }
            }
            .modifier(StatusChip(
                tint: isWorking ? Theme.accent : Theme.textPrimary,
                fill: isWorking ? Theme.accentTint : Theme.surface,
                stroke: isWorking ? Theme.accent.opacity(0.35) : Theme.border
            ))
            .accessibilityElement(children: .combine)
            HStack(spacing: 6) {
                Circle().fill(connection.color).frame(width: 7, height: 7)
                Text(connection.label).lineLimit(1)
            }
            .modifier(StatusChip(tint: connection.textColor, fill: Theme.surface, stroke: Theme.border))
            .fixedSize()
            .accessibilityElement(children: .combine)
            Spacer(minLength: 0)
        }
    }

    private var connection: (label: String, color: Color, textColor: Color, note: String?) {
        switch model.session.phase {
        case .connected:
            ("Connected", Theme.success, Theme.textPrimary, nil)
        case .connecting:
            ("Connecting", Theme.warning, Theme.textPrimary, nil)
        case .reconnecting:
            ("Reconnecting", Theme.warning, Theme.textPrimary, nil)
        case .elsewhere:
            ("Elsewhere", Theme.warning, Theme.warning, "Open on another device. Sending a message takes it over.")
        case .failed(let reason):
            ("Offline", Theme.error, Theme.error, reason)
        case .unauthorized:
            ("Signed out", Theme.error, Theme.error, "Sign in again to continue.")
        case .disconnected:
            summary?.alive == false
                ? ("Standby", Theme.warning, Theme.warning, "Session is closed. Sending a message reconnects it.")
                : ("Offline", Theme.error, Theme.error, nil)
        }
    }

    // MARK: Facts

    private var factsCard: some View {
        let modelID = model.session.modelName ?? summary?.model ?? ""
        let rows: [(String, String, Bool)] = [
            ("Model", modelID.isEmpty ? "" : ModelDisplayName.short(modelID), false),
            ("Provider", model.session.providerName ?? summary?.provider ?? "", false),
            ("Effort", model.session.reasoningEffort ?? summary?.reasoningEffort ?? "", false),
            ("Directory", sessionID.map { model.workingDirectory(for: $0) } ?? "", true),
            ("Last active", lastActive, false),
        ].filter { !$0.1.isEmpty }
        return VStack(spacing: 0) {
            ForEach(Array(rows.enumerated()), id: \.offset) { index, row in
                if index > 0 { Rectangle().fill(Theme.borderSoft).frame(height: 1) }
                HStack(spacing: 12) {
                    Text(row.0)
                        .font(Theme.sans(13))
                        .foregroundStyle(Theme.textSecondary)
                    Spacer(minLength: 8)
                    Text(row.1)
                        .font(row.2 ? Theme.mono(12) : Theme.sans(13))
                        .foregroundStyle(Theme.textPrimary)
                        .lineLimit(1)
                        .truncationMode(.head)
                }
                .padding(.horizontal, 12)
                .frame(minHeight: 40)
                .accessibilityElement(children: .combine)
            }
        }
        .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous)
                .stroke(Theme.border, lineWidth: 1)
        }
    }

    private var lastActive: String {
        if isWorking { return "Now" }
        guard let stamp = summary?.lastActiveAt, stamp > 0 else { return "" }
        let date = Date(timeIntervalSince1970: Double(stamp) / (stamp < 1_000_000_000_000 ? 1 : 1_000))
        return Self.relative.localizedString(for: date, relativeTo: Date())
    }

    private static let relative: RelativeDateTimeFormatter = {
        let formatter = RelativeDateTimeFormatter()
        formatter.unitsStyle = .full
        return formatter
    }()

    // MARK: Discord handoff

    @ViewBuilder
    private var handoffSection: some View {
        switch handoff {
        case .handedOff(let threadURL, let threadName, let place, let at):
            threadCard(url: threadURL, name: threadName, place: place, at: at)
        case .failed(let message):
            handoffButton
            VStack(alignment: .leading, spacing: 4) {
                Text("Handoff failed")
                    .font(Theme.sans(13, weight: .semibold))
                Text(message)
                    .font(Theme.sans(12))
                    .textSelection(.enabled)
            }
            .foregroundStyle(Theme.error)
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.error.opacity(0.08), in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                    .stroke(Theme.error.opacity(0.3), lineWidth: 1)
            }
        case .sending, nil:
            handoffButton
        }
    }

    private var handoffButton: some View {
        let sending = handoff == .sending
        return Button {
            Task { await model.handOffSession() }
        } label: {
            HStack(spacing: 10) {
                Image(systemName: "arrow.up.forward.app.fill")
                    .font(Theme.icon(13, weight: .semibold))
                    .foregroundStyle(.white)
                    .frame(width: 26, height: 26)
                    .background(Self.discord, in: RoundedRectangle(cornerRadius: 7, style: .continuous))
                Text(sending ? "Handing off…" : "Hand off to Discord")
                    .font(Theme.sans(15, weight: .medium))
                    .foregroundStyle(Theme.textPrimary)
                Spacer(minLength: 8)
                if sending { ProgressView() }
            }
            .padding(.horizontal, 12)
            .frame(minHeight: 48)
            .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                    .stroke(Theme.border, lineWidth: 1)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(sending || sessionID == nil)
        .accessibilityIdentifier("session_details_handoff")
    }

    private func threadCard(url: URL?, name: String, place: String?, at: Date) -> some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 12) {
                Image(systemName: "bubble.left.and.bubble.right.fill")
                    .font(Theme.icon(16, weight: .semibold))
                    .foregroundStyle(.white)
                    .frame(width: 40, height: 40)
                    .background(Self.discord, in: RoundedRectangle(cornerRadius: 11, style: .continuous))
                VStack(alignment: .leading, spacing: 2) {
                    TimelineView(.everyMinute) { context in
                        HStack(spacing: 5) {
                            Circle().fill(Theme.success).frame(width: 6, height: 6)
                            Text("Handed off · \(Self.relative.localizedString(for: at, relativeTo: context.date))")
                        }
                        .font(Theme.sans(11, weight: .medium))
                        .foregroundStyle(Theme.success)
                    }
                    Text("# \(name)")
                        .font(Theme.sans(15, weight: .semibold))
                        .foregroundStyle(Theme.textPrimary)
                        .lineLimit(1)
                    Text(place ?? "Discord thread")
                        .lineLimit(1)
                        .font(Theme.sans(12))
                        .foregroundStyle(Theme.textSecondary)
                }
                Spacer(minLength: 0)
            }
            .accessibilityElement(children: .combine)
            if let url {
                HStack(spacing: 8) {
                    Button { openURL(url) } label: {
                        Text("Open in Discord")
                            .font(Theme.sans(14, weight: .semibold))
                            .foregroundStyle(.white)
                            .frame(maxWidth: .infinity, minHeight: 44)
                            .background(Self.discord, in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
                    }
                    .buttonStyle(.plain)
                    .accessibilityIdentifier("session_details_open_discord")
                    Button {
                        UIPasteboard.general.url = url
                        copiedLink = true
                    } label: {
                        Image(systemName: copiedLink ? "checkmark" : "doc.on.doc")
                            .font(Theme.icon(14, weight: .semibold))
                            .foregroundStyle(Theme.textSecondary)
                            .frame(width: 44, height: 44)
                            .overlay {
                                RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                                    .stroke(Self.discord.opacity(0.45), lineWidth: 1)
                            }
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel(copiedLink ? "Link copied" : "Copy thread link")
                }
            }
        }
        .padding(12)
        .background(
            LinearGradient(
                colors: [Self.discord.opacity(0.22), Self.discord.opacity(0.06)],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            ),
            in: RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous)
        )
        .background(Theme.surface, in: RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous)
                .stroke(Self.discord.opacity(0.45), lineWidth: 1)
        }
    }
}

/// Pill chip for the status row: 1px stroke, capsule, 11pt medium text.
private struct StatusChip: ViewModifier {
    let tint: Color
    let fill: Color
    let stroke: Color

    func body(content: Content) -> some View {
        content
            .font(Theme.sans(12, weight: .medium))
            .foregroundStyle(tint)
            .padding(.horizontal, 9)
            .padding(.vertical, 6)
            .background(fill, in: Capsule())
            .overlay { Capsule().stroke(stroke, lineWidth: 1) }
    }
}
