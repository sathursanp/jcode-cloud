import JCodeKit
import SwiftUI

/// Glyph tile: brand colour + first letter for known providers, `surfaceElevated` + initial otherwise.
/// `name == nil` is the "All providers" tile (a grid symbol in accent).
struct ProviderGlyph: View {
    let name: String?
    var size: CGFloat = 24

    var body: some View {
        let style = ProviderGlyphStyle(name: name)
        RoundedRectangle(cornerRadius: Theme.Radius.glyph, style: .continuous)
            .fill(style.fill)
            .frame(width: size, height: size)
            .overlay {
                if let symbol = style.symbol {
                    Image(systemName: symbol)
                        .font(Theme.icon(size * 0.5, weight: .semibold))
                        .foregroundStyle(Theme.accent)
                } else {
                    Text(style.letter)
                        .font(Theme.sans(size * 0.5, weight: .semibold))
                        .foregroundStyle(style.ink)
                }
            }
            .accessibilityHidden(true)
    }
}

private struct ProviderGlyphStyle {
    let letter: String
    let fill: Color
    let ink: Color
    let symbol: String?

    init(name: String?) {
        guard let name else {
            self = ProviderGlyphStyle(letter: "", fill: Theme.surfaceElevated, ink: Theme.textPrimary, symbol: "square.grid.2x2")
            return
        }
        let key = name.lowercased()
        if key.contains("claude") {
            self = ProviderGlyphStyle(letter: "C", fill: Theme.brandClaude, ink: Theme.textPrimary, symbol: nil)
        } else if key.contains("chatgpt") || key.contains("openai") {
            self = ProviderGlyphStyle(letter: "G", fill: Theme.brandOpenAI, ink: Theme.textPrimary, symbol: nil)
        } else if key.contains("gemini") || key.contains("antigravity") {
            self = ProviderGlyphStyle(letter: "✦", fill: Theme.brandGemini, ink: Theme.textPrimary, symbol: nil)
        } else if key.contains("z.ai") || key == "zai" {
            self = ProviderGlyphStyle(letter: "Z", fill: Theme.graphViolet, ink: Theme.textPrimary, symbol: nil)
        } else if key.contains("deepseek") {
            self = ProviderGlyphStyle(letter: "D", fill: Theme.brandDeepSeek, ink: Theme.textPrimary, symbol: nil)
        } else {
            self = ProviderGlyphStyle(
                letter: String(name.prefix(1)).uppercased(),
                fill: Theme.surfaceElevated,
                ink: Theme.textPrimary,
                symbol: nil
            )
        }
    }

    private init(letter: String, fill: Color, ink: Color, symbol: String?) {
        self.letter = letter
        self.fill = fill
        self.ink = ink
        self.symbol = symbol
    }
}

/// Plan text for a provider: the "Plan" extra-info row when present, else its kind.
/// Never the account label, which can carry an email.
enum UsagePlan {
    static func badge(_ provider: CloudUsageProvider) -> String? {
        let plan = provider.extraInfo.first { $0.first?.caseInsensitiveCompare("Plan") == .orderedSame }
            .map { $0.dropFirst().joined(separator: " ") }
        let text = (plan?.isEmpty == false ? plan! : provider.kind).trimmingCharacters(in: .whitespaces)
        return text.isEmpty ? nil : text.lowercased().replacingOccurrences(of: "_", with: " ")
    }
}

/// Shared chrome for Usage pager cards: 280 x 184, `surface`, 1pt `border`, widget radius.
struct UsageCardChrome: ViewModifier {
    func body(content: Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radius.widget, style: .continuous)
        content
            .padding(14)
            .frame(width: 280, height: 184, alignment: .topLeading)
            .background(Theme.surface, in: shape)
            .overlay { shape.stroke(Theme.border, lineWidth: 1) }
    }
}

/// Provider card for the Usage pager. Ring mode when the provider reports a 5-hour or weekly window,
/// chart mode (today's tokens and a 7-day sparkline) otherwise.
struct UsageProviderCard: View {
    let provider: CloudUsageProvider
    let tokens: CloudTokensResponse?

    private var fiveHour: CloudUsageWindow? { UsageWidgetModel.window(.fiveHour, in: provider) }
    private var weekly: CloudUsageWindow? { UsageWidgetModel.window(.weekly, in: provider) }
    private var grouped: Bool { UsageWidgetModel.isGroupedProvider(provider) }
    private var providerDays: [TokenDay] {
        tokens.map { UsageWidgetModel.series(for: provider.name, in: $0) } ?? []
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 10) {
                ProviderGlyph(name: provider.name)
                Text(provider.name)
                    .font(Theme.sans(15, weight: .semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                Spacer(minLength: 8)
                if let plan = UsagePlan.badge(provider) {
                    Text(plan)
                        .font(Theme.sans(11))
                        .foregroundStyle(Theme.textSecondary)
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .overlay { Capsule().stroke(Theme.border, lineWidth: 1) }
                }
            }
            if grouped || fiveHour != nil || weekly != nil {
                ringBody
            } else {
                chartBody
            }
            Spacer(minLength: 0)
            if let lastUsed = provider.lastUsed, !lastUsed.isEmpty {
                Text("Last used · \(lastUsed)")
                    .font(Theme.sans(11))
                    .foregroundStyle(Theme.textTertiary)
                    .lineLimit(1)
            }
        }
        .modifier(UsageCardChrome())
        .accessibilityElement(children: .contain)
    }

