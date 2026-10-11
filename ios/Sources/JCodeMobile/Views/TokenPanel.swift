import JCodeKit
import SwiftUI

struct TokenPanel: View {
    let response: CloudTokensResponse?
    @State private var selectedDay: String?

    private var points: [CloudTokenSeriesPoint] { Array(response?.series.suffix(7) ?? []) }
    private var todayPoint: CloudTokenSeriesPoint? { points.last }
    private var selectedPoint: CloudTokenSeriesPoint? {
        points.first { $0.day == (selectedDay ?? points.last?.day) }
    }

    var body: some View {
        PanelCard {
            VStack(alignment: .leading, spacing: 14) {
                DashboardSectionHeading(title: "Token flow") {
                    Eyebrow("Last 7 days")
                }
                if let totals = response?.totals {
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text(compact(totals.inputPlusOutput))
                            .modifier(Theme.tileTitle)
                            .foregroundStyle(Theme.textPrimary)
                            .monospacedDigit()
                        Text("input + output")
                            .font(Theme.sans(13))
                            .foregroundStyle(Theme.textSecondary)
                    }
                    TokenBars(points: points, selectedDay: selectedDay ?? points.last?.day) {
                        selectedDay = $0
                    }
                    if let today = todayPoint {
                        todayReadout(today)
                    }
                    if let selectedPoint { DailyTokenDetailCard(point: selectedPoint) }
                } else {
                    EmptyPanel(message: "Token telemetry is not available yet.")
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .onAppear { selectedDay = selectedDay ?? points.last?.day }
        .onChange(of: points.map(\.day)) {
            if !points.contains(where: { $0.day == selectedDay }) {
                selectedDay = points.last?.day
            }
        }
    }

    /// Today / Output / Cache hit readout. Token figures are input + output; cache_read is never added.
    private func todayReadout(_ today: CloudTokenSeriesPoint) -> some View {
        NestedCard {
            HStack(alignment: .top, spacing: 8) {
                readoutMetric("TODAY", compact(today.inputPlusOutput))
                readoutMetric("OUTPUT", compact(today.output))
                readoutMetric("CACHE HIT", String(format: "%.0f%%", today.cacheHitPercent))
            }
        }
        .accessibilityElement(children: .combine)
    }

    private func readoutMetric(_ title: String, _ value: String) -> some View {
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
    }

    private func compact<T: BinaryInteger>(_ value: T) -> String {
        let count = Double(value)
        if count >= 1_000_000 { return String(format: "%.1fM", count / 1_000_000) }
        if count >= 1_000 { return String(format: "%.1fK", count / 1_000) }
        return String(describing: value)
    }
}

struct TokenBars: View {
    let points: [CloudTokenSeriesPoint]
    let selectedDay: String?
    let onSelectDay: (String) -> Void

    private var maximum: Double { max(points.map { Double($0.inputPlusOutput) }.max() ?? 1, 1) }

    var body: some View {
        HStack(alignment: .bottom, spacing: 8) {
            ForEach(points) { point in
                let isSelected = point.day == selectedDay
                Button { onSelectDay(point.day) } label: {
                    VStack(spacing: 6) {
                        VStack {
                            Spacer(minLength: 0)
                            RoundedRectangle(cornerRadius: Theme.Radius.small, style: .continuous)
                                .fill(isSelected ? Theme.accent : Theme.border)
                                .frame(height: barHeight(point))
                        }
                        .frame(height: 112)
                        Text(weekdayInitial(point.day))
                            .font(Theme.sans(11))
                            .foregroundStyle(isSelected ? Theme.textPrimary : Theme.textTertiary)
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 4)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .frame(maxWidth: .infinity, minHeight: 44)
                .accessibilityIdentifier("token_day_\(point.day)")
                .accessibilityLabel("\(point.day), \(point.inputPlusOutput) tokens")
                .accessibilityHint("Shows detailed token usage for \(point.day)")
                .accessibilityAddTraits(isSelected ? .isSelected : [])
            }
        }
        .frame(height: 140, alignment: .bottom)
        .padding(.top, 4)
    }

    /// Fixed-geometry bar height. No GeometryReader, so the Button's hit area is a plain layout frame.
    private func barHeight(_ point: CloudTokenSeriesPoint) -> CGFloat {
        CGFloat(max(4, 112 * Double(point.inputPlusOutput) / maximum))
    }

    /// Narrow weekday letter (M, T, W...) for a `yyyy-MM-dd` day key. Falls back to the day-of-month.
    private func weekdayInitial(_ day: String) -> String {
        let parser = DateFormatter()
        parser.locale = Locale(identifier: "en_US_POSIX")
        parser.timeZone = TimeZone(identifier: "UTC")
        parser.dateFormat = "yyyy-MM-dd"
        guard let date = parser.date(from: day) else { return String(day.suffix(2)) }
        let weekday = DateFormatter()
        weekday.locale = Locale(identifier: "en_US_POSIX")
        weekday.timeZone = TimeZone(identifier: "UTC")
        weekday.dateFormat = "EEEEE"
        return weekday.string(from: date)
    }
}
