import JCodeKit
import SwiftUI

struct UsagePanel: View {
    let response: CloudUsageResponse?

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            PanelHeading(title: "Provider usage", detail: "Current limits")
            if let providers = response?.providers, !providers.isEmpty {
                ForEach(providers) { provider in
                    VStack(alignment: .leading, spacing: 10) {
                        HStack {
                            Text(provider.name).font(.subheadline.weight(.semibold)).foregroundStyle(Theme.textPrimary)
                            Spacer()
                            Text(provider.kind.uppercased()).font(Theme.mono(9)).foregroundStyle(Theme.textTertiary)
                        }
                        ForEach(Array(provider.windows.enumerated()), id: \.offset) { _, window in
                            HStack(spacing: 10) {
                                VStack(alignment: .leading, spacing: 6) {
                                    HStack {
                                        Text(window.label).font(.caption).foregroundStyle(Theme.textSecondary)
                                        Spacer()
                                        Text("\(Int(window.percentUsed))%")
                                            .font(Theme.mono(11, weight: .semibold)).foregroundStyle(Theme.accent)
                                    }
                                    ProgressView(value: min(max(window.percentUsed / 100, 0), 1))
                                        .tint(Theme.accent)
                                }
                                if let reset = window.resetIn, !reset.isEmpty {
                                    Text(reset).font(Theme.mono(9)).foregroundStyle(Theme.textTertiary)
                                }
                            }
                        }
                    }
                    .padding(12)
                    .background(Theme.surface)
                    .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
                }
            } else {
                EmptyPanel(message: "Usage data is not available yet.")
            }
        }
        .padding(16)
        .background(Theme.surfaceElevated.opacity(0.55))
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large))
    }
}

struct TokenPanel: View {
    let response: CloudTokensResponse?

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            PanelHeading(title: "Token telemetry", detail: "Last 7 days")
            if let totals = response?.totals {
                HStack(spacing: 10) {
                    MetricTile(title: "INPUT + OUTPUT", value: compact(totals.inputPlusOutput))
                    MetricTile(title: "CACHE HIT", value: String(format: "%.1f%%", totals.cacheHitPercent))
                }
                TokenBars(points: Array(response?.series.suffix(7) ?? []))
            } else {
                EmptyPanel(message: "Token telemetry is not available yet.")
            }
        }
        .padding(16)
        .background(Theme.surfaceElevated.opacity(0.55))
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large))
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
    private var maximum: Double { max(points.map { Double($0.input + $0.output) }.max() ?? 1, 1) }

    var body: some View {
        HStack(alignment: .bottom, spacing: 10) {
            ForEach(Array(points.enumerated()), id: \.offset) { _, point in
                VStack(spacing: 6) {
                    GeometryReader { proxy in
                        VStack {
                            Spacer(minLength: 0)
                            RoundedRectangle(cornerRadius: 8)
                                .fill(Theme.mintGradient)
                                .frame(height: max(4, proxy.size.height * Double(point.input + point.output) / maximum))
                        }
                    }
                    .frame(height: 76)
                    Text(String(point.day.suffix(2)))
                        .font(Theme.mono(9)).foregroundStyle(Theme.textTertiary)
                }
                .frame(maxWidth: .infinity)
                .accessibilityLabel("\(point.day), \(point.input + point.output) tokens")
            }
        }
        .padding(.top, 4)
    }
}

struct SessionsPanel: View {
    @Environment(AppModel.self) private var model
    @State private var query = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                PanelHeading(title: "Live sessions", detail: "\(model.cloudSessions.filter(\.alive).count) active")
                Spacer()
                Button {
                    Task { await model.createNewSession() }
                } label: {
                    Label("New", systemImage: "plus")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(Theme.background)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 8)
                        .background(Theme.mintGradient)
                        .clipShape(Capsule())
                }
                .buttonStyle(.plain)
            }
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass").foregroundStyle(Theme.textTertiary)
                TextField("Search sessions", text: $query)
                    .font(.subheadline)
                    .foregroundStyle(Theme.textPrimary)
                    .tint(Theme.accent)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
            }
            .padding(10)
            .background(Theme.surface)
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small))
            ForEach(model.cloudSessions) { session in
                Button { model.openSession(session) } label: {
                    HStack(spacing: 10) {
                        Circle().fill(session.alive ? Theme.accent : Theme.textTertiary).frame(width: 8, height: 8)
                        VStack(alignment: .leading, spacing: 3) {
                            Text(session.displayTitle).font(.subheadline.weight(.medium)).foregroundStyle(Theme.textPrimary).lineLimit(1)
                            Text(session.workingDir).font(Theme.mono(9)).foregroundStyle(Theme.textTertiary).lineLimit(1)
                        }
                        Spacer(minLength: 4)
                        Image(systemName: "arrow.up.right").font(.caption).foregroundStyle(Theme.textTertiary)
                    }
                    .padding(10)
                    .background(Theme.surface)
                    .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small))
                }
                .buttonStyle(.plain)
            }
        }
        .padding(16)
        .background(Theme.surfaceElevated.opacity(0.55))
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large))
        .task(id: query) {
            try? await Task.sleep(for: .milliseconds(350))
            guard !Task.isCancelled else { return }
            await model.searchSessions(query)
        }
    }
}

struct PanelHeading: View {
    let title: String
    let detail: String

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title).font(.headline).foregroundStyle(Theme.textPrimary)
            Text(detail.uppercased()).font(Theme.mono(9, weight: .medium)).tracking(0.8).foregroundStyle(Theme.textTertiary)
        }
    }
}

private struct MetricTile: View {
    let title: String
    let value: String
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(Theme.mono(9, weight: .medium)).foregroundStyle(Theme.textTertiary)
            Text(value).font(Theme.sans(22, weight: .semibold)).foregroundStyle(Theme.accent).lineLimit(1).minimumScaleFactor(0.75)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(12)
        .background(Theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small))
    }
}

private struct EmptyPanel: View {
    let message: String
    var body: some View {
        Text(message).font(.footnote).foregroundStyle(Theme.textTertiary).frame(maxWidth: .infinity, alignment: .leading)
    }
}
