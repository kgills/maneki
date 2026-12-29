import SwiftUI

struct FirmwareView: View {
    @EnvironmentObject private var model: AppModel
    @State private var confirming: Plan?

    var body: some View {
        NavigationStack {
            List {
                if let error = model.firmwareError {
                    Section { ErrorBanner(message: error) }
                }
                if let error = model.firmware?.error {
                    Section { ErrorBanner(message: error) }
                }
                if let rollout = model.rollout {
                    RolloutSection(rollout: rollout)
                }
                if let plan = model.firmware?.newest {
                    newestSection(plan)
                } else if model.firmware != nil {
                    MessageView(title: "No release yet", message: "Firmware releases appear here once published on GitHub.", systemImage: "shippingbox")
                        .listRowBackground(Color.clear)
                }
                if let releases = model.firmware?.releases, !releases.isEmpty {
                    Section("Releases") {
                        ForEach(releases) { release in
                            NavigationLink {
                                ReleaseView(release: release)
                            } label: {
                                ReleaseRow(release: release)
                            }
                        }
                    }
                }
            }
            .navigationTitle("Firmware")
            .refreshable { await model.refreshFirmware() }
            .confirmationDialog(
                confirming.map { "Roll out \($0.tag)?" } ?? "",
                isPresented: Binding(get: { confirming != nil }, set: { if !$0 { confirming = nil } }),
                titleVisibility: .visible,
                presenting: confirming
            ) { plan in
                Button("Roll out to \(plan.sendCount) node\(plan.sendCount == 1 ? "" : "s")") {
                    Task { await model.startRollout(tag: plan.tag) }
                }
                Button("Cancel", role: .cancel) {}
            } message: { plan in
                Text(confirmText(plan))
            }
        }
    }

    private func newestSection(_ plan: Plan) -> some View {
        Section {
            ForEach(plan.nodes) { node in
                PlanRow(node: node)
            }
            // Only a real button when there is something to send: iOS 26
            // and later do not dim a disabled list button, so it would look
            // tappable and do nothing.
            if model.rollout?.underWay == true {
                Label("A rollout is under way", systemImage: "hourglass")
                    .foregroundStyle(.secondary)
            } else if plan.sendCount == 0 {
                Label("No node needs \(plan.tag)", systemImage: "checkmark.circle")
                    .foregroundStyle(.secondary)
            } else {
                Button {
                    confirming = plan
                } label: {
                    Label("Roll out \(plan.tag) to \(plan.sendCount) node\(plan.sendCount == 1 ? "" : "s")", systemImage: "arrow.down.circle.fill")
                }
            }
        } header: {
            HStack {
                Text("Newest: \(plan.tag)")
                if plan.prerelease { PrereleaseBadge() }
            }
            .textCase(nil)
        } footer: {
            if plan.prerelease {
                Text("A pre-release goes only to test nodes. Clear its pre-release flag on GitHub once tested to send it to every node.")
            }
        }
    }

    private func confirmText(_ plan: Plan) -> String {
        let names = plan.nodes.filter(\.sends).map(\.title).joined(separator: ", ")
        let kind = plan.prerelease ? "pre-release, test nodes only" : "release"
        return "\(plan.tag) (\(kind)) to: \(names). Each node takes about ten minutes, one after another; Neko misses other nodes' reports for a minute at a time meanwhile."
    }
}

struct PrereleaseBadge: View {
    var body: some View {
        Text("Pre-release")
            .font(.caption2.bold())
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(.orange.opacity(0.2), in: Capsule())
            .foregroundStyle(.orange)
    }
}

struct PlanRow: View {
    let node: PlanNode

    var body: some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 4) {
                    Text(node.title)
                    if node.test {
                        Text("test").font(.caption2).foregroundStyle(.secondary)
                    }
                }
                Text(node.reason ?? "\(node.variant), running \(node.running ?? "unknown")")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            Image(systemName: node.sends ? "arrow.down.circle" : node.current ? "checkmark.circle" : "minus.circle")
                .foregroundStyle(node.sends ? Color.accentColor : node.current ? .green : .secondary)
        }
    }
}

struct RolloutSection: View {
    let rollout: Rollout

    var body: some View {
        let (label, icon, color) = Format.rolloutState(rollout.state)
        Section {
            ForEach(rollout.nodes) { node in
                let (state, nodeIcon, nodeColor) = Format.rolloutState(node.state)
                VStack(alignment: .leading, spacing: 2) {
                    HStack {
                        Text(node.title)
                        Spacer()
                        Label(state, systemImage: nodeIcon)
                            .labelStyle(.titleAndIcon)
                            .font(.caption)
                            .foregroundStyle(nodeColor)
                    }
                    if let detail = node.detail, node.state != "skipped" {
                        Text(detail).font(.caption).foregroundStyle(.secondary)
                    }
                }
            }
            if let error = rollout.error {
                Text(error).font(.footnote).foregroundStyle(.red)
            }
        } header: {
            HStack {
                Label("Rollout \(rollout.tag ?? "")", systemImage: icon)
                Spacer()
                Text(label).foregroundStyle(color)
            }
            .textCase(nil)
        } footer: {
            VStack(alignment: .leading) {
                if let started = Format.dateTime(rollout.started) {
                    Text("Started \(started)\(rollout.requestedBy.map { " by \($0)" } ?? "")")
                }
                if let finished = Format.dateTime(rollout.finished) {
                    Text("Finished \(finished)")
                }
            }
        }
    }
}

struct ReleaseRow: View {
    let release: Release

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack {
                Text(release.tag).font(.body.monospaced())
                if release.prerelease { PrereleaseBadge() }
            }
            if let published = Format.dateTime(release.published) {
                Text(published).font(.caption).foregroundStyle(.secondary)
            }
        }
    }
}

struct ReleaseView: View {
    let release: Release

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    if release.prerelease { PrereleaseBadge() }
                    if let published = Format.dateTime(release.published) {
                        Text(published).foregroundStyle(.secondary)
                    }
                }
                Text(release.notes.isEmpty ? "No release notes." : release.notes)
                    .font(.callout)
                    .textSelection(.enabled)
                if let url = release.url.flatMap(URL.init(string:)) {
                    Link("Open on GitHub", destination: url)
                }
            }
            .padding()
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .navigationTitle(release.tag)
        .navigationBarTitleDisplayMode(.inline)
    }
}
