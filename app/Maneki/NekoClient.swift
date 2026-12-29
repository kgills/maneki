// Talks to Neko's API over HTTPS, through Tailscale (hub/README.md).
// Tailscale itself says who is asking, so the app sends no password.

import Darwin
import Foundation

enum NekoError: LocalizedError, Equatable {
    case noServer
    case notThroughTailscale
    case notAllowed(String)
    case server(Int, String)
    case network(String)
    case secureConnection
    case unreadable

    var errorDescription: String? {
        switch self {
        case .noServer:
            return "Set Neko's address in Settings."
        case .notThroughTailscale:
            return "Neko did not see a Tailscale login. Is Tailscale on, and is the address Neko's Tailscale one?"
        case .notAllowed(let message):
            return "Neko refused this login: \(message). Allow it in /etc/default/neko-api on the Pi."
        case .server(let code, let message):
            return "Neko answered \(code): \(message)"
        case .network(let message):
            return "Could not reach Neko: \(message). Is Tailscale connected?"
        case .secureConnection:
            return "The secure connection to Neko failed. \(NekoClient.useTheName)"
        case .unreadable:
            return "Neko's answer was not understood. Is the app older than Neko?"
        }
    }
}

struct NekoClient {
    let baseURL: URL
    var session: URLSession = .shared

    static let clientHeader = "X-Neko-Client"
    static var clientName: String {
        let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
        return "maneki-ios/\(version ?? "?")"
    }

    /// The address as typed in Settings, or nil if it is not one.
    init?(address: String, session: URLSession = .shared) {
        var text = address.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.isEmpty { return nil }
        if !text.contains("://") { text = "https://" + text }
        guard let url = URL(string: text), url.host != nil,
              url.scheme == "https" || url.scheme == "http" else { return nil }
        baseURL = url
        self.session = session
    }

    static let useTheName = "Set the address to Neko's full Tailscale name, such as neko-0.example.ts.net, as the Tailscale app shows it."

    /// Why an address cannot work, or nil. `tailscale serve` answers HTTPS
    /// only for the machine's full name: for an IP address iOS sends no
    /// server name (SNI) and the Pi drops the connection, and a short name
    /// does not match the certificate.
    static func addressProblem(_ address: String) -> String? {
        guard let client = NekoClient(address: address), client.baseURL.scheme == "https",
              let host = client.baseURL.host else { return nil }
        if isIPAddress(host) {
            return "That is an IP address. \(useTheName)"
        }
        if !host.contains("."), host != "localhost" {
            return "That is a short name. \(useTheName)"
        }
        return nil
    }

    static func isIPAddress(_ host: String) -> Bool {
        let bare = host.trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
        var v4 = in_addr()
        var v6 = in6_addr()
        return inet_pton(AF_INET, bare, &v4) == 1 || inet_pton(AF_INET6, bare, &v6) == 1
    }

    /// URL errors that mean the TLS handshake or certificate failed.
    static let secureConnectionErrors: Set<URLError.Code> = [
        .secureConnectionFailed, .serverCertificateHasBadDate, .serverCertificateUntrusted,
        .serverCertificateHasUnknownRoot, .serverCertificateNotYetValid,
        .clientCertificateRejected, .clientCertificateRequired,
    ]

    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()

    func me() async throws -> Me { try await get("me") }
    func status() async throws -> Status { try await get("status") }
    func nodes() async throws -> [Node] { try await get("nodes") }
    func firmware() async throws -> FirmwareOverview { try await get("firmware") }
    func rollout() async throws -> Rollout? { try await get("rollout") }

    /// Ask Neko to roll out the release with this tag.
    func startRollout(tag: String) async throws {
        var request = makeRequest("rollout")
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(["tag": tag])
        _ = try await send(request)
    }

    /// Register this phone for Neko's notifications (hub/README.md, Alerts).
    func registerDevice(token: String, environment: String, name: String) async throws {
        var request = makeRequest("devices")
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONEncoder().encode(
            ["token": token, "environment": environment, "name": name]
        )
        _ = try await send(request)
    }

    func get<T: Decodable>(_ path: String) async throws -> T {
        let data = try await send(makeRequest(path))
        do {
            return try Self.decoder.decode(T.self, from: data)
        } catch {
            throw NekoError.unreadable
        }
    }

    func makeRequest(_ path: String) -> URLRequest {
        var request = URLRequest(url: baseURL.appendingPathComponent("api/v1/\(path)"))
        request.timeoutInterval = 20
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.setValue(Self.clientName, forHTTPHeaderField: Self.clientHeader)
        return request
    }

    private func send(_ request: URLRequest) async throws -> Data {
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await session.data(for: request)
        } catch let error as URLError where Self.secureConnectionErrors.contains(error.code) {
            throw NekoError.secureConnection
        } catch {
            throw NekoError.network(error.localizedDescription)
        }
        guard let http = response as? HTTPURLResponse else { throw NekoError.unreadable }
        if (200..<300).contains(http.statusCode) { return data }
        let message = (try? JSONDecoder().decode([String: String].self, from: data))?["error"]
            ?? HTTPURLResponse.localizedString(forStatusCode: http.statusCode)
        switch http.statusCode {
        case 401: throw NekoError.notThroughTailscale
        case 403: throw NekoError.notAllowed(message)
        default: throw NekoError.server(http.statusCode, message)
        }
    }
}
