import UIKit
import UserNotifications

/// Owns the app model so APNs callbacks and notification taps can reach it.
@MainActor
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    private(set) lazy var model = AppModel()

    func application(
        _ application: UIApplication,
        didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil
    ) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        Task { await model.refreshPushTokenIfEnabled() }
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        model.didReceivePushToken(deviceToken)
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        model.pushConfigured = nil
    }

    // Completion-handler forms, finished on the main actor: the async forms let Swift call
    // UIKit's completion off the main thread, which trips a UIKit assertion and aborts on tap.
    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification,
        withCompletionHandler completionHandler: @escaping @Sendable (UNNotificationPresentationOptions) -> Void
    ) {
        let sessionID = notification.request.content.userInfo["session_id"] as? String
        Task { @MainActor in
            completionHandler(model.shouldPresentPush(for: sessionID) ? [.banner, .list, .sound] : [])
        }
    }

    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse,
        withCompletionHandler completionHandler: @escaping @Sendable () -> Void
    ) {
        let sessionID = response.notification.request.content.userInfo["session_id"] as? String
        Task { @MainActor in
            if let sessionID { model.openPushedSession(sessionID) }
            completionHandler()
        }
    }
}
