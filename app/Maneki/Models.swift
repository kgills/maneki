// The JSON that Neko's API answers (hub/README.md, "API and Tailscale").
// Property names follow the API's snake_case through the decoder's
// .convertFromSnakeCase.

import Foundation

/// A value in a node's report: a number, text or true/false.
enum ReportValue: Decodable, Equatable {
    case number(Double)
    case text(String)
    case bool(Bool)

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if let bool = try? container.decode(Bool.self) {
            self = .bool(bool)
        } else if let number = try? container.decode(Double.self) {
            self = .number(number)
        } else {
            self = .text(try container.decode(String.self))
        }
    }
}

struct Reception: Decodable, Equatable, Hashable {
    let listener: String
    let rssi: Int?
    let listenerOnline: Bool
}

struct Node: Decodable, Equatable, Identifiable {
    let address: String
    let name: String?
    let variant: String?
    let test: Bool
    /// Neko notifies outside these (°C); nil for no limit. Older Neko
    /// versions leave them out.
    let temperatureMin: Double?
    let temperatureMax: Double?
    let listed: Bool
    let lastHeard: String?
    let ageS: Int?
    let quiet: Bool
    let firmware: String?
    let packetId: Int?
    let values: [String: ReportValue]
    let receptions: [Reception]

    var id: String { address }
    var title: String { name ?? address }

    var temperature: Double? {
        if case .number(let t) = values["temperature_c"] { return t }
        return nil
    }

    /// The last temperature is outside the node's limits.
    var outsideLimits: Bool {
        guard let t = temperature else { return false }
        if let max = temperatureMax, t > max { return true }
        if let min = temperatureMin, t < min { return true }
        return false
    }

    /// The strongest signal any listener heard the last report at.
    var bestRSSI: Int? { receptions.compactMap(\.rssi).max() }
}

struct Listener: Decodable, Equatable, Identifiable {
    let id: String
    let online: Bool
    let since: String?
}

struct Backup: Decodable, Equatable {
    let finished: String
    let result: String?
}

struct NekoInfo: Decodable, Equatable {
    let version: String
    let apiStarted: String
}

struct Status: Decodable, Equatable {
    let neko: NekoInfo
    let listeners: [Listener]
    let backup: Backup?
}

struct Me: Decodable, Equatable {
    let login: String
    let name: String?
}

struct Release: Decodable, Equatable, Identifiable {
    let tag: String
    let prerelease: Bool
    let published: String?
    let url: String?
    let notes: String

    var id: String { tag }
}

struct PlanNode: Decodable, Equatable, Identifiable {
    let address: String
    let name: String?
    let variant: String
    let test: Bool
    let action: String  // "send", "current" or "skip"
    let reason: String?
    let running: String?

    var id: String { address }
    var title: String { name ?? address }
    var sends: Bool { action == "send" }
    var current: Bool { action == "current" }
}

struct Plan: Decodable, Equatable {
    let tag: String
    let prerelease: Bool
    let nodes: [PlanNode]

    var sendCount: Int { nodes.filter(\.sends).count }
}

struct RolloutNode: Decodable, Equatable, Identifiable {
    let address: String
    let name: String?
    let variant: String?
    let test: Bool?
    let state: String  // waiting, working, updated, already, skipped, failed
    let detail: String?

    var id: String { address }
    var title: String { name ?? address }
}

struct Rollout: Decodable, Equatable {
    let state: String  // requested, running, done, failed, interrupted, unknown
    let tag: String?
    let prerelease: Bool?
    let requestedBy: String?
    let started: String?
    let finished: String?
    let error: String?
    let nodes: [RolloutNode]

    var underWay: Bool { state == "requested" || state == "running" }

    enum CodingKeys: String, CodingKey {
        case state, tag, prerelease, requestedBy, started, finished, error, nodes
    }

    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        state = try c.decode(String.self, forKey: .state)
        tag = try c.decodeIfPresent(String.self, forKey: .tag)
        prerelease = try c.decodeIfPresent(Bool.self, forKey: .prerelease)
        requestedBy = try c.decodeIfPresent(String.self, forKey: .requestedBy)
        started = try c.decodeIfPresent(String.self, forKey: .started)
        finished = try c.decodeIfPresent(String.self, forKey: .finished)
        error = try c.decodeIfPresent(String.self, forKey: .error)
        nodes = try c.decodeIfPresent([RolloutNode].self, forKey: .nodes) ?? []
    }
}

struct FirmwareOverview: Decodable, Equatable {
    let releases: [Release]
    let newest: Plan?
    let error: String?
    let rollout: Rollout?
}

/// Times in the API are UTC, as 2026-12-24T22:18:01Z.
enum APIDate {
    private static let formatter: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f
    }()

    static func parse(_ text: String?) -> Date? {
        guard let text else { return nil }
        return formatter.date(from: text)
    }
}
