// What the screens show, kept fresh while the app is open.

import Foundation
import SwiftUI

@MainActor
final class AppModel: ObservableObject {
    static let addressKey = "nekoAddress"

    @Published var nodes: [Node] = []
    @Published var status: Status?
    @Published var firmware: FirmwareOverview?
    @Published var rollout: Rollout?
    @Published var me: Me?

    @Published var nodesError: String?
    @Published var statusError: String?
    @Published var firmwareError: String?
    @Published var lastUpdated: Date?

    @Published var notifications: NotificationState = .unknown
    /// The tab shown, and the node open on the Nodes tab, so a tapped
    /// notification can open its node.
    @Published var selectedTab = 0
    @Published var nodePath: [String] = []

    private var polling: Task<Void, Never>?

    var address: String {
        UserDefaults.standard.string(forKey: Self.addressKey) ?? ""
    }

    var client: NekoClient? { NekoClient(address: address) }

    func setAddress(_ address: String) {
        UserDefaults.standard.set(address, forKey: Self.addressKey)
        nodes = []
        status = nil
        firmware = nil
        rollout = nil
        me = nil
        Task {
            await refreshAll()
            await refreshNotifications()  // tell the new address too
        }
    }

    func refreshAll() async {
        async let nodes: Void = refreshNodes()
        async let status: Void = refreshStatus()
        async let firmware: Void = refreshFirmware()
        _ = await (nodes, status, firmware)
    }

    func refreshNodes() async {
        guard let client else { nodesError = NekoError.noServer.localizedDescription; return }
        do {
            nodes = try await client.nodes()
            nodesError = nil
            lastUpdated = Date()
        } catch {
            nodesError = error.localizedDescription
        }
    }

    func refreshStatus() async {
        guard let client else { statusError = NekoError.noServer.localizedDescription; return }
        do {
            async let status = client.status()
            async let me = client.me()
            (self.status, self.me) = try await (status, me)
            statusError = nil
        } catch {
            statusError = error.localizedDescription
        }
    }

    func refreshFirmware() async {
        guard let client else { firmwareError = NekoError.noServer.localizedDescription; return }
        do {
            let overview = try await client.firmware()
            firmware = overview
            rollout = overview.rollout
            firmwareError = nil
        } catch {
            firmwareError = error.localizedDescription
        }
    }

    func refreshRollout() async {
        guard let client else { return }
        if let current = try? await client.rollout() {
            rollout = current
        }
    }

    /// Start a rollout; the caller has asked the user to confirm.
    func startRollout(tag: String) async {
        guard let client else { return }
        do {
            try await client.startRollout(tag: tag)
            firmwareError = nil
            await refreshRollout()
        } catch {
            firmwareError = error.localizedDescription
        }
    }

    /// Refresh every 30 s while the app is in front, and every 5 s while a
    /// rollout is under way.
    func startPolling() {
        polling?.cancel()
        polling = Task {
            await refreshAll()
            var tick = 0
            while !Task.isCancelled {
                try? await Task.sleep(nanoseconds: 5_000_000_000)
                if Task.isCancelled { break }
                tick += 1
                if rollout?.underWay == true {
                    await refreshRollout()
                    if rollout?.underWay != true {
                        // Finished: the plan's "running" versions changed.
                        await refreshFirmware()
                        await refreshNodes()
                    }
                }
                if tick % 6 == 0 {
                    await refreshNodes()
                    await refreshStatus()
                }
            }
        }
    }

    func stopPolling() {
        polling?.cancel()
        polling = nil
    }
}
