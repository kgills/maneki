import SwiftUI

struct StatusView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        NavigationStack {
            List {
                if model.client == nil {
                    Section {
                        MessageView(
                            title: "Connect to Neko",
                            message: "Turn on Tailscale, then enter Neko's Tailscale address in Settings.",
                            systemImage: "network"
                        )
                    }
                } else if let error = model.statusError {
                    Section { ErrorBanner(message: error) }
                }
                if let status = model.status {
                    Section("Listeners") {
                        if status.listeners.isEmpty {
                            Text("None has reported yet").foregroundStyle(.secondary)
                        }
                        ForEach(status.listeners) { listener in
                            LabeledContent {
                                if let since = Format.age(since: listener.since) {
                                    Text("\(listener.online ? "online" : "offline") since \(since)")
                                }
                            } label: {
                                Label {
                                    Text(listener.id)
                                } icon: {
                                    Image(systemName: "circle.fill")
                                        .foregroundStyle(listener.online ? .green : .red)
                                }
                            }
                        }
                    }
                    Section("Backup") {
                        if let backup = status.backup {
                            let result = Format.backupResult(backup.result)
                            LabeledContent("Last run", value: Format.age(since: backup.finished) ?? backup.finished)
                            LabeledContent("Result") {
                                Text(result.text)
                                    .foregroundStyle(result.ok == false ? .red : result.ok == true ? .green : .secondary)
                            }
                            if result.ok == false {
                                Text("Its messages: journalctl -u neko-backup on the Pi.")
                                    .font(.footnote)
                                    .foregroundStyle(.secondary)
                            }
                        } else {
                            Text("No backup has run").foregroundStyle(.secondary)
                        }
                    }
                    Section("Neko") {
                        LabeledContent("Version", value: status.neko.version)
                        if let me = model.me {
                            LabeledContent("Signed in as", value: me.name ?? me.login)
                        }
                    }
                }
                if model.client != nil {
                    NotificationsSection()
                }
                Section {
                    NavigationLink("Settings") { SettingsView() }
                } footer: {
                    if let updated = model.lastUpdated {
                        Text("Updated \(updated.formatted(date: .omitted, time: .standard))")
                    }
                }
            }
            .navigationTitle("Neko")
            .refreshable { await model.refreshStatus() }
        }
    }
}

struct SettingsView: View {
    @EnvironmentObject private var model: AppModel
    @State private var address = ""
    @State private var testing = false
    @State private var result: String?

    var body: some View {
        Form {
            Section {
                TextField("neko-0.example.ts.net", text: $address)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .keyboardType(.URL)
                Button("Save") {
                    model.setAddress(address)
                    result = nil
                }
                .disabled(NekoClient(address: address) == nil || address == model.address)
            } header: {
                Text("Neko's address")
            } footer: {
                VStack(alignment: .leading, spacing: 6) {
                    if let problem = NekoClient.addressProblem(address) {
                        Label(problem, systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(.orange)
                    }
                    Text("Neko's Tailscale address, as `tailscale serve status` shows it on the Pi. The phone needs Tailscale on and signed in to the same account.")
                }
            }
            Section {
                Button(testing ? "Testing…" : "Test connection") {
                    Task { await test() }
                }
                .disabled(testing || NekoClient(address: address) == nil)
                if let result {
                    Text(result).font(.footnote)
                }
            }
        }
        .navigationTitle("Settings")
        .onAppear { address = model.address }
    }

    private func test() async {
        guard let client = NekoClient(address: address) else { return }
        testing = true
        defer { testing = false }
        do {
            let me = try await client.me()
            result = "Connected as \(me.login)."
        } catch {
            result = error.localizedDescription
        }
    }
}

struct NotificationsSection: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        Section {
            switch model.notifications {
            case .unknown:
                Text("Checking…").foregroundStyle(.secondary)
            case .off:
                Button("Turn on notifications") {
                    Task { await model.enableNotifications() }
                }
            case .denied:
                Text("Turned off for Maneki in iOS Settings.")
                Button("Open Settings") {
                    if let url = URL(string: UIApplication.openSettingsURLString) {
                        UIApplication.shared.open(url)
                    }
                }
            case .registering:
                Text("Registering with Neko…").foregroundStyle(.secondary)
            case .registered:
                Label("On", systemImage: "bell.fill")
            case .failed(let message):
                ErrorBanner(message: message)
                Button("Try again") {
                    Task { await model.refreshNotifications() }
                }
            }
        } header: {
            Text("Notifications")
        } footer: {
            Text("Neko sends them when a node is outside its temperature limits, goes quiet or has a low battery, and when Neko restarts.")
        }
    }
}
