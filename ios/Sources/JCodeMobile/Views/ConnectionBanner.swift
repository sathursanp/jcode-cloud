import JCodeKit
import SwiftUI

/// Inline banner shown while the connection is down, with a manual retry.
///
/// The automatic reconnect loop keeps running underneath; the button just
/// short-circuits the backoff wait for impatient humans.
///
/// Brief drops do not show the banner: a non-connected phase must last
/// `ConnectionBannerDebounce.delay` seconds before it appears. Failures show
/// immediately, and the banner disappears as soon as the phase is connected.
struct ConnectionBanner: View {
    let phase: ConnectionPhase
    let onRetry: () -> Void

    /// True once the current non-connected spell has lasted long enough.
    @State private var debounceElapsed = false

    var body: some View {
        Group {
            if showsBanner {
                BannerStrip(
                    icon: "wifi.slash",
                    tint: Theme.warning,
                    message: label,
                    lineLimit: 2
                ) {
                    InlineActionButton(title: "Retry", tint: Theme.accent, action: onRetry)
                        .accessibilityLabel("Retry connection")
                        .accessibilityHint("Reconnects to the server now")
                }
                .padding(.horizontal, 16)
            }
        }
        .task(id: isDown) {
            guard isDown else {
                debounceElapsed = false
                return
            }
            let downSince = Date()
            try? await Task.sleep(nanoseconds: UInt64(ConnectionBannerDebounce.delay * 1_000_000_000))
            guard !Task.isCancelled else { return }
            debounceElapsed = ConnectionBannerDebounce.shouldShowReconnectBanner(
                since: downSince, now: Date())
        }
    }

    private var isDown: Bool {
        switch phase {
        case .connected, .elsewhere: false
        case .connecting, .disconnected, .reconnecting, .failed, .unauthorized: true
        }
    }

    private var showsBanner: Bool {
        switch phase {
        case .connected, .elsewhere: false
        case .failed, .unauthorized: true
        case .connecting, .disconnected, .reconnecting: debounceElapsed
        }
    }

    private var label: String {
        switch phase {
        case .reconnecting(let attempt):
            "Connection lost, retrying (attempt \(attempt))"
        case .failed:
            "Connection failed"
        default:
            "Offline"
        }
    }
}

/// Chip shown above the composer while soft-interrupt messages wait to be
/// injected into the running turn, with a cancel affordance.
struct QueuedInterruptChip: View {
    let count: Int
    let onCancel: () -> Void

    var body: some View {
        BannerStrip(
            icon: "clock",
            tint: Theme.accent,
            message: count == 1 ? "1 message queued" : "\(count) messages queued",
            lineLimit: 1
        ) {
            InlineActionButton(title: "Cancel", tint: Theme.error, action: onCancel)
                .accessibilityLabel("Cancel queued messages")
                .accessibilityHint("Removes messages waiting to interrupt the response")
        }
        .padding(.horizontal, 16)
    }
}

/// Text action sized for touch, used inside inline banners.
struct InlineActionButton: View {
    let title: String
    let tint: Color
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Text(title)
                .font(.footnote.weight(.semibold))
                .foregroundStyle(tint)
                .padding(.horizontal, 12)
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(PressableButtonStyle(scale: 0.96))
    }
}
