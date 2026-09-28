import JCodeKit
import SwiftUI

struct StatusPill: View {
    let phase: ConnectionPhase
    var isProcessing = false
    var serverPhase: String? = nil
    var turnStartedAt: Date? = nil
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var pulse = false

    var body: some View {
        HStack(spacing: 6) {
            ZStack {
                if isLive && !reduceMotion {
                    Circle().fill(color.opacity(0.35))
                        .frame(width: 14, height: 14)
                        .scaleEffect(pulse ? 1.35 : 0.8)
                        .opacity(pulse ? 0 : 1)
                        .animation(.easeOut(duration: 1.6).repeatForever(autoreverses: false), value: pulse)
                }
                Circle().fill(color).frame(width: 7, height: 7)
            }
            .frame(width: 14, height: 14)
            .accessibilityHidden(true)
            Text(label)
                .font(Theme.mono(11, weight: .medium))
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
        .padding(.leading, 8)
        .padding(.trailing, 12)
        .padding(.vertical, 6)
        .background(Theme.surface)
        .clipShape(Capsule())
        .overlay { Capsule().stroke(isLive ? color.opacity(0.35) : Theme.border, lineWidth: 1) }
        .onAppear { pulse = true }
        .accessibilityElement(children: .ignore)
        .accessibilityIdentifier("connection_status")
        .accessibilityLabel("Connection")
        .accessibilityValue(label)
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
