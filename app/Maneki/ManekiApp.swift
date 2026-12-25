// Maneki: the iPhone app for Neko (docs/architecture.md, User interface).

import SwiftUI

@main
struct ManekiApp: App {
    @StateObject private var model = AppModel()
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(model)
                .onChange(of: scenePhase) { phase in
                    if phase == .active {
                        model.startPolling()
                    } else {
                        model.stopPolling()
                    }
                }
        }
    }
}

struct RootView: View {
    @EnvironmentObject private var model: AppModel
    @State private var tab = 0

    var body: some View {
        TabView(selection: $tab) {
            NodesView()
                .tabItem { Label("Nodes", systemImage: "sensor") }
                .tag(0)
            FirmwareView()
                .tabItem { Label("Firmware", systemImage: "arrow.down.circle") }
                .tag(1)
            StatusView()
                .tabItem { Label("Neko", systemImage: "server.rack") }
                .tag(2)
        }
        .onAppear {
            // `-initialTab N` on the command line, for screenshots.
            tab = UserDefaults.standard.integer(forKey: "initialTab")
            if model.client == nil { tab = 2 }
        }
    }
}

/// A message for an empty or failed screen (iOS 16 has no
/// ContentUnavailableView).
struct MessageView: View {
    let title: String
    let message: String
    var systemImage = "exclamationmark.triangle"

    var body: some View {
        VStack(spacing: 12) {
            Image(systemName: systemImage)
                .font(.largeTitle)
                .foregroundStyle(.secondary)
            Text(title).font(.headline)
            Text(message)
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .padding()
        .frame(maxWidth: .infinity)
    }
}

/// An error under a list, kept small so the data stays visible.
struct ErrorBanner: View {
    let message: String

    var body: some View {
        Label(message, systemImage: "exclamationmark.triangle.fill")
            .font(.footnote)
            .foregroundStyle(.orange)
    }
}
