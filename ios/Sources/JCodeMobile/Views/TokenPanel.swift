import JCodeKit
import SwiftUI

/// Token flow for the provider card in view (nil = all). Shows one week at a time with a minimal
/// week stepper. Totals are input + output. cache_read is only shown as a hit rate.
struct TokenPanel: View {
    let response: CloudTokensResponse?
    let selectedProvider: String?

    @State private var weekOffset = 0
    @State private var selectedDay: String?

    private var series: [TokenDay] {
        response.map { UsageWidgetModel.series(for: selectedProvider, in: $0) } ?? []
    }
    private var maxOffset: Int { UsageWidgetModel.maxWeekOffset(series) }
    private var offset: Int { min(weekOffset, maxOffset) }
    private var week: [TokenDay] { UsageWidgetModel.week(series, offset: offset) }
    /// The selected day when it is in the visible week, else the last day of the week.
    private var activeDay: TokenDay? { week.first { $0.day == selectedDay } ?? week.last }

    var body: some View {
        PanelCard {
            VStack(alignment: .leading, spacing: 14) {
                DashboardSectionHeading(title: "Token flow") {
                    providerChip
                }
                if response != nil {
                    weekStepper
                    totalRow
                    TokenAreaChart(days: week, selectedDay: activeDay?.day) { selectedDay = $0 }
                    if let activeDay {
                        DailyTokenDetailCard(day: activeDay)
                    }
                } else {
                    EmptyPanel(message: "Token telemetry is not available yet.")
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .onChange(of: selectedProvider) {
            weekOffset = 0
            selectedDay = nil
        }
        .onChange(of: weekOffset) {
            selectedDay = nil
        }
    }

    /// Name of the card in view, with its glyph. Identifier `token_flow_provider`.
    private var providerChip: some View {
        HStack(spacing: 6) {
            ProviderGlyph(name: selectedProvider, size: 18)
            Text(selectedProvider ?? "All providers")
                .font(Theme.sans(12))
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(selectedProvider ?? "All providers")
        .accessibilityIdentifier("token_flow_provider")
    }

    /// Eyebrow range on the left, two bare chevrons on the right. Back is capped at the series length.
    private var weekStepper: some View {
        HStack(spacing: 8) {
            Eyebrow(weekLabel)
                .accessibilityIdentifier("token_week_label")
            Spacer(minLength: 8)
            stepButton("chevron.left", label: "Previous week", id: "token_week_prev", enabled: offset < maxOffset) {
                weekOffset = min(offset + 1, maxOffset)
            }
            stepButton("chevron.right", label: "Next week", id: "token_week_next", enabled: offset > 0) {
                weekOffset = max(offset - 1, 0)
            }
        }
    }

    private func stepButton(
        _ systemName: String,
        label: String,
        id: String,
        enabled: Bool,
        action: @escaping () -> Void
    ) -> some View {
        Button(action: action) {
            Image(systemName: systemName)
                .font(Theme.icon(13, weight: .semibold))
                .foregroundStyle(enabled ? Theme.textSecondary : Theme.dotIdle)
                .frame(width: 44, height: 44)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(!enabled)
        .accessibilityLabel(label)
        .accessibilityIdentifier(id)
    }

    private var weekLabel: String {
        guard let first = week.first?.day, let last = week.last?.day else { return "No data" }
        let range = "\(TokenDayFormat.shortDate(first)) – \(TokenDayFormat.shortDate(last))"
        let when: String
        switch offset {
        case 0: when = "This week"
        case 1: when = "Last week"
        default: when = "\(offset) weeks ago"
        }
        return "\(range) · \(when)"
    }

    /// Week total (input + output) with the change against the week before.
    private var totalRow: some View {
        let delta = UsageWidgetModel.weekOverWeekDelta(series, offset: offset)
        return VStack(alignment: .leading, spacing: 4) {
            Text(UsageWidgetModel.compact(UsageWidgetModel.total(week)))
                .font(Theme.mono(26, weight: .semibold))
                .foregroundStyle(Theme.textPrimary)
                .monospacedDigit()
            if let delta {
                Text(String(format: "%+.0f%% vs week before", delta))
                    .font(Theme.sans(11))
                    .foregroundStyle(delta >= 0 ? Theme.success : Theme.textSecondary)
                    .monospacedDigit()
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}
