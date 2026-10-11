import JCodeKit
import SwiftUI

struct SessionsPanel: View {
    @Environment(AppModel.self) private var model
    @State private var query = ""

    var body: some View {
        PanelCard {
            VStack(alignment: .leading, spacing: 12) {
                DashboardSectionHeading(title: "Recent sessions") {
                    Button {
                        Task { await model.createNewSession() }
                    } label: {
                        Text("New")
                    }
                    .buttonStyle(.pill)
                    .accessibilityHint("Starts a new session")
                }
                Eyebrow("Latest \(min(10, model.cloudSessions.count)) · \(model.cloudSessions.filter(\.alive).count) active")
                searchField
                if model.cloudSessions.isEmpty {
                    EmptyPanel(message: "No recent sessions. Tap New to start one.")
                } else {
                    VStack(spacing: 4) {
                        ForEach(model.cloudSessions.prefix(10)) { session in
                            sessionRow(session)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .task(id: query) {
            try? await Task.sleep(for: .milliseconds(250))
            guard !Task.isCancelled else { return }
            await model.searchSessions(query)
        }
    }

    private var searchField: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass")
                .foregroundStyle(Theme.textTertiary)
                .accessibilityHidden(true)
            TextField("Search sessions", text: $query)
                .font(Theme.sans(15))
                .foregroundStyle(Theme.textPrimary)
                .tint(Theme.accent)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
        }
        .padding(.horizontal, 12)
        .frame(minHeight: 44)
        .background(
            Theme.surfaceElevated,
            in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
        )
    }

    private func sessionRow(_ session: CloudSessionSummary) -> some View {
        let isCurrent = session.id == model.session.sessionID
        let meta = [session.shortName, session.model, session.workingDir]
            .filter { !$0.isEmpty }
            .joined(separator: " · ")
        return Button { model.openSession(session) } label: {
            HStack(alignment: .top, spacing: 12) {
                LiveDot(active: session.alive)
                    .padding(.top, 6)
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 4) {
                    Text(session.displayTitle)
                        .font(Theme.sans(15))
                        .foregroundStyle(Theme.textPrimary)
                        .lineLimit(1)
                    Text(meta)
                        .font(Theme.mono(10))
                        .foregroundStyle(Theme.textTertiary)
                        .lineLimit(1)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .frame(minHeight: 44)
            .background(
                isCurrent ? Theme.surfaceElevated : Color.clear,
                in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
            )
            .overlay {
                if isCurrent {
                    RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                        .stroke(Theme.border, lineWidth: 1)
                }
            }
            .contentShape(RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
        }
        .buttonStyle(.plain)
        .accessibilityIdentifier("recent_session_\(session.id)")
        .accessibilityLabel("\(session.displayTitle), \(session.alive ? "active" : "inactive")")
        .accessibilityAddTraits(isCurrent ? .isSelected : [])
        .accessibilityHint("Opens this session")
    }
}
