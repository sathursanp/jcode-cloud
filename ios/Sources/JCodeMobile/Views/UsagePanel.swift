import JCodeKit
import SwiftUI

struct UsagePanel: View {
    let response: CloudUsageResponse?

    var body: some View {
        PanelCard {
            VStack(alignment: .leading, spacing: 14) {
                DashboardSectionHeading(title: "Usage") {
                    Eyebrow("REMAINING QUOTA")
                }
                if let providers = response?.providers, !providers.isEmpty {
                    ForEach(providers) { provider in
                        UsageProviderCard(provider: provider)
                    }
                } else {
                    EmptyPanel(message: "Usage data is not available yet.")
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .contain)
    }
}

private struct UsageProviderCard: View {
    let provider: CloudUsageProvider

    private var extraRows: [[String]] {
        provider.extraInfo.filter {
            $0.first?.caseInsensitiveCompare("Last used") != .orderedSame
        }
    }

    var body: some View {
        NestedCard {
            VStack(alignment: .leading, spacing: 12) {
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text(provider.name)
                        .modifier(Theme.cardTitle)
                        .foregroundStyle(Theme.textPrimary)
                    Spacer(minLength: 8)
                    if let plan = planBadge {
                        Text(plan)
                            .font(Theme.sans(11))
                            .foregroundStyle(Theme.textSecondary)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .overlay { Capsule().stroke(Theme.border, lineWidth: 1) }
                    }
                }
                ForEach(Array(provider.windows.enumerated()), id: \.offset) { _, window in
                    windowRow(window)
                }
                if provider.windows.isEmpty {
                    if extraRows.isEmpty {
                        Text("No usage details available.")
                            .font(.caption)
                            .foregroundStyle(Theme.textTertiary)
                    } else {
                        ForEach(Array(extraRows.enumerated()), id: \.offset) { _, row in
                            HStack {
                                Text(row.first ?? "").foregroundStyle(Theme.textSecondary)
                                Spacer()
                                Text(row.dropFirst().joined(separator: " "))
                                    .foregroundStyle(Theme.textPrimary)
                                    .monospacedDigit()
                            }
                            .font(Theme.sans(13))
                        }
                    }
                }
                if let lastUsed = provider.lastUsed, !lastUsed.isEmpty {
                    Text("Last used · \(lastUsed)")
                        .font(Theme.sans(13))
                        .foregroundStyle(Theme.textSecondary)
                }
            }
        }
    }

    /// Plan from the provider's "Plan" extra-info row when present, else the short provider kind.
    /// Never the account label (it can carry an email).
    private var planBadge: String? {
        let plan = provider.extraInfo.first { $0.first?.caseInsensitiveCompare("Plan") == .orderedSame }
            .map { $0.dropFirst().joined(separator: " ") }
        let text = (plan?.isEmpty == false ? plan! : provider.kind).trimmingCharacters(in: .whitespaces)
        return text.isEmpty ? nil : text.lowercased()
    }

    /// Accent fill by default. Low quota switches to the warning or error tokens so it still stands out.
    private func fillTint(_ remaining: Double) -> Color {
        remaining <= 10 ? Theme.error : (remaining <= 30 ? Theme.warning : Theme.accent)
    }

    private func windowRow(_ window: CloudUsageWindow) -> some View {
        let remaining = min(max(window.remainingPercent, 0), 100)
        let fraction = remaining / 100
        return VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text(window.label)
                    .font(Theme.sans(13))
                    .foregroundStyle(Theme.textSecondary)
                Spacer(minLength: 8)
                Text("\(Int(remaining.rounded()))% remaining")
                    .font(Theme.sans(13))
                    .foregroundStyle(Theme.textPrimary)
                    .monospacedDigit()
            }
            GeometryReader { proxy in
                ZStack(alignment: .leading) {
                    Capsule().fill(Theme.border)
                    Capsule()
                        .fill(fillTint(remaining))
                        .frame(width: proxy.size.width * fraction)
                }
            }
            .frame(height: 6)
            .accessibilityElement()
            .accessibilityLabel("\(window.label) remaining")
            .accessibilityValue("\(Int(remaining.rounded())) percent")
            if let reset = window.resetIn, !reset.isEmpty {
                Text("Resets in \(reset)")
                    .font(Theme.sans(11))
                    .foregroundStyle(Theme.textTertiary)
                    .monospacedDigit()
            }
        }
    }
}
