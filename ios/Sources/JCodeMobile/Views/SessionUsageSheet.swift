import JCodeKit
import SwiftUI

/// Usage sheet behind the context ring: context window fill, plan usage for the session's provider,
/// and cumulative session tokens. Sized by the caller (medium and large detents, drag indicator).
/// Refresh re-fetches dashboard usage and session meta through `AppModel`.
struct SessionUsageSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var refreshing = false

    private var context: ContextUsage? { ContextUsage.current(model) }
    private var option: CloudModelOption? { ContextUsage.modelOption(model) }
    private var usageProviderKey: String? {
        usageProviderID(
            catalogProvider: option?.provider,
            modelName: model.session.modelName ?? model.modelCatalog?.selectedModel,
            sessionProvider: model.session.providerName
        )
    }

    var body: some View {
        VStack(spacing: 0) {
            topBar
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    contextSection
                    planSection
                    tokenSection
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                .padding(.bottom, 24)
            }
        }
        .background(Theme.background.ignoresSafeArea())
        .task { if model.usage == nil { await refresh() } }
    }

    private var topBar: some View {
        ZStack {
            Text("Usage")
                .modifier(Theme.cardTitle)
                .foregroundStyle(Theme.textPrimary)
                .accessibilityAddTraits(.isHeader)
            HStack {
                Button { dismiss() } label: { circleIcon("xmark") }
                    .buttonStyle(.plain).accessibilityLabel("Close")
                Spacer(minLength: 8)
                Button { Task { await refresh() } } label: {
                    if refreshing { ProgressView().frame(width: 44, height: 44) } else { circleIcon("arrow.clockwise") }
                }
                .buttonStyle(.plain).disabled(refreshing).accessibilityLabel("Refresh usage")
            }
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
    }

    private func circleIcon(_ name: String) -> some View {
        Image(systemName: name)
            .font(Theme.icon(15, weight: .semibold))
            .foregroundStyle(Theme.textSecondary)
            .frame(width: 36, height: 36)
            .overlay { Circle().stroke(Theme.border, lineWidth: 1) }
            .frame(width: 44, height: 44)
            .contentShape(Circle())
    }

    // MARK: Context

    private var contextSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            Eyebrow("Context")
            PanelCard {
                VStack(alignment: .leading, spacing: 12) {
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text("Context window").modifier(Theme.cardTitle).foregroundStyle(Theme.textPrimary)
                        Spacer(minLength: 8)
                        if let percent = context?.percent { metaText("\(percent)% used") }
                    }
                    if let context, let fraction = context.fraction {
                        UsageBar(fraction: fraction, tint: context.tint)
                    }
                    metaText(contextCaption)
                }
            }
        }
    }

    private var contextCaption: String {
        guard let context else { return "No turns yet" }
        let used = formatTokenCount(context.tokens)
        guard let limit = context.limit, limit > 0 else { return "\(used) tokens · limit unknown" }
        let estimate = context.isEstimate ? " · estimated" : ""
        return "\(used) of \(formatTokenCount(UInt64(limit))) tokens\(estimate)"
    }

    // MARK: Plan usage

    private var planSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            Eyebrow("Plan usage")
            if let key = usageProviderKey {
                planCards(for: key)
            } else {
                metaText("No plan usage reported for \(providerLabel)")
            }
        }
    }

    private var providerLabel: String {
        let label = option?.providerLabel ?? ""
        return label.isEmpty ? (model.session.providerName ?? "this provider") : label
    }

    @ViewBuilder
    private func planCards(for key: String) -> some View {
        if let provider = model.usage?.providers.first(where: { $0.id == key }) {
            if provider.windows.isEmpty {
                statusCard(provider)
            } else {
                ForEach(provider.windows) { window in windowCard(window) }
            }
        } else {
            PanelCard { EmptyPanel(message: "Usage data is not available yet.") }
        }
    }

    private func windowCard(_ window: CloudUsageWindow) -> some View {
        let used = 100 - window.remainingPercent
        return PanelCard {
            VStack(alignment: .leading, spacing: 12) {
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text(window.label).modifier(Theme.cardTitle).foregroundStyle(Theme.textPrimary)
                    Spacer(minLength: 8)
                    metaText("\(Int(used.rounded()))% used")
                }
                UsageBar(fraction: used / 100, tint: usedTint(used))
                if let reset = window.resetIn, !reset.isEmpty {
                    Text("Resets in \(reset)").font(Theme.sans(11)).foregroundStyle(Theme.textTertiary).monospacedDigit()
                }
            }
        }
    }

    /// Status rows for providers that report no windows (key status, last used), as `UsagePanel` shows them.
    private func statusCard(_ provider: CloudUsageProvider) -> some View {
        let rows = provider.extraInfo.filter { $0.first?.caseInsensitiveCompare("Last used") != .orderedSame }
        return PanelCard {
            VStack(alignment: .leading, spacing: 12) {
                Text(provider.name)
                    .modifier(Theme.cardTitle)
                    .foregroundStyle(Theme.textPrimary)
                if rows.isEmpty {
                    Text("No usage details available.")
                        .font(.caption)
                        .foregroundStyle(Theme.textTertiary)
                }
                ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                    HStack {
                        Text(row.first ?? "").foregroundStyle(Theme.textSecondary)
                        Spacer(minLength: 8)
                        Text(row.dropFirst().joined(separator: " ")).foregroundStyle(Theme.textPrimary).monospacedDigit()
                    }
                    .font(Theme.sans(13))
                }
                if let lastUsed = provider.lastUsed, !lastUsed.isEmpty { metaText("Last used · \(lastUsed)") }
            }
        }
    }

    private func metaText(_ text: String) -> some View {
        Text(text).font(Theme.sans(13)).foregroundStyle(Theme.textSecondary).monospacedDigit()
    }

    private func usedTint(_ used: Double) -> Color {
        used >= 95 ? Theme.error : (used >= 80 ? Theme.warning : Theme.accent)
    }

    // MARK: Session tokens

    private var tokenSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            Eyebrow("Session tokens")
            PanelCard {
                VStack(alignment: .leading, spacing: 14) {
                    tokenRow("Total input", model.session.tokenInput)
                    tokenRow("Total output", model.session.tokenOutput)
                }
            }
        }
    }

    private func tokenRow(_ label: String, _ count: UInt64) -> some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text(label).font(Theme.sans(15)).foregroundStyle(Theme.textSecondary)
            Spacer(minLength: 8)
            Text(count.formatted()).font(Theme.mono(15)).foregroundStyle(Theme.textPrimary).monospacedDigit()
            Text("(\(formatTokenCount(count)))").font(Theme.mono(11)).foregroundStyle(Theme.textTertiary).monospacedDigit()
        }
    }

    // MARK: Refresh

    private func refresh() async {
        refreshing = true
        defer { refreshing = false }
        await model.refreshDashboard()
        await model.refreshSessionMeta()
    }
}
