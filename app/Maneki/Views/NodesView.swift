import SwiftUI

struct NodesView: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        NavigationStack {
            List {
                if let error = model.nodesError {
                    Section { ErrorBanner(message: error) }
                }
                if model.nodes.isEmpty && model.nodesError == nil {
                    MessageView(
                        title: "No nodes yet",
                        message: "Nodes appear when Neko hears them, or when they are in its node list.",
                        systemImage: "sensor"
                    )
                    .listRowBackground(Color.clear)
                }
                ForEach(model.nodes) { node in
                    NavigationLink(value: node.address) {
                        NodeRow(node: node)
                    }
                }
            }
            .navigationTitle("Nodes")
            .navigationDestination(for: String.self) { address in
                if let node = model.nodes.first(where: { $0.address == address }) {
                    NodeDetailView(node: node)
                }
            }
            .refreshable { await model.refreshNodes() }
        }
    }
}

struct NodeRow: View {
    let node: Node

    var body: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 4) {
                Text(node.title).font(.headline)
                HStack(spacing: 6) {
                    if node.quiet {
                        Label(node.ageS == nil ? "Never heard" : "Quiet", systemImage: "exclamationmark.triangle.fill")
                            .foregroundStyle(.orange)
                    }
                    Text(Format.age(seconds: node.ageS))
                        .foregroundStyle(.secondary)
                }
                .font(.caption)
            }
            Spacer()
            VStack(alignment: .trailing, spacing: 4) {
                if let temperature = node.values["temperature_c"] {
                    Text(Format.value("temperature_c", temperature)).font(.title3.monospacedDigit())
                }
                HStack(spacing: 4) {
                    if let voltage = node.values["voltage_v"] {
                        Text(Format.value("voltage_v", voltage))
                    }
                    Image(systemName: "cellularbars", variableValue: Format.signalLevel(node.bestRSSI))
                }
                .font(.caption)
                .foregroundStyle(.secondary)
            }
        }
        .padding(.vertical, 2)
    }
}

struct NodeDetailView: View {
    let node: Node

    var body: some View {
        List {
            Section("Last report") {
                LabeledContent("Heard", value: Format.age(seconds: node.ageS))
                if let time = Format.dateTime(node.lastHeard) {
                    LabeledContent("At", value: time)
                }
                ForEach(Format.sortedValues(node.values), id: \.0) { key, value in
                    LabeledContent(Format.valueName(key), value: Format.value(key, value))
                }
                if let packet = node.packetId {
                    LabeledContent("Packet", value: String(packet))
                }
            }
            if !node.receptions.isEmpty {
                Section("Heard by") {
                    ForEach(node.receptions, id: \.listener) { reception in
                        LabeledContent {
                            Text(Format.signal(reception.rssi))
                        } label: {
                            Label(reception.listener, systemImage: reception.listenerOnline ? "dot.radiowaves.left.and.right" : "wifi.slash")
                        }
                    }
                }
            }
            Section("Node") {
                LabeledContent("Address", value: node.address)
                LabeledContent("Firmware", value: node.firmware ?? "–")
                LabeledContent("Variant", value: node.variant ?? "not in the node list")
                if node.test {
                    LabeledContent("Test node", value: "Gets pre-releases")
                }
            }
        }
        .navigationTitle(node.title)
        .navigationBarTitleDisplayMode(.inline)
    }
}
