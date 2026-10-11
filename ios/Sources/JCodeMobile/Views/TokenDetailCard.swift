import JCodeKit
import SwiftUI

/// Detail for the tapped day. Shown inside a `NestedCard`. Token figures are input + output.
struct DailyTokenDetailCard: View {
    let point: CloudTokenSeriesPoint
    private let columns = [GridItem(.flexible(), spacing: 8), GridItem(.flexible(), spacing: 8)]

    var body: some View {
        NestedCard {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text(point.day)
                        .font(Theme.sans(15, weight: .semibold))
                        .foregroundStyle(Theme.textPrimary)
                    Spacer()
                    Text("\(point.turns) turns")
                        .font(Theme.mono(11))
                        .foregroundStyle(Theme.textTertiary)
                        .monospacedDigit()
                }
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text(point.inputPlusOutput.formatted())
                        .modifier(Theme.tileTitle)
                        .foregroundStyle(Theme.textPrimary)
                        .monospacedDigit()
                    Text("\(compact(point.inputPlusOutput)) tokens processed")
                        .font(Theme.sans(13))
                        .foregroundStyle(Theme.textSecondary)
                }
                LazyVGrid(columns: columns, alignment: .leading, spacing: 8) {
                    TokenDetailMetric(title: "PROMPT INPUT", value: point.input.formatted())
                    TokenDetailMetric(title: "GENERATED OUTPUT", value: point.output.formatted())
                    TokenDetailMetric(
                        title: "CACHE READ",
                        value: point.cacheRead.formatted(),
                        detail: String(format: "%.1f%% cache hit", point.cacheHitPercent)
                    )
                    TokenDetailMetric(title: "UNCACHED INPUT", value: point.uncachedInput.formatted())
                }
                if !point.byProvider.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        Eyebrow("By provider")
                        ForEach(point.byProvider) { provider in
                            HStack {
                                Text(provider.label)
                                    .font(Theme.sans(13, weight: .medium))
                                    .foregroundStyle(Theme.textPrimary)
                                Spacer()
                                Text("\((provider.input + provider.output).formatted()) · \(provider.turns) turns")
                                    .font(Theme.mono(11))
                                    .foregroundStyle(Theme.textSecondary)
                                    .monospacedDigit()
                            }
                        }
                    }
                }
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("daily_token_detail_card")
    }

    private func compact(_ value: Int) -> String {
        if value >= 1_000_000 { return String(format: "%.1fM", Double(value) / 1_000_000) }
        if value >= 1_000 { return String(format: "%.1fK", Double(value) / 1_000) }
        return String(value)
    }
}

private struct TokenDetailMetric: View {
    let title: String
    let value: String
    var detail: String? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(Theme.sans(10, weight: .medium))
                .tracking(0.9)
                .foregroundStyle(Theme.textSecondary)
            Text(value)
                .font(Theme.mono(13))
                .foregroundStyle(Theme.textPrimary)
                .monospacedDigit()
                .lineLimit(1)
                .minimumScaleFactor(0.7)
            if let detail {
                Text(detail)
                    .font(Theme.mono(10))
                    .foregroundStyle(Theme.textTertiary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(
            Theme.background,
            in: RoundedRectangle(cornerRadius: Theme.Radius.small, style: .continuous)
        )
    }
}
