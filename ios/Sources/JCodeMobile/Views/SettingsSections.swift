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
                HStack(spacing: 12) {
                    SettingsIconTile(systemName: "plus", color: Theme.accent)
                    Text("Pair new server")
                        .font(.subheadline.weight(.medium))
                        .foregroundStyle(Theme.accent)
                }
                .frame(minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .listRowBackground(Theme.surface)
            .accessibilityHint("Opens pairing to add a server")
        } header: {
            Eyebrow("Servers")
        } footer: {
            Text("Swipe left on a server to remove it.")
                .font(.footnote)
                .foregroundStyle(Theme.textTertiary)
        }
    }
}

struct SettingsInfoSection: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Section {
            row("App version", appVersion, systemName: "iphone", color: Theme.accent)
            row("Server version", model.session.serverVersion ?? "unknown", systemName: "server.rack", color: Theme.graphViolet)
            if let detail = model.session.statusDetail {
                row("Status", detail, systemName: "waveform.path.ecg", color: Theme.success)
            }
        } header: {
            Eyebrow("About")
        }
    }

    /// Marketing version and build number from the app bundle, e.g. `1.2 (34)`.
    private var appVersion: String {
        let short = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "unknown"
        let build = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "unknown"
        return short + " (" + build + ")"
    }

    private func row(_ label: String, _ value: String, systemName: String, color: Color) -> some View {
        HStack(spacing: 12) {
            SettingsIconTile(systemName: systemName, color: color)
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

/// 28pt rounded-square tile with a white SF Symbol, as in iOS Settings. Decorative only.
private struct SettingsIconTile: View {
    let systemName: String
    let color: Color

    var body: some View {
        Image(systemName: systemName)
            .font(Theme.icon(14, weight: .semibold))
            .foregroundStyle(.white)
            .frame(width: 28, height: 28)
            .background(color, in: RoundedRectangle(cornerRadius: Theme.Radius.glyph, style: .continuous))
            .accessibilityHidden(true)
    }
}
