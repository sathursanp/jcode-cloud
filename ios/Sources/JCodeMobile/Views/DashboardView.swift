import SwiftUI

struct DashboardView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                header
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
        }
        .padding(.vertical, 8)
    }
}
