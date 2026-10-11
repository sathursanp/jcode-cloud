import JCodeKit
import SwiftUI

/// Detail for the selected day, for the provider in view. Shown inside a `NestedCard`.
/// Totals are input + output. Cache hit is cache_read / input and never enters a total.
struct DailyTokenDetailCard: View {
    let day: TokenDay
    private let columns = Array(repeating: GridItem(.flexible(), spacing: 8), count: 3)

    private var cacheHitPercent: Double {
        day.input > 0 ? Double(day.cacheRead) / Double(day.input) * 100 : 0
    }

    var body: some View {
        NestedCard {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Text(TokenDayFormat.shortDate(day.day))
                        .font(Theme.sans(15, weight: .semibold))
                        .foregroundStyle(Theme.textPrimary)
                    Spacer()
                    Text("\(day.turns.formatted()) turns")
                        .font(Theme.mono(11))
                        .foregroundStyle(Theme.textTertiary)
                        .monospacedDigit()
                }
                LazyVGrid(columns: columns, alignment: .leading, spacing: 8) {
                    TokenDetailMetric(title: "INPUT", value: UsageWidgetModel.compact(day.input))
                    TokenDetailMetric(title: "OUTPUT", value: UsageWidgetModel.compact(day.output))
                    TokenDetailMetric(title: "CACHE HIT", value: String(format: "%.0f%%", cacheHitPercent))
                }
            }
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("daily_token_detail_card")
    }
}

private struct TokenDetailMetric: View {
    let title: String
    let value: String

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
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(
            Theme.background,
            in: RoundedRectangle(cornerRadius: Theme.Radius.small, style: .continuous)
        )
    }
}
