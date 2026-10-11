import JCodeKit
import SwiftUI

/// Current context-window fill for the session's model. `limit` is nil when the model's window is unknown.
struct ContextUsage: Equatable {
    let tokens: UInt64
    let limit: Int?
    let isEstimate: Bool

    /// 0...1 fill, nil when the limit is unknown.
    var fraction: Double? {
        guard let limit, limit > 0 else { return nil }
        return min(Double(tokens) / Double(limit), 1)
    }

    var percent: Int? { fraction.map { Int(($0 * 100).rounded()) } }

    /// Accent by default, warning at 80%, error at 95%.
    var tint: Color {
        guard let fraction else { return Theme.accent }
        return fraction >= 0.95 ? Theme.error : (fraction >= 0.8 ? Theme.warning : Theme.accent)
    }

    /// Nil until a turn has reported a context size.
    @MainActor
    static func current(_ model: AppModel) -> ContextUsage? {
        guard let tokens = model.session.contextTokens else { return nil }
        let option = modelOption(model)
        return ContextUsage(
            tokens: tokens,
            limit: option?.contextWindow,
            isEstimate: option?.contextWindowSource == "default"
        )
    }

    /// Catalog entry for the session's model. Matches the model name, preferring the same provider.
    @MainActor
    static func modelOption(_ model: AppModel) -> CloudModelOption? {
        let name = model.session.modelName ?? model.modelCatalog?.selectedModel
        guard let name, !name.isEmpty else { return nil }
        let short = chatShortModelName(name)
        let candidates = (model.modelCatalog?.models ?? []).filter {
            $0.id == name || $0.model == short || $0.model == name
        }
        let provider = model.session.providerName
        if let provider, let exact = candidates.first(where: {
            $0.provider.caseInsensitiveCompare(provider) == .orderedSame
        }) {
            return exact
        }
        return candidates.first
    }
}

/// Usage provider id (chatgpt, claude, deepseek, antigravity) for the session's model, or nil.
/// Order: an antigravity / cliproxy route maps to the Antigravity quota (Google AI Pro) whatever the model
/// family, since that is the only quota the user tracks there. Then the catalog provider key, then the
/// model id family (Gemini ids map to antigravity). Providers without a usage card (e.g. zai) give nil.
/// `sessionProvider` is only used when the model id is empty.
func usageProviderID(catalogProvider: String?, modelName: String?, sessionProvider: String?) -> String? {
    let model = (modelName ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
    let catalog = (catalogProvider ?? "").lowercased()
    if isProxyRoute(catalog) || isProxyRoute(model) { return "antigravity" }
    if !catalog.isEmpty, let mapped = providerKeyID(catalog) { return mapped }
    if model.isEmpty {
        return providerKeyID((sessionProvider ?? "").lowercased())
    }
    let short = chatShortModelName(model)
    if short.hasPrefix("claude-") { return "claude" }
    if short.hasPrefix("gpt-") || short.hasPrefix("codex") { return "chatgpt" }
    if short.hasPrefix("gemini") { return "antigravity" }
    if short.hasPrefix("deepseek") { return "deepseek" }
    return nil
}

private func isProxyRoute(_ text: String) -> Bool {
    text.contains("antigravity") || text.contains("cliproxy")
}

/// Provider key (catalog or session) to usage id. Nil for providers without a usage card.
private func providerKeyID(_ key: String) -> String? {
    if key.contains("openai") || key.contains("chatgpt") { return "chatgpt" }
    if key.contains("claude") || key.contains("anthropic") { return "claude" }
    if key.contains("deepseek") { return "deepseek" }
    return nil
}

/// Compact token count: "446.7K", "1M", "980".
func formatTokenCount(_ count: UInt64) -> String {
    func trimmed(_ value: Double, _ suffix: String) -> String {
        let text = String(format: "%.1f", value)
        return (text.hasSuffix(".0") ? String(text.dropLast(2)) : text) + suffix
    }
    if count >= 1_000_000 { return trimmed(Double(count) / 1_000_000, "M") }
    if count >= 1_000 { return trimmed(Double(count) / 1_000, "K") }
    return String(count)
}

/// Circular context ring: 28pt visual, 3pt track, rounded accent stroke from 12 o'clock.
/// 44pt hit area. Track only when the fill is unknown. Tap opens the Usage sheet.
struct ContextRing: View {
    let usage: ContextUsage?
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            ZStack {
                Circle().stroke(Theme.border, lineWidth: 3)
                if let fraction = usage?.fraction, fraction > 0, let tint = usage?.tint {
                    Circle()
                        .trim(from: 0, to: fraction)
                        .stroke(tint, style: StrokeStyle(lineWidth: 3, lineCap: .round))
                        .rotationEffect(.degrees(-90))
                }
            }
            .frame(width: 28, height: 28)
            .frame(width: 44, height: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(usage?.percent.map { "Context \($0)% used" } ?? "Context usage")
        .accessibilityHint("Opens usage details")
        .accessibilityIdentifier("chat_usage_ring")
    }
}

/// 6pt capsule progress bar (track `border`, fill `tint`).
struct UsageBar: View {
    let fraction: Double
    var tint: Color = Theme.accent

    var body: some View {
        GeometryReader { proxy in
            ZStack(alignment: .leading) {
                Capsule().fill(Theme.border)
                Capsule()
                    .fill(tint)
                    .frame(width: proxy.size.width * min(max(fraction, 0), 1))
            }
        }
        .frame(height: 6)
        .accessibilityHidden(true)
    }
}
