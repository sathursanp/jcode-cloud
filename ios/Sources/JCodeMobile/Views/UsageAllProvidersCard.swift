import JCodeKit
import SwiftUI

/// The first page of the pager: every provider in one card. Rows show the 5-hour bar when there is one,
/// else the plan text.
struct AllProvidersCard: View {
    let providers: [CloudUsageProvider]

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 10) {
                ProviderGlyph(name: nil)
                Text("All providers")
                    .font(Theme.sans(15, weight: .semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                Spacer(minLength: 8)
                Text("5h left")
                    .font(Theme.sans(11))
                    .foregroundStyle(Theme.textSecondary)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .overlay { Capsule().stroke(Theme.border, lineWidth: 1) }
            }
            VStack(alignment: .leading, spacing: 8) {
                ForEach(providers) { provider in
                    AllProvidersRow(provider: provider)
                }
            }
            Spacer(minLength: 0)
        }
        .modifier(UsageCardChrome())
    }
}

private struct AllProvidersRow: View {
    let provider: CloudUsageProvider

    var body: some View {
        HStack(spacing: 8) {
            ProviderGlyph(name: provider.name, size: 16)
            Text(provider.name)
                .font(Theme.sans(12))
                .foregroundStyle(Theme.textPrimary)
                .lineLimit(1)
                .frame(width: 62, alignment: .leading)
            if let fiveHour = UsageWidgetModel.window(.fiveHour, in: provider) {
                let remaining = min(max(fiveHour.remainingPercent, 0), 100)
                GeometryReader { proxy in
                    ZStack(alignment: .leading) {
                        Capsule().fill(Theme.border)
                        Capsule()
                            .fill(remaining <= 10 ? Theme.error : (remaining <= 30 ? Theme.warning : Theme.accent))
                            .frame(width: proxy.size.width * remaining / 100)
                    }
                }
                .frame(height: 6)
                Text("\(Int(remaining.rounded()))%")
                    .font(Theme.mono(12))
                    .foregroundStyle(Theme.textSecondary)
                    .monospacedDigit()
            } else {
                Text(UsagePlan.badge(provider) ?? "")
                    .font(Theme.sans(12))
                    .foregroundStyle(Theme.textTertiary)
                    .lineLimit(1)
                Spacer(minLength: 0)
            }
        }
        .accessibilityElement(children: .combine)
    }
}
