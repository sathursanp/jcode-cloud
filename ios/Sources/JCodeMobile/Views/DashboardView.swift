import SwiftUI

struct DashboardView: View {
    @Environment(AppModel.self) private var model
    @State private var showSettings = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                header
                hero
                UsagePanel(response: model.usage)
                TokenPanel(response: model.tokens)
                SessionsPanel()
                if let error = model.cloudError {
                    Text(error)
                        .font(.footnote)
                        .foregroundStyle(Theme.error)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(16)
        }
        .background(Theme.background)
        .refreshable { await model.refreshDashboard() }
        .task { await model.refreshDashboard() }
        .sheet(isPresented: $showSettings) {
            SettingsView()
        }
    }

    private var header: some View {
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text("Dashboard")
                    .font(Theme.sans(26, weight: .bold))
                    .foregroundStyle(Theme.textPrimary)
                Text("Usage, tokens, and running work")
                    .font(.subheadline)
                    .foregroundStyle(Theme.textSecondary)
            }
            Spacer()
            StatusPill(phase: model.session.phase)
            Button { Task { await model.refreshDashboard() } } label: {
                Image(systemName: "arrow.clockwise")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Theme.accent)
                    .frame(width: 44, height: 44)
                    .background(Theme.surface)
                    .clipShape(Circle())
            }
            .accessibilityLabel("Refresh dashboard")
            Button { showSettings = true } label: {
                Image(systemName: "gearshape")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Theme.accent)
                    .frame(width: 44, height: 44)
                    .background(Theme.surface)
                    .clipShape(Circle())
            }
            .accessibilityLabel("Settings")
            .accessibilityIdentifier("dashboard_settings")
        }
        .padding(.vertical, 8)
    }

    private var hero: some View {
        Text("Jcode, in motion.")
            .font(.title2.weight(.bold))
            .foregroundStyle(.white)
            .accessibilityAddTraits(.isHeader)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(20)
            .background(
                LinearGradient(
                    colors: [Theme.graphMagenta, Theme.graphCoral],
                    startPoint: .topLeading,
                    endPoint: .bottomTrailing
                )
            )
            .clipShape(RoundedRectangle(cornerRadius: 20, style: .continuous))
    }
}
