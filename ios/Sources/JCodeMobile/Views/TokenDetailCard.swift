import JCodeKit
import SwiftUI

struct DailyTokenDetailCard: View {
    let point: CloudTokenSeriesPoint
    private let columns = [GridItem(.flexible()), GridItem(.flexible())]

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text(point.day).font(.subheadline.weight(.semibold)).foregroundStyle(Theme.textPrimary)
                Spacer()
                Text("\(point.turns) turns").font(Theme.mono(10)).foregroundStyle(Theme.textTertiary)
            }
            HStack(alignment: .firstTextBaseline, spacing: 8) {
                Text(point.inputPlusOutput.formatted())
                    .font(Theme.sans(22, weight: .semibold))
                    .foregroundStyle(Theme.accent)
                Text("\(compact(point.inputPlusOutput)) tokens processed")
                    .font(.caption)
                    .foregroundStyle(Theme.textSecondary)
            }
            LazyVGrid(columns: columns, alignment: .leading, spacing: 10) {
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
                    Text("BY PROVIDER")
                        .font(Theme.mono(9, weight: .semibold))
                        .tracking(0.8)
                        .foregroundStyle(Theme.textTertiary)
                    ForEach(point.byProvider) { provider in
                        HStack {
                            Text(provider.label).font(.caption.weight(.medium)).foregroundStyle(Theme.textPrimary)
                            Spacer()
                            Text("\((provider.input + provider.output).formatted()) · \(provider.turns) turns")
                                .font(Theme.mono(9))
                                .foregroundStyle(Theme.textSecondary)
                        }
                    }
                }
            }
        }
        .padding(12)
        .background(Theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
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
            Text(title).font(Theme.mono(8, weight: .medium)).foregroundStyle(Theme.textTertiary)
            Text(value).font(Theme.mono(12, weight: .semibold)).foregroundStyle(Theme.textPrimary)
            if let detail {
                Text(detail).font(Theme.mono(8)).foregroundStyle(Theme.textSecondary)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(Theme.surfaceElevated.opacity(0.7))
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small))
    }
}