    @ViewBuilder
    private var ringBody: some View {
        if grouped {
            groupedRingBody
        } else {
            pairRingBody
        }
    }

    /// Antigravity-style providers: every window in API order. Two or fewer windows use the same full-size
    /// row as Claude (66pt rings with reset lines). Three or more fall back to a 2 x 2 grid of compact rings.
    @ViewBuilder
    private var groupedRingBody: some View {
        if provider.windows.count <= 2 {
            HStack(alignment: .top, spacing: 0) {
                ForEach(provider.windows) { window in
                    Spacer(minLength: 0)
                    QuotaRing(
                        kind: window.window?.lowercased() == "5h" ? .fiveHour : .weekly,
                        window: window,
                        caption: UsageWidgetModel.groupedCaption(window)
                    )
                }
                Spacer(minLength: 0)
            }
            .frame(maxWidth: .infinity)
        } else {
            LazyVGrid(
                columns: [GridItem(.flexible(), spacing: 8), GridItem(.flexible(), spacing: 8)],
                alignment: .center,
                spacing: 4
            ) {
                ForEach(provider.windows) { window in
                    QuotaRing(
                        kind: window.window?.lowercased() == "5h" ? .fiveHour : .weekly,
                        window: window,
                        caption: UsageWidgetModel.groupedCaption(window),
                        compact: true
                    )
                }
            }
            .frame(maxWidth: .infinity)
        }
    }

    private var pairRingBody: some View {
        HStack(alignment: .top, spacing: 0) {
            Spacer(minLength: 0)
            if let fiveHour {
                QuotaRing(kind: .fiveHour, window: fiveHour)
                Spacer(minLength: 0)
            }
            if let weekly {
                QuotaRing(kind: .weekly, window: weekly)
                Spacer(minLength: 0)
            }
        }
        .frame(maxWidth: .infinity)
    }

    private var chartBody: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(tokens == nil ? "--" : UsageWidgetModel.compact(providerDays.last?.inputPlusOutput ?? 0))
                    .font(Theme.mono(20, weight: .semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .monospacedDigit()
                Text("tokens today")
                    .font(Theme.sans(12))
                    .foregroundStyle(Theme.textSecondary)
            }
            UsageSparkline(days: Array(providerDays.suffix(7)))
        }
    }
}

/// One quota window as a ring: round cap from the top, remaining percent in the centre.
/// Default is 66pt with a 7pt stroke. `compact` is a 36pt ring for the grouped 2 x 2 grid, with no reset line.
/// Accent by default, warning at 30% or less remaining, error at 10% or less.
struct QuotaRing: View {
    let kind: QuotaWindowKind
    let window: CloudUsageWindow
    /// Overrides the default "5h" / "Weekly" caption, e.g. "Gemini weekly" for grouped windows.
    var caption: String? = nil
    var compact: Bool = false

    var body: some View {
        let remaining = min(max(window.remainingPercent, 0), 100)
        let label = caption ?? (kind == .fiveHour ? "5h" : "Weekly")
        let diameter: CGFloat = compact ? 36 : 66
        let stroke: CGFloat = compact ? 4.5 : 7
        VStack(spacing: compact ? 4 : 6) {
            ZStack {
                Circle()
                    .stroke(Theme.border, lineWidth: stroke)
                Circle()
                    .trim(from: 0, to: remaining / 100)
                    .stroke(ringTint(remaining), style: StrokeStyle(lineWidth: stroke, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                Text("\(Int(remaining.rounded()))%")
                    .font(Theme.sans(compact ? 11 : 14, weight: .semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .monospacedDigit()
                    .minimumScaleFactor(0.7)
                    .lineLimit(1)
            }
            .frame(width: diameter, height: diameter)
            Text(label)
                .font(Theme.sans(compact ? 11 : 12))
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
            if !compact, let reset = window.resetIn, !reset.isEmpty {
                Text("resets \(reset)")
                    .font(Theme.mono(11))
                    .foregroundStyle(Theme.textTertiary)
                    .monospacedDigit()
                    .lineLimit(1)
                    .minimumScaleFactor(0.7)
            }
        }
        .frame(maxWidth: .infinity)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(accessibilityText(caption: label, remaining: remaining))
    }

    private func ringTint(_ remaining: Double) -> Color {
        remaining <= 10 ? Theme.error : (remaining <= 30 ? Theme.warning : Theme.accent)
    }

    private func accessibilityText(caption: String, remaining: Double) -> String {
        var text = "\(caption), \(Int(remaining.rounded())) percent remaining"
        if let reset = window.resetIn, !reset.isEmpty { text += ", resets in \(reset)" }
        return text
    }
}
