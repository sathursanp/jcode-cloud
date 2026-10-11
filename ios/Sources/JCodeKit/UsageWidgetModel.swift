import Foundation

/// Quota window the Usage pager reads as a ring. Other windows are ignored.
public enum QuotaWindowKind: Sendable, Equatable {
    case fiveHour
    case weekly
}

/// One day of token usage, optionally narrowed to a single provider.
/// Totals are always input + output. `cacheRead` is informational (cache hit) and never added.
public struct TokenDay: Sendable, Equatable, Identifiable {
    public var id: String { day }
    public var day: String
    public var input: Int
    public var output: Int
    public var cacheRead: Int
    public var turns: Int

    public init(day: String, input: Int, output: Int, cacheRead: Int, turns: Int) {
        self.day = day
        self.input = input
        self.output = output
        self.cacheRead = cacheRead
        self.turns = turns
    }

    public var inputPlusOutput: Int { input + output }
}

/// Pure helpers behind the Dashboard Usage pager and the Token flow chart.
public enum UsageWidgetModel {
    /// The window of `kind` for a provider, matched on its label. Nil when the provider has none.
    /// 5-hour: "5-hour", "5h". Weekly: "7-day", "week" (matches "Weekly").
    public static func window(_ kind: QuotaWindowKind, in provider: CloudUsageProvider) -> CloudUsageWindow? {
        provider.windows.first { matches($0.label, kind) }
    }

    /// Grouped mode: some window reports a `group` (Antigravity per-model quotas).
    /// Such a provider shows every window in API order instead of the 5-hour and weekly pair.
    public static func isGroupedProvider(_ provider: CloudUsageProvider) -> Bool {
        provider.windows.contains { $0.group != nil }
    }

    /// Ring caption for a grouped window: short group plus window word, e.g. "Gemini weekly",
    /// "Claude/GPT 5-hour". Nil when the window has no group.
    public static func groupedCaption(_ window: CloudUsageWindow) -> String? {
        guard let group = window.group else { return nil }
        let name = shortGroup(group)
        guard let kind = window.window?.lowercased(), !kind.isEmpty else { return name }
        switch kind {
        case "weekly": return "\(name) weekly"
        case "5h": return "\(name) 5-hour"
        default: return "\(name) \(kind)"
        }
    }

    /// Chart mode: the provider reports neither a 5-hour nor a weekly window.
    public static func isChartProvider(_ provider: CloudUsageProvider) -> Bool {
        window(.fiveHour, in: provider) == nil && window(.weekly, in: provider) == nil
    }

    /// Daily series for the chosen provider. Nil means all providers (the point totals).
    /// A name sums the `by_provider` entries whose label matches case-insensitively.
    /// Unknown names give zeros. Every day is kept, in the order the response gives.
    public static func series(for providerName: String?, in response: CloudTokensResponse) -> [TokenDay] {
        response.series.map { point in
            guard let providerName else {
                return TokenDay(
                    day: point.day,
                    input: point.input,
                    output: point.output,
                    cacheRead: point.cacheRead,
                    turns: point.turns
                )
            }
            let matching = point.byProvider.filter {
                $0.label.caseInsensitiveCompare(providerName) == .orderedSame
            }
            return TokenDay(
                day: point.day,
                input: matching.reduce(0) { $0 + $1.input },
                output: matching.reduce(0) { $0 + $1.output },
                cacheRead: matching.reduce(0) { $0 + $1.cacheRead },
                turns: matching.reduce(0) { $0 + $1.turns }
            )
        }
    }

    /// Seven days ending `offset` weeks before the last day. Empty when the series is too short.
    public static func week(_ series: [TokenDay], offset: Int) -> [TokenDay] {
        guard offset >= 0 else { return [] }
        let end = series.count - 1 - offset * 7
        let start = end - 6
        guard start >= 0, end < series.count else { return [] }
        return Array(series[start...end])
    }

    /// Largest week offset the series supports (count / 7 - 1), never below 0.
    public static func maxWeekOffset(_ series: [TokenDay]) -> Int {
        max(series.count / 7 - 1, 0)
    }

    /// Week-over-week change in percent for the week at `offset`, against the week before it.
    /// Nil when either week is missing or the previous week totals zero.
    public static func weekOverWeekDelta(_ series: [TokenDay], offset: Int) -> Double? {
        let current = week(series, offset: offset)
        let previous = week(series, offset: offset + 1)
        guard !current.isEmpty, !previous.isEmpty else { return nil }
        let previousTotal = total(previous)
        guard previousTotal > 0 else { return nil }
        return Double(total(current) - previousTotal) / Double(previousTotal) * 100
    }

    /// Sum of input + output across days.
    public static func total(_ days: [TokenDay]) -> Int {
        days.reduce(0) { $0 + $1.inputPlusOutput }
    }

    /// Short token count: 1.2M, 3.4K, or the raw number below 1,000.
    public static func compact(_ value: Int) -> String {
        let count = Double(value)
        if count >= 1_000_000 { return String(format: "%.1fM", count / 1_000_000) }
        if count >= 1_000 { return String(format: "%.1fK", count / 1_000) }
        return String(value)
    }

    private static func shortGroup(_ group: String) -> String {
        let text = group.lowercased()
        if text.contains("gemini") { return "Gemini" }
        if text.contains("claude") && text.contains("gpt") { return "Claude/GPT" }
        if text.contains("claude") { return "Claude" }
        if text.contains("gpt") { return "GPT" }
        return group.trimmingCharacters(in: .whitespaces)
    }

    private static func matches(_ label: String, _ kind: QuotaWindowKind) -> Bool {
        let text = label.lowercased()
        switch kind {
        case .fiveHour:
            return text.contains("5-hour") || text.contains("5h")
        case .weekly:
            return text.contains("7-day") || text.contains("week")
        }
    }
}
