import JCodeKit
import SwiftUI

struct SettingsAccountSection: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Section {
            row("Signed in as", model.account?.username ?? "Loading", systemName: "person.crop.circle", color: Theme.accent)
            row("Server", model.activeServer?.gateway.cloudBaseURL.absoluteString ?? "unknown", systemName: "server.rack", color: Theme.graphViolet)
            if let account = model.account {
                usageRow("Tokens today", used: account.usage.day.total, cap: account.caps.dailyTokens)
                usageRow("Tokens this month", used: account.usage.month.total, cap: account.caps.monthlyTokens)
            }
            Button(role: .destructive) {
                Task { await model.signOut() }
            } label: {
                Text("Log out of this device")
                    .font(.subheadline.weight(.medium))
                    .frame(minHeight: 44, alignment: .leading)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .foregroundStyle(Theme.error)
            .listRowBackground(Theme.surface)
            .accessibilityHint("Revokes this device's sign-in and returns to the sign-in screen")
        } header: {
            Eyebrow("Account")
        } footer: {
            Text("Logging out revokes this device's token. Other devices stay signed in.")
                .font(.footnote)
                .foregroundStyle(Theme.textTertiary)
        }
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

    /// Tokens used in a period against its cap. A nil cap is unlimited.
    private func usageRow(_ label: String, used: Int, cap: Int?) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 12) {
                Text(label)
                    .font(.subheadline)
                    .foregroundStyle(Theme.textPrimary)
                Spacer(minLength: 8)
                Text(usageText(used: used, cap: cap))
                    .font(Theme.mono(12))
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(1)
            }
            if let cap, cap > 0 {
                ProgressView(value: Double(min(used, cap)), total: Double(cap))
                    .tint(used >= cap ? Theme.error : Theme.accent)
            }
        }
        .padding(.vertical, 4)
        .listRowBackground(Theme.surface)
        .accessibilityElement(children: .combine)
    }

    private func usageText(used: Int, cap: Int?) -> String {
        guard let cap else { return "\(used.formatted()) · no cap" }
        return "\(used.formatted()) of \(cap.formatted())"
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
