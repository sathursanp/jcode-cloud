import SwiftUI

struct DashboardView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var showSettings = false
    /// Provider card in view on the Usage pager. nil = All providers. Drives the Token flow panel.
    @State private var selectedProvider: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                header
                    .entryRise(0, reduceMotion: reduceMotion)
                hero
                    .entryRise(1, reduceMotion: reduceMotion)
                SystemStatusTile(
                    phase: model.session.phase,
                    gateway: model.activeServer?.gateway,
                    apiState: apiState
                )
                .entryRise(2, reduceMotion: reduceMotion)
                UsagePanel(response: model.usage, tokens: model.tokens, selectedProvider: $selectedProvider)
                    .entryRise(3, reduceMotion: reduceMotion)
                TokenPanel(response: model.tokens, selectedProvider: selectedProvider)
                    .entryRise(4, reduceMotion: reduceMotion)
                SessionsPanel()
                    .entryRise(5, reduceMotion: reduceMotion)
                if let error = model.cloudError {
                    Text(error)
                        .font(.footnote)
                        .foregroundStyle(Theme.error)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(.horizontal, 16)
            .padding(.top, 12)
            .padding(.bottom, 24)
        }
        .background(Theme.background)
        .refreshable { await model.refreshDashboard() }
        .task { await model.refreshDashboard() }
        .sheet(isPresented: $showSettings) {
            SettingsView()
        }
    }

    /// API state derived from the dashboard fetch result: an error means degraded,
    /// loaded data means healthy, and nothing fetched yet means not checked.
    private var apiState: APIState {
        if model.cloudError != nil { return .degraded }
        if model.usage != nil || model.tokens != nil { return .healthy }
        return .checking
    }

    private var header: some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 6) {
                HStack(spacing: 7) {
                    JCodeMark(heavy: true)
                        .frame(width: 13, height: 13)
                    Eyebrow("Jcode / Operations")
                }
                Text("Dashboard")
                    .modifier(Theme.pageTitle)
                    .foregroundStyle(Theme.textPrimary)
                    .accessibilityAddTraits(.isHeader)
            }
            Spacer(minLength: 8)
            HStack(spacing: 8) {
                Button { Task { await model.refreshDashboard() } } label: {
                    Image(systemName: "arrow.clockwise")
                        .font(Theme.icon(18))
                }
                .buttonStyle(CircleIconButtonStyle())
                .accessibilityLabel("Refresh dashboard")
                .accessibilityHint("Reloads usage, tokens and sessions")
                Button { showSettings = true } label: {
                    Image(systemName: "gearshape")
                        .font(Theme.icon(18))
                }
                .buttonStyle(CircleIconButtonStyle())
                .accessibilityLabel("Settings")
                .accessibilityHint("Opens settings")
                .accessibilityIdentifier("dashboard_settings")
            }
        }
    }

    private var hero: some View {
        PanelCard {
            VStack(alignment: .leading, spacing: 10) {
                Eyebrow("Overview")
                Text("Jcode, in motion.")
                    .modifier(Theme.heroDisplay)
                    .foregroundStyle(Theme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                Text("Usage, tokens, and running work")
                    .font(Theme.sans(15))
                    .foregroundStyle(Theme.textSecondary)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }
}

/// Circular 44pt quiet icon button (1px `border`, `textSecondary` glyph).
private struct CircleIconButtonStyle: ButtonStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .foregroundStyle(Theme.textSecondary)
            .frame(width: 44, height: 44)
            .overlay { Circle().stroke(Theme.border, lineWidth: 1) }
            .contentShape(Circle())
            .scaleEffect(configuration.isPressed ? 0.98 : 1)
            .opacity(isEnabled ? 1 : 0.4)
            .animation(.easeOut(duration: 0.15), value: configuration.isPressed)
    }
}

/// One-time entry motion: fade in and rise 12pt, staggered per section. Static under Reduce Motion.
private struct EntryRise: ViewModifier {
    let index: Int
    let reduceMotion: Bool
    @State private var shown = false

    func body(content: Content) -> some View {
        content
            .opacity(shown || reduceMotion ? 1 : 0)
            .offset(y: shown || reduceMotion ? 0 : 12)
            .onAppear {
                guard !shown else { return }
                if reduceMotion { shown = true; return }
                withAnimation(.easeOut(duration: 0.4).delay(Double(index) * 0.06)) {
                    shown = true
                }
            }
    }
}

private extension View {
    func entryRise(_ index: Int, reduceMotion: Bool) -> some View {
        modifier(EntryRise(index: index, reduceMotion: reduceMotion))
    }
}
