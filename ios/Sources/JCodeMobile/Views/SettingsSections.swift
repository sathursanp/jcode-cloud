import JCodeKit
import SwiftUI

struct SettingsServersSection: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @Binding var showPairNew: Bool

    var body: some View {
        Section {
            ForEach(model.servers) { server in
                let isActive = server.id == model.activeServer?.id
                Button {
                    model.connect(to: server)
                    dismiss()
                } label: {
                    HStack(spacing: 12) {
                        LiveDot(active: isActive)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(server.serverName)
                                .font(.subheadline)
                                .foregroundStyle(Theme.textPrimary)
                            Text("\(server.host):\(String(server.port))")
                                .font(Theme.mono(10))
                                .foregroundStyle(Theme.textTertiary)
                        }
                        Spacer(minLength: 8)
                        if isActive {
                            Image(systemName: "checkmark")
                                .font(Theme.icon(13, weight: .semibold))
                                .foregroundStyle(Theme.accent)
                                .accessibilityHidden(true)
                        }
                    }
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .listRowBackground(Theme.surface)
                .accessibilityLabel(server.serverName)
                .accessibilityValue(isActive ? "Connected" : "")
                .accessibilityHint("Connects to this server")
                .accessibilityAddTraits(isActive ? [.isSelected] : [])
                .swipeActions {
                    Button(role: .destructive) {
                        model.removeServer(server)
                    } label: {
                        Label("Remove", systemImage: "trash")
                    }
                    .tint(Theme.error)
                }
            }
            Button { showPairNew = true } label: {
                Label {
                    Text("Pair new server")
                        .font(.subheadline.weight(.medium))
                } icon: {
                    Image(systemName: "plus")
                }
                .foregroundStyle(Theme.accent)
                .frame(minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .listRowBackground(Theme.surface)
            .accessibilityHint("Opens pairing to add a server")
        } header: {
            Eyebrow("Servers")
        }
    }
}

struct SettingsInfoSection: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Section {
            row("Server version", model.session.serverVersion ?? "unknown")
            row("Provider", model.session.providerName ?? "unknown")
            row("Tokens", "\(model.session.tokenInput) in / \(model.session.tokenOutput) out")
            if let detail = model.session.statusDetail { row("Status", detail) }
        } header: {
            Eyebrow("Info")
        }
    }

    private func row(_ label: String, _ value: String) -> some View {
        HStack(spacing: 8) {
            Text(label)
                .font(.subheadline)
                .foregroundStyle(Theme.textPrimary)
            Spacer(minLength: 8)
            Text(value)
                .font(Theme.mono(12))
                .foregroundStyle(Theme.textSecondary)
                .lineLimit(1)
                .truncationMode(.middle)
        }
        .frame(minHeight: 44)
        .listRowBackground(Theme.surface)
        .accessibilityElement(children: .combine)
    }
}
