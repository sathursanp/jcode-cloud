import Foundation
import JCodeKit
import UIKit
import UserNotifications

/// APNs registration. The token is registered with the active server only; switching
/// servers moves the registration, and turning push off removes it.
@MainActor
extension AppModel {
    nonisolated static let pushEnabledKey = "jcode.push.enabled"
    nonisolated static let pushEventsKey = "jcode.push.events"
    nonisolated static let pushTokenKey = "jcode.push.token"
    nonisolated static let pushServerKey = "jcode.push.server"
    nonisolated static let defaultPushEvents = CloudPushEvent.allCases.map(\.rawValue).joined(separator: ",")

    static var pushEnvironment: CloudPushEnvironment {
        #if DEBUG
        .sandbox
        #else
        .production
        #endif
    }

    var pushEnabled: Bool { UserDefaults.standard.bool(forKey: Self.pushEnabledKey) }

    var pushEvents: [CloudPushEvent] {
        let raw = UserDefaults.standard.string(forKey: Self.pushEventsKey) ?? Self.defaultPushEvents
        let chosen = Set(raw.split(separator: ",").map(String.init))
        return CloudPushEvent.allCases.filter { chosen.contains($0.rawValue) }
    }

    /// Asks for permission, then for a device token. Returns false when the user declined.
    func enablePush() async -> Bool {
        let center = UNUserNotificationCenter.current()
        let granted = (try? await center.requestAuthorization(options: [.alert, .sound, .badge])) ?? false
        UserDefaults.standard.set(granted, forKey: Self.pushEnabledKey)
        if granted { UIApplication.shared.registerForRemoteNotifications() }
        return granted
    }

    func disablePush() async {
        UserDefaults.standard.set(false, forKey: Self.pushEnabledKey)
        await unregisterPushEverywhere()
    }

    /// Called at launch: refresh the token if push is on and still allowed.
    func refreshPushTokenIfEnabled() async {
        guard pushEnabled else { return }
        let settings = await UNUserNotificationCenter.current().notificationSettings()
        guard settings.authorizationStatus == .authorized || settings.authorizationStatus == .provisional else { return }
        UIApplication.shared.registerForRemoteNotifications()
    }

    func didReceivePushToken(_ deviceToken: Data) {
        let token = deviceToken.map { String(format: "%02x", $0) }.joined()
        UserDefaults.standard.set(token, forKey: Self.pushTokenKey)
        Task { await syncPushRegistration() }
    }

    /// Registers the token and chosen events with the active server, moving it off the
    /// previously registered server when that differs.
    func syncPushRegistration() async {
        guard pushEnabled, let token = UserDefaults.standard.string(forKey: Self.pushTokenKey) else { return }
        guard let server = activeServer else { return }
        let previousID = UserDefaults.standard.string(forKey: Self.pushServerKey)
        if let previousID, previousID != server.id,
            let previous = servers.first(where: { $0.id == previousID })
        {
            try? await CloudAPIClient(gateway: previous.gateway, bearerToken: previous.token).unregisterPushDevice(token: token)
        }
        do {
            let device = try await CloudAPIClient(gateway: server.gateway, bearerToken: server.token).registerPushDevice(
                token: token, environment: Self.pushEnvironment, events: pushEvents)
            UserDefaults.standard.set(server.id, forKey: Self.pushServerKey)
            pushConfigured = device.configured
        } catch {
            pushConfigured = nil
        }
    }

    func refreshPushStatus() async {
        guard let client = cloudClient else { return }
        pushConfigured = (try? await client.pushStatus())?.configured
    }

    /// Removes the registration from the server it was made with, if any.
    func unregisterPush(from credential: ServerCredential) async {
        guard UserDefaults.standard.string(forKey: Self.pushServerKey) == credential.id,
            let token = UserDefaults.standard.string(forKey: Self.pushTokenKey)
        else { return }
        try? await CloudAPIClient(gateway: credential.gateway, bearerToken: credential.token).unregisterPushDevice(token: token)
        UserDefaults.standard.removeObject(forKey: Self.pushServerKey)
    }

    private func unregisterPushEverywhere() async {
        guard let id = UserDefaults.standard.string(forKey: Self.pushServerKey),
            let server = servers.first(where: { $0.id == id })
        else { return }
        await unregisterPush(from: server)
    }

    /// Opens the session a tapped notification is about.
    func openPushedSession(_ sessionID: String) {
        guard !sessionID.isEmpty else { return }
        switchSession(sessionID)
    }

    /// Banners stay quiet for the session already open in Chat.
    func shouldPresentPush(for sessionID: String?) -> Bool {
        !(selectedTab == .chat && sessionID != nil && session.sessionID == sessionID)
    }
}
