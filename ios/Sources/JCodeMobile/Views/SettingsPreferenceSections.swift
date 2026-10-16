import JCodeKit
import SwiftUI

struct SettingsAppearanceSection: View {
    @AppStorage(AppAppearance.storageKey) private var appearance: AppAppearance = .system

    var body: some View {
        Section {
            Picker("Appearance", selection: $appearance) {
                ForEach(AppAppearance.allCases) { option in
                    Text(option.title).tag(option)
                }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .frame(minHeight: 44)
            .listRowBackground(Theme.surface)
        } header: {
            Eyebrow("Appearance")
        } footer: {
            Text("System follows your iPhone's Light or Dark setting.")
                .font(.footnote)
                .foregroundStyle(Theme.textTertiary)
        }
    }
}

struct SettingsNotificationsSection: View {
    @Environment(AppModel.self) private var model
    @AppStorage(AppModel.pushEnabledKey) private var enabled = false
    @AppStorage(AppModel.pushEventsKey) private var eventsRaw = AppModel.defaultPushEvents
    @State private var denied = false

    var body: some View {
        Section {
            Toggle(isOn: Binding(get: { enabled }, set: { setEnabled($0) })) {
                HStack(spacing: 12) {
                    SettingsIconTile(systemName: "bell.badge.fill", color: Theme.error)
                    Text("Push notifications")
                        .font(.subheadline)
                        .foregroundStyle(Theme.textPrimary)
                }
            }
            .tint(Theme.success)
            .frame(minHeight: 44)
            .listRowBackground(Theme.surface)

            ForEach(CloudPushEvent.allCases, id: \.self) { event in
                Toggle(isOn: binding(for: event)) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(event.title)
                            .font(.subheadline)
                            .foregroundStyle(Theme.textPrimary)
                        Text(event.detail)
                            .font(.caption)
                            .foregroundStyle(Theme.textSecondary)
                    }
                }
                .tint(Theme.success)
                .disabled(!enabled)
                .frame(minHeight: 44)
                .listRowBackground(Theme.surface)
            }
        } header: {
            Eyebrow("Notifications")
        } footer: {
            Text(footer)
                .font(.footnote)
                .foregroundStyle(Theme.textTertiary)
        }
        .task(id: model.activeServer?.id) { await model.refreshPushStatus() }
        .onChange(of: eventsRaw) {
            Task { await model.syncPushRegistration() }
        }
    }

    private var footer: String {
        if denied { return "Notifications are turned off for Jcode Cloud in iOS Settings." }
        if model.pushConfigured == false { return "Push isn't set up on this server yet. Add an APNs key to the jcode Cloud API." }
        return "Sent by your jcode Cloud server through Apple Push. Tapping one opens the session."
    }

    private func setEnabled(_ value: Bool) {
        Task {
            if value {
                denied = !(await model.enablePush())
            } else {
                denied = false
                await model.disablePush()
            }
        }
    }

    private func binding(for event: CloudPushEvent) -> Binding<Bool> {
        Binding(
            get: { eventsRaw.split(separator: ",").contains { $0 == event.rawValue } },
            set: { isOn in
                var chosen = Set(eventsRaw.split(separator: ",").map(String.init))
                if isOn { chosen.insert(event.rawValue) } else { chosen.remove(event.rawValue) }
                eventsRaw = CloudPushEvent.allCases.map(\.rawValue).filter(chosen.contains).joined(separator: ",")
            }
        )
    }
}

private extension CloudPushEvent {
    var title: String {
        switch self {
        case .turnFinished: "Turn finished"
        case .turnFailed: "Turn failed"
        case .goal: "Goal met or failed"
        case .sessionStopped: "Session stopped or crashed"
        }
    }

    var detail: String {
        switch self {
        case .turnFinished: "jcode finished replying"
        case .turnFailed: "A turn ended with an error"
        case .goal: "A /goal was met, failed or stopped"
        case .sessionStopped: "The session's worker exited"
        }
    }
}
