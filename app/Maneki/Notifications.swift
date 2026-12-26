// Notifications from Neko (hub/README.md, Alerts): asking for permission,
// giving Neko this phone's push token, and opening the node a tapped
// notification is about.

import SwiftUI
import UIKit
import UserNotifications

enum NotificationState: Equatable {
    case unknown  // not checked yet
    case off  // never asked
    case denied  // turned off in iOS Settings
    case registering
    case registered(Date)
    case failed(String)
}

/// Where Apple's push service sends to: Xcode builds get sandbox tokens,
/// TestFlight and App Store builds production ones.
enum PushEnvironment {
    static var current: String {
        #if DEBUG
        return "sandbox"
        #else
        return "production"
        #endif
    }
}

extension Data {
    /// The device token as Neko wants it.
    var hexString: String { map { String(format: "%02x", $0) }.joined() }
}

final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    /// Set by ManekiApp when the window appears.
    weak var model: AppModel?

    func application(
        _ application: UIApplication,
        didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil
    ) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        return true
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        Task { @MainActor in await model?.sendPushToken(deviceToken.hexString) }
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        Task { @MainActor in model?.notifications = .failed(error.localizedDescription) }
    }

    /// Show Neko's notifications even while the app is open.
    func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        [.banner, .list, .sound]
    }

    /// A tap opens the node the notification is about.
    func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse
    ) async {
        let address = response.notification.request.content.userInfo["address"] as? String
        await MainActor.run { model?.open(nodeAddress: address) }
    }
}

extension AppModel {
    /// Check the permission and, if given, (re)register with Neko. Run at
    /// each start: the token can change, and so can Neko's address.
    func refreshNotifications() async {
        let settings = await UNUserNotificationCenter.current().notificationSettings()
        switch settings.authorizationStatus {
        case .notDetermined:
            notifications = .off
        case .denied:
            notifications = .denied
        default:
            registerForPush()
        }
    }

    /// Ask for permission (the user tapped "Turn on"), then register.
    func enableNotifications() async {
        do {
            let granted = try await UNUserNotificationCenter.current()
                .requestAuthorization(options: [.alert, .sound, .badge])
            if granted {
                registerForPush()
            } else {
                notifications = .denied
            }
        } catch {
            notifications = .failed(error.localizedDescription)
        }
    }

    private func registerForPush() {
        guard client != nil else { notifications = .failed(NekoError.noServer.localizedDescription); return }
        notifications = .registering
        // The token comes back through AppDelegate.
        UIApplication.shared.registerForRemoteNotifications()
    }

    func sendPushToken(_ token: String) async {
        guard let client else { notifications = .failed(NekoError.noServer.localizedDescription); return }
        do {
            try await client.registerDevice(
                token: token,
                environment: PushEnvironment.current,
                name: UIDevice.current.name
            )
            notifications = .registered(Date())
        } catch {
            notifications = .failed(error.localizedDescription)
        }
    }

    func open(nodeAddress: String?) {
        selectedTab = 0
        if let nodeAddress {
            nodePath = [nodeAddress]
        }
    }
}
