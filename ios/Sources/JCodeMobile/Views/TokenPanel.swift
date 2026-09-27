import JCodeKit
import SwiftUI

struct TokenPanel: View {
    let response: CloudTokensResponse?
    @State private var selectedDay: String?

    private var points: [CloudTokenSeriesPoint] { Array(response?.series.suffix(7) ?? []) }
    private var selectedPoint: CloudTokenSeriesPoint? {
        points.first { $0.day == (selectedDay ?? points.last?.day) }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            PanelHeading(title: "Token telemetry", detail: "Last 7 days")
            if let totals = response?.totals {
                HStack(spacing: 10) {
                    MetricTile(title: "INPUT + OUTPUT", value: compact(totals.inputPlusOutput))
                    MetricTile(title: "CACHE HIT", value: String(format: "%.1f%%", totals.cacheHitPercent))
                }
                TokenBars(points: points, selectedDay: selectedDay ?? points.last?.day) {
                    selectedDay = $0
                }
                if let selectedPoint { DailyTokenDetailCard(point: selectedPoint) }
            } else {
                EmptyPanel(message: "Token telemetry is not available yet.")
            }
        }
        .padding(16)
        .background(Theme.surfaceElevated.opacity(0.55))
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large))
        .onAppear { selectedDay = selectedDay ?? points.last?.day }
        .onChange(of: points.map(\.day)) {
            if !points.contains(where: { $0.day == selectedDay }) {
                selectedDay = points.last?.day
            }
        }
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
                Button { onSelectDay(point.day) } label: {
                    VStack(spacing: 6) {
                        GeometryReader { proxy in
                            VStack {
                                Spacer(minLength: 0)
                                RoundedRectangle(cornerRadius: Theme.Radius.small)
                                    .fill(AnyShapeStyle(point.day == selectedDay ? Theme.accent : Theme.graphBlue))
                                    .frame(height: max(4, proxy.size.height * Double(point.inputPlusOutput) / maximum))
                                    .overlay {
                                        RoundedRectangle(cornerRadius: Theme.Radius.small)
                                            .stroke(point.day == selectedDay ? Theme.accent : .clear, lineWidth: 2)
                                    }
                            }
                        }
                        .frame(height: 76)
                        Text(String(point.day.suffix(2)))
                            .font(Theme.mono(9))
                            .foregroundStyle(point.day == selectedDay ? Theme.accent : Theme.textTertiary)
                    }
                    .padding(4)
                    .contentShape(RoundedRectangle(cornerRadius: Theme.Radius.small))
                }
                .buttonStyle(.plain)
                .frame(maxWidth: .infinity)
                .accessibilityIdentifier("token_day_\(point.day)")
                .accessibilityLabel("\(point.day), \(point.inputPlusOutput) tokens")
                .accessibilityHint("Shows detailed token usage for \(point.day)")
            }
        }
        .padding(.top, 4)
    }
}
