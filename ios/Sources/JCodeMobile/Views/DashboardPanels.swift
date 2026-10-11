import JCodeKit
import SwiftUI

/// Health of the cloud API, derived from the dashboard fetch result.
enum APIState {
    case healthy, degraded, checking

    var label: String {
        switch self {
        case .healthy: "Healthy"
        case .degraded: "Degraded"
        case .checking: "Checking"
        }
    }
}

/// Magenta `GradientTile`, the only tile on the Dashboard. Carries live Gateway and API status.
/// The Gateway column keeps the `connection_status` identifier (value = lowercase phase, `live` when connected).
struct SystemStatusTile: View {
    let phase: ConnectionPhase
    let gateway: Gateway?
    let apiState: APIState

    var body: some View {
        GradientTile(tone: .magenta) {
            VStack(alignment: .leading, spacing: 16) {
                HStack(alignment: .top) {
                    Eyebrow("System status", color: Theme.textPrimary)
                    Spacer(minLength: 8)
                    Text("API")
                        .font(Theme.sans(11, weight: .semibold))
                        .tracking(0.5)
                        .foregroundStyle(Theme.textPrimary)
                        .frame(width: 40, height: 40)
                        .overlay { Circle().stroke(Theme.textPrimary.opacity(0.85), lineWidth: 2) }
                        .accessibilityHidden(true)
                }
                HStack(alignment: .top, spacing: 12) {
                    gatewayColumn
                    apiColumn
                }
            }
        }
    }

    private var gatewayColumn: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                Circle().fill(Theme.textPrimary).frame(width: 8, height: 8)
                Text("Gateway").font(Theme.sans(13)).foregroundStyle(Theme.textPrimary)
            }
            Text(gatewayValue)
                .modifier(Theme.tileTitle)
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
            Text(verbatim: gateway.map { "ws :" + String($0.port) } ?? "not paired")
                .font(Theme.mono(11))
                .foregroundStyle(Theme.textPrimary.opacity(0.9))
                .monospacedDigit()
                .lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Connection")
        .accessibilityValue(phaseLabel)
        .accessibilityIdentifier("connection_status")
    }

    private var apiColumn: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                Circle().fill(Theme.textPrimary).frame(width: 8, height: 8)
                Text("API").font(Theme.sans(13)).foregroundStyle(Theme.textPrimary)
            }
            Text(apiState.label)
                .modifier(Theme.tileTitle)
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(1)
                .minimumScaleFactor(0.7)
            Text(verbatim: gateway.map { $0.host + ":" + String($0.cloudPort) } ?? "no server")
                .font(Theme.mono(11))
                .foregroundStyle(Theme.textPrimary.opacity(0.9))
                .monospacedDigit()
                .lineLimit(1)
                .minimumScaleFactor(0.7)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }

    /// Same wording as `StatusPill` so the `connection_status` value stays `live` when connected.
    private var phaseLabel: String {
        switch phase {
        case .connected: "live"
        case .connecting: "connecting"
        case .reconnecting(let attempt): "retry \(attempt)"
        case .disconnected: "offline"
        case .failed: "failed"
        }
    }

    private var gatewayValue: String {
        switch phase {
        case .connected: "Live"
        case .connecting: "Connecting"
        case .reconnecting: "Retrying"
        case .disconnected: "Offline"
        case .failed: "Failed"
        }
    }
}

/// Section heading (20pt bold) with an optional trailing eyebrow or control.
struct DashboardSectionHeading<Trailing: View>: View {
    let title: String
    @ViewBuilder var trailing: Trailing

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 12) {
            Text(title)
                .modifier(Theme.sectionHeading)
                .foregroundStyle(Theme.textPrimary)
                .accessibilityAddTraits(.isHeader)
            Spacer(minLength: 8)
            trailing
        }
    }
}

/// Quiet empty-state line in `textTertiary`.
struct EmptyPanel: View {
    let message: String

    var body: some View {
        Text(message)
            .font(.footnote)
            .foregroundStyle(Theme.textTertiary)
            .frame(maxWidth: .infinity, alignment: .leading)
    }
}
