import JCodeKit
import SwiftUI

struct UsagePanel: View {
    let response: CloudUsageResponse?

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            PanelHeading(title: "Provider usage", detail: "Remaining quota")
            if let providers = response?.providers, !providers.isEmpty {
                ScrollView(.vertical, showsIndicators: true) {
                    VStack(spacing: 10) {
                        ForEach(providers) { provider in UsageProviderCard(provider: provider) }
                    }
                }
                .frame(maxHeight: 240)
            } else {
                EmptyPanel(message: "Usage data is not available yet.")
            }
        }
        .padding(16)
        .background(Theme.surfaceElevated.opacity(0.55))
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large))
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
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text(provider.name).font(.subheadline.weight(.semibold)).foregroundStyle(Theme.textPrimary)
                    if !provider.providerName.isEmpty {
                        Text(provider.providerName).font(Theme.mono(9)).foregroundStyle(Theme.textTertiary)
                    }
                }
                Spacer()
                Text(provider.kind.uppercased()).font(Theme.mono(9)).foregroundStyle(Theme.textTertiary)
            }
            ForEach(Array(provider.windows.enumerated()), id: \.offset) { _, window in
                let remaining = window.remainingPercent
                HStack(spacing: 10) {
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(window.label).font(.caption).foregroundStyle(Theme.textSecondary)
                            Spacer()
                            Text("\(Int(remaining.rounded()))% remaining")
                                .font(Theme.mono(11, weight: .semibold))
                                .foregroundStyle(quotaTint(remaining))
                        }
                        ProgressView(value: min(max(remaining / 100, 0), 1))
                            .tint(quotaTint(remaining))
                    }
                    if let reset = window.resetIn, !reset.isEmpty {
                        Text(reset).font(Theme.mono(9)).foregroundStyle(Theme.textTertiary)
                    }
                }
            }
            if provider.windows.isEmpty {
                if extraRows.isEmpty {
                    Text("No usage details available.").font(.caption).foregroundStyle(Theme.textTertiary)
                } else {
                    ForEach(Array(extraRows.enumerated()), id: \.offset) { _, row in
                        HStack {
                            Text(row.first ?? "").foregroundStyle(Theme.textSecondary)
                            Spacer()
                            Text(row.dropFirst().joined(separator: " ")).foregroundStyle(Theme.textPrimary)
                        }
                        .font(.caption)
                    }
                }
            }
            if let lastUsed = provider.lastUsed, !lastUsed.isEmpty {
                Text("Last used · \(lastUsed)")
                    .font(Theme.mono(9))
                    .foregroundStyle(Theme.textTertiary)
            }
        }
        .padding(12)
        .background(Theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
    }

    private func quotaTint(_ remaining: Double) -> Color {
        remaining <= 10 ? Theme.error : (remaining <= 30 ? Theme.warning : Theme.accent)
    }
}
