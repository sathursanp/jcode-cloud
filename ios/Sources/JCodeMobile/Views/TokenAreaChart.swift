import Charts
import JCodeKit
import SwiftUI

/// One plotted day: a real date for the x scale and the input + output total for y.
struct TokenChartPoint: Identifiable {
    let id: String
    let date: Date
    let value: Int
}

/// `yyyy-MM-dd` day keys, parsed and labelled in UTC to match the server's day buckets.
enum TokenDayFormat {
    private static let utc = TimeZone(identifier: "UTC") ?? .gmt

    static func parse(_ day: String) -> Date? {
        let parts = day.split(separator: "-").compactMap { Int($0) }
        guard parts.count == 3 else { return nil }
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = utc
        return calendar.date(from: DateComponents(year: parts[0], month: parts[1], day: parts[2]))
    }

    /// Narrow weekday letter (M, T, W...).
    static func weekdayInitial(_ date: Date) -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = utc
        formatter.dateFormat = "EEEEE"
        return formatter.string(from: date)
    }

    /// "Oct 5" style label for a day key.
    static func shortDate(_ day: String) -> String {
        guard let date = parse(day) else { return day }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.timeZone = utc
        formatter.dateFormat = "MMM d"
        return formatter.string(from: date)
    }

    static func points(_ days: [TokenDay]) -> [TokenChartPoint] {
        days.compactMap { day in
            parse(day.day).map { TokenChartPoint(id: day.day, date: $0, value: day.inputPlusOutput) }
        }
    }
}

/// Shared area + line marks: accent gradient fill .45 to clear, 2pt accent line, catmull-rom.
struct TokenAreaMarks: ChartContent {
    let points: [TokenChartPoint]

    var body: some ChartContent {
        ForEach(points) { point in
            AreaMark(x: .value("Day", point.date), y: .value("Tokens", point.value))
                .interpolationMethod(.catmullRom)
                .foregroundStyle(
                    LinearGradient(
                        colors: [Theme.accent.opacity(0.45), Theme.accent.opacity(0)],
                        startPoint: .top,
                        endPoint: .bottom
                    )
                )
            LineMark(x: .value("Day", point.date), y: .value("Tokens", point.value))
                .interpolationMethod(.catmullRom)
                .foregroundStyle(Theme.accent)
                .lineStyle(StrokeStyle(lineWidth: 2))
        }
    }
}

/// Token flow area chart for the visible week. Taps and drags select a day.
/// The transparent day columns sit over the chart. They are the tap targets and carry the
/// `token_day_*` identifiers, and a drag across them scrubs the selection.
struct TokenAreaChart: View {
    let days: [TokenDay]
    let selectedDay: String?
    let onSelect: (String) -> Void
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var points: [TokenChartPoint] { TokenDayFormat.points(days) }
    private var selectedPoint: TokenChartPoint? { points.first { $0.id == selectedDay } }

    /// Half a day of padding each side, so each day's point sits at the centre of its column.
    private var xDomain: ClosedRange<Date> {
        let first = points.first?.date ?? Date(timeIntervalSince1970: 0)
        let last = points.last?.date ?? first
        return first.addingTimeInterval(-43_200)...last.addingTimeInterval(43_200)
    }

    private var yMax: Double {
        max(Double(points.map(\.value).max() ?? 0) * 1.15, 1)
    }

    var body: some View {
        Chart {
            TokenAreaMarks(points: points)
            if let selectedPoint {
                RuleMark(x: .value("Selected day", selectedPoint.date))
                    .foregroundStyle(Theme.textPrimary.opacity(0.35))
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
                PointMark(x: .value("Selected day", selectedPoint.date), y: .value("Tokens", selectedPoint.value))
                    .symbol {
                        Circle()
                            .fill(Theme.background)
                            .overlay { Circle().stroke(Theme.textPrimary, lineWidth: 2) }
                            .frame(width: 10, height: 10)
                    }
            }
        }
        .chartXScale(domain: xDomain)
        .chartYScale(domain: 0...yMax)
        .chartYAxis(.hidden)
        .chartXAxis {
            AxisMarks(values: points.map(\.date)) { value in
                AxisValueLabel {
                    dayLabel(value.as(Date.self))
                }
            }
        }
        .frame(height: 110)
        .animation(reduceMotion ? nil : .smooth, value: points.map(\.value))
        .overlay { dayColumns }
    }

    private func dayLabel(_ date: Date?) -> some View {
        let selected = date != nil && date == selectedPoint?.date
        return Text(date.map(TokenDayFormat.weekdayInitial) ?? "")
            .font(Theme.sans(11))
            .foregroundStyle(selected ? Theme.textPrimary : Theme.textTertiary)
    }

    private var dayColumns: some View {
        GeometryReader { proxy in
            let width = proxy.size.width / CGFloat(max(days.count, 1))
            HStack(spacing: 0) {
                ForEach(days) { day in
                    let isSelected = day.day == selectedDay
                    Button { onSelect(day.day) } label: {
                        Color.clear
                            .frame(maxWidth: .infinity, maxHeight: .infinity)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .frame(width: width, height: proxy.size.height)
                    .contentShape(Rectangle())
                    .accessibilityIdentifier("token_day_\(day.day)")
                    .accessibilityLabel("\(day.day), \(day.inputPlusOutput) tokens")
                    .accessibilityHint("Shows detailed token usage for \(day.day)")
                    .accessibilityAddTraits(isSelected ? .isSelected : [])
                }
            }
            .contentShape(Rectangle())
            .simultaneousGesture(
                DragGesture(minimumDistance: 0).onChanged { value in
                    guard !days.isEmpty, width > 0 else { return }
                    let index = min(max(Int(value.location.x / width), 0), days.count - 1)
                    onSelect(days[index].day)
                }
            )
        }
    }
}

/// Small no-axis sparkline of one provider's recent days, for the Usage chart-mode card.
struct UsageSparkline: View {
    let days: [TokenDay]

    private var points: [TokenChartPoint] { TokenDayFormat.points(days) }
    private var yMax: Double { max(Double(points.map(\.value).max() ?? 0) * 1.15, 1) }

    var body: some View {
        Chart {
            TokenAreaMarks(points: points)
        }
        .chartXAxis(.hidden)
        .chartYAxis(.hidden)
        .chartYScale(domain: 0...yMax)
        .frame(height: 58)
        .accessibilityHidden(true)
    }
}
