import JCodeKit
import SwiftUI

/// Connection pill: capsule, 1px `border`, live dot + 11pt label. Keeps the `connection_status` identifier.
struct StatusPill: View {
    let phase: ConnectionPhase
    var isProcessing = false
    var serverPhase: String? = nil
    var turnStartedAt: Date? = nil

    var body: some View {
        HStack(spacing: 6) {
            indicator
            Text(label)
                .font(Theme.sans(11))
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
            if isProcessing, let turnStartedAt {
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    Text(TranscriptTurnGrouper.formatElapsed(as: context.date.timeIntervalSince(turnStartedAt)))
                        .font(Theme.mono(10))
                        .monospacedDigit()
                        .foregroundStyle(Theme.textTertiary)
                }
            }
        }
        .padding(.horizontal, 10)
        .frame(height: 28)
        .overlay { Capsule().stroke(Theme.border, lineWidth: 1) }
        .accessibilityElement(children: .ignore)
        .accessibilityIdentifier("connection_status")
        .accessibilityLabel("Connection")
        .accessibilityValue(label)
    }

    @ViewBuilder
    private var indicator: some View {
        if isLive {
            LiveDot(active: true)
        } else {
            Circle().fill(color).frame(width: 8, height: 8)
        }
    }

    private var isLive: Bool { if case .connected = phase { true } else { false } }
    private var color: Color {
        return switch phase {
        case .connected: Theme.accent
        case .connecting, .reconnecting: Theme.warning
        case .disconnected, .failed: Theme.error
        }
    }
    private var label: String {
        if isProcessing {
            let phase = serverPhase?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            return phase.isEmpty ? "Working" : "Working · \(phase)"
        }
        return switch phase {
        case .connected: "live"
        case .connecting: "connecting"
        case .reconnecting(let attempt): "retry \(attempt)"
        case .disconnected: "offline"
        case .failed: "failed"
        }
    }
}

struct ErrorBanner: View {
    let message: String
    let dismiss: () -> Void

    var body: some View {
        BannerStrip(icon: "exclamationmark.triangle.fill", tint: Theme.error, message: message) {
            DismissButton(label: "Dismiss error", hint: "Hides this error message", action: dismiss)
        }
        .padding(.horizontal, 16)
    }
}

struct NoticeStack: View {
    let notices: [Notice]
    let onDismiss: (UUID) -> Void

    var body: some View {
        VStack(spacing: 6) {
            ForEach(notices) { notice in
                BannerStrip(icon: icon(notice), tint: tint(notice), message: notice.message) {
                    DismissButton(label: "Dismiss notice", hint: "Hides this notice") {
                        onDismiss(notice.id)
                    }
                }
                .transition(.opacity)
            }
        }
        .padding(.horizontal, 16)
    }

    private func icon(_ notice: Notice) -> String {
        switch notice.kind {
        case .info: "info.circle.fill"
        case .notification: "bell.fill"
        case .compaction: "arrow.down.right.and.arrow.up.left"
        }
    }
    private func tint(_ notice: Notice) -> Color {
        switch notice.kind {
        case .info: Theme.textSecondary
        case .notification: Theme.accent
        case .compaction: Theme.warning
        }
    }
}
