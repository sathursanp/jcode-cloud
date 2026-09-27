import SwiftUI

struct SessionsPanel: View {
    @Environment(AppModel.self) private var model
    @State private var query = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                PanelHeading(
                    title: "Recent sessions",
                    detail: "Latest \(min(10, model.cloudSessions.count)) · \(model.cloudSessions.filter(\.alive).count) active"
                )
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
            ForEach(model.cloudSessions.prefix(10)) { session in
                Button { model.openSession(session) } label: {
                    HStack(spacing: 10) {
                        Circle()
                            .fill(session.alive ? Theme.accent : Theme.textTertiary)
                            .frame(width: 8, height: 8)
                        VStack(alignment: .leading, spacing: 3) {
                            Text(session.displayTitle)
                                .font(.subheadline.weight(.medium))
                                .foregroundStyle(Theme.textPrimary)
                                .lineLimit(1)
                            Text(session.workingDir)
                                .font(Theme.mono(9))
                                .foregroundStyle(Theme.textTertiary)
                                .lineLimit(1)
                        }
                        Spacer(minLength: 4)
                        Image(systemName: "arrow.up.right")
                            .font(.caption)
                            .foregroundStyle(Theme.textTertiary)
                    }
                    .padding(10)
                    .background(Theme.surface)
                    .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("recent_session_\(session.id)")
                .accessibilityLabel("\(session.displayTitle), \(session.alive ? "active" : "inactive")")
            }
        }
        .padding(16)
        .background(Theme.surfaceElevated.opacity(0.55))
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large))
        .task(id: query) {
            try? await Task.sleep(for: .milliseconds(250))
            guard !Task.isCancelled else { return }
            await model.searchSessions(query)
        }
    }
}
