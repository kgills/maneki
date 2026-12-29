import XCTest
@testable import Maneki

private func fixture(_ name: String) throws -> Data {
    let bundle = Bundle(for: StubProtocol.self)
    let url = try XCTUnwrap(bundle.url(forResource: name, withExtension: "json"), "no fixture \(name)")
    return try Data(contentsOf: url)
}

private func decode<T: Decodable>(_ type: T.Type, _ name: String) throws -> T {
    try NekoClient.decoder.decode(type, from: fixture(name))
}

final class DecodingTests: XCTestCase {
    func testNodes() throws {
        let nodes = try decode([Node].self, "nodes")
        XCTAssertEqual(nodes.count, 2)
        let lamp = nodes[0]
        XCTAssertTrue(lamp.quiet)
        XCTAssertNil(lamp.ageS)
        XCTAssertNil(lamp.bestRSSI)
        let desk = nodes[1]
        XCTAssertEqual(desk.title, "desk")
        XCTAssertEqual(desk.ageS, 53)
        XCTAssertEqual(desk.firmware, "0.1.0")
        XCTAssertEqual(desk.values["temperature_c"], .number(21.5))
        XCTAssertEqual(desk.receptions[0], Reception(listener: "neko-0", rssi: -72, listenerOnline: true))
        XCTAssertEqual(desk.bestRSSI, -72)
        XCTAssertNotNil(APIDate.parse(desk.lastHeard))
        // Limits: the lamp's are left out (an older Neko), the desk's given.
        XCTAssertNil(lamp.temperatureMax)
        XCTAssertFalse(lamp.outsideLimits)
        XCTAssertEqual(desk.temperatureMin, 15)
        XCTAssertEqual(desk.temperatureMax, 21)
        XCTAssertTrue(desk.outsideLimits)  // 21.5 °C
    }

    func testLimitsText() {
        XCTAssertEqual(Format.limits(min: 15, max: 27), "15–27 °C")
        XCTAssertEqual(Format.limits(min: nil, max: 27.5), "above 27.5 °C")
        XCTAssertEqual(Format.limits(min: -5, max: nil), "below -5 °C")
        XCTAssertNil(Format.limits(min: nil, max: nil))
    }

    func testTokenHex() {
        XCTAssertEqual(Data([0x00, 0xab, 0x10]).hexString, "00ab10")
    }

    func testStatus() throws {
        let status = try decode(Status.self, "status")
        XCTAssertEqual(status.neko.version, "0.1.0")
        XCTAssertEqual(status.listeners, [Listener(id: "neko-0", online: true, since: nil)])
        XCTAssertEqual(status.backup?.result, "success")
        XCTAssertNil(try decode(Status.self, "status-no-backup").backup)
    }

    func testFirmware() throws {
        let firmware = try decode(FirmwareOverview.self, "firmware")
        XCTAssertEqual(firmware.releases.first?.tag, "fw-v0.1.0")
        let plan = try XCTUnwrap(firmware.newest)
        XCTAssertTrue(plan.prerelease)
        XCTAssertEqual(plan.sendCount, 0)
        XCTAssertTrue(plan.nodes[0].current)
        XCTAssertFalse(plan.nodes[0].sends)
        XCTAssertEqual(plan.nodes[1].title, "D0:11:22:33:44:66")
        XCTAssertEqual(plan.nodes[1].reason, "pre-release: test nodes only")
        let rollout = try XCTUnwrap(firmware.rollout)
        XCTAssertTrue(rollout.underWay)
        XCTAssertEqual(rollout.requestedBy, "me@example.com")
        XCTAssertEqual(rollout.nodes.first?.state, "working")
    }

    func testFirmwareWhenGitHubIsDown() throws {
        let firmware = try decode(FirmwareOverview.self, "firmware-github-down")
        XCTAssertNil(firmware.newest)
        XCTAssertNotNil(firmware.error)
        XCTAssertNil(firmware.rollout)
    }

    func testRolloutStates() throws {
        let requested = try decode(Rollout.self, "rollout-requested")
        XCTAssertTrue(requested.underWay)
        XCTAssertEqual(requested.nodes, [])
        let unknown = try decode(Rollout.self, "rollout-unknown")
        XCTAssertFalse(unknown.underWay)
        XCTAssertEqual(unknown.error, "status file unreadable")
        XCTAssertNil(try NekoClient.decoder.decode(Rollout?.self, from: Data("null".utf8)))
    }
}

final class FormatTests: XCTestCase {
    func testAge() {
        XCTAssertEqual(Format.age(seconds: nil), "never heard")
        XCTAssertEqual(Format.age(seconds: 45), "45 s ago")
        XCTAssertEqual(Format.age(seconds: 185), "3 min ago")
        XCTAssertEqual(Format.age(seconds: 7200), "2 h ago")
        XCTAssertEqual(Format.age(seconds: 5 * 86400), "5 days ago")
        let now = try! XCTUnwrap(APIDate.parse("2026-12-24T22:19:01Z"))
        XCTAssertEqual(Format.age(since: "2026-12-24T22:18:01Z", now: now), "1 min ago")
        XCTAssertNil(Format.age(since: nil))
    }

    func testValues() {
        XCTAssertEqual(Format.value("temperature_c", .number(21.5)), "21.5 °C")
        XCTAssertEqual(Format.value("voltage_v", .number(4.375)), "4.38 V")
        XCTAssertEqual(Format.value("battery_low", .number(0)), "No")
        XCTAssertEqual(Format.value("packet_count", .number(12)), "12")
        XCTAssertEqual(Format.valueName("voltage_v"), "Supply")
        let sorted = Format.sortedValues(["voltage_v": .number(4), "zeta": .number(1), "temperature_c": .number(20)])
        XCTAssertEqual(sorted.map(\.0), ["temperature_c", "voltage_v", "zeta"])
    }

    func testBackupResult() {
        XCTAssertEqual(Format.backupResult("success").text, "Succeeded")
        XCTAssertEqual(Format.backupResult("success").ok, true)
        XCTAssertEqual(Format.backupResult("exit-code").text, "Failed")
        XCTAssertEqual(Format.backupResult("exit-code").ok, false)
        XCTAssertEqual(Format.backupResult("start-limit-hit").text, "Failed (start-limit-hit)")
        XCTAssertNil(Format.backupResult(nil).ok)
    }

    func testSignalLevel() {
        XCTAssertEqual(Format.signalLevel(-60), 1)
        XCTAssertEqual(Format.signalLevel(-85), 0.33)
        XCTAssertEqual(Format.signalLevel(nil), 0)
    }
}

/// Answers requests from a table instead of the network.
final class StubProtocol: URLProtocol {
    static var answers: [String: (Int, Data)] = [:]
    static var failures: [String: URLError.Code] = [:]
    static var requests: [URLRequest] = []

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        Self.requests.append(request)
        let path = request.url?.path ?? ""
        if let failure = Self.failures[path] {
            client?.urlProtocol(self, didFailWithError: URLError(failure))
            return
        }
        let (code, data) = Self.answers[path] ?? (404, Data(#"{"error": "no such endpoint"}"#.utf8))
        let response = HTTPURLResponse(url: request.url!, statusCode: code, httpVersion: nil, headerFields: nil)!
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: data)
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

final class ClientTests: XCTestCase {
    var client: NekoClient!

    override func setUp() {
        StubProtocol.answers = [:]
        StubProtocol.requests = []
        StubProtocol.failures = [:]
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [StubProtocol.self]
        client = NekoClient(address: "neko-0.example.ts.net", session: URLSession(configuration: configuration))
    }

    func testAddress() {
        XCTAssertEqual(NekoClient(address: " neko-0.example.ts.net ")?.baseURL.absoluteString, "https://neko-0.example.ts.net")
        XCTAssertEqual(NekoClient(address: "http://localhost:8081")?.baseURL.absoluteString, "http://localhost:8081")
        XCTAssertNil(NekoClient(address: ""))
        XCTAssertNil(NekoClient(address: "ftp://neko"))
    }

    func testGetSendsTheClientHeader() async throws {
        StubProtocol.answers["/api/v1/me"] = (200, try fixture("me"))
        let me = try await client.me()
        XCTAssertEqual(me.login, "me@example.com")
        let request = try XCTUnwrap(StubProtocol.requests.first)
        XCTAssertEqual(request.url?.absoluteString, "https://neko-0.example.ts.net/api/v1/me")
        XCTAssertTrue(request.value(forHTTPHeaderField: "X-Neko-Client")?.hasPrefix("maneki-ios/") == true)
    }

    func testStartRolloutPostsTheTag() async throws {
        StubProtocol.answers["/api/v1/rollout"] = (202, Data(#"{"state": "requested", "tag": "fw-v0.1.0"}"#.utf8))
        try await client.startRollout(tag: "fw-v0.1.0")
        let request = try XCTUnwrap(StubProtocol.requests.first)
        XCTAssertEqual(request.httpMethod, "POST")
        XCTAssertEqual(request.value(forHTTPHeaderField: "Content-Type"), "application/json")
        XCTAssertNotNil(request.value(forHTTPHeaderField: "X-Neko-Client"))
    }

    func testAddressProblems() {
        for address in ["100.79.30.45", "https://100.79.30.45", "[fd7a:115c:a1e0::1]", "neko-0", "https://neko-0/"] {
            XCTAssertNotNil(NekoClient.addressProblem(address), address)
        }
        for address in ["neko-0.example.ts.net", "https://neko-0.example.ts.net", "http://localhost:8081",
                        "http://127.0.0.1:8081", "localhost", ""] {
            XCTAssertNil(NekoClient.addressProblem(address), address)
        }
        XCTAssertTrue(NekoClient.addressProblem("100.79.30.45")!.hasPrefix("That is an IP address."))
        XCTAssertTrue(NekoClient.addressProblem("neko-0")!.hasPrefix("That is a short name."))
    }

    func testSecureConnectionFailureSaysUseTheName() async {
        StubProtocol.failures["/api/v1/me"] = .secureConnectionFailed
        StubProtocol.failures["/api/v1/nodes"] = .serverCertificateUntrusted
        StubProtocol.failures["/api/v1/status"] = .timedOut
        await assertThrows(NekoError.secureConnection) { _ = try await self.client.me() }
        await assertThrows(NekoError.secureConnection) { _ = try await self.client.nodes() }
        do {
            _ = try await client.status()
            XCTFail("no error")
        } catch NekoError.network {
        } catch {
            XCTFail("\(error)")
        }
        XCTAssertTrue(NekoError.secureConnection.localizedDescription.contains("ts.net"))
    }

    func testRegisterDevicePostsTheToken() async throws {
        StubProtocol.answers["/api/v1/devices"] = (200, Data(#"{"registered": true}"#.utf8))
        try await client.registerDevice(token: "ab12", environment: "sandbox", name: "Phone")
        let request = try XCTUnwrap(StubProtocol.requests.first)
        XCTAssertEqual(request.url?.path, "/api/v1/devices")
        XCTAssertEqual(request.httpMethod, "POST")
        XCTAssertNotNil(request.value(forHTTPHeaderField: "X-Neko-Client"))
        let body = try XCTUnwrap(request.httpBody ?? request.httpBodyStream.map(readAll))
        XCTAssertEqual(
            try JSONDecoder().decode([String: String].self, from: body),
            ["token": "ab12", "environment": "sandbox", "name": "Phone"]
        )
    }

    private func readAll(_ stream: InputStream) -> Data {
        stream.open()
        defer { stream.close() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 1024)
        while stream.hasBytesAvailable {
            let n = stream.read(&buffer, maxLength: buffer.count)
            if n <= 0 { break }
            data.append(buffer, count: n)
        }
        return data
    }

    func testErrors() async {
        StubProtocol.answers["/api/v1/nodes"] = (401, Data(#"{"error": "not through Tailscale"}"#.utf8))
        StubProtocol.answers["/api/v1/status"] = (403, Data(#"{"error": "eve@example.com is not allowed"}"#.utf8))
        StubProtocol.answers["/api/v1/rollout"] = (409, Data(#"{"error": "a rollout is already under way"}"#.utf8))
        StubProtocol.answers["/api/v1/me"] = (200, Data("not json".utf8))
        await assertThrows(NekoError.notThroughTailscale) { _ = try await self.client.nodes() }
        await assertThrows(NekoError.notAllowed("eve@example.com is not allowed")) { _ = try await self.client.status() }
        await assertThrows(NekoError.server(409, "a rollout is already under way")) {
            try await self.client.startRollout(tag: "fw-v0.1.0")
        }
        await assertThrows(NekoError.unreadable) { _ = try await self.client.me() }
    }

    private func assertThrows(_ expected: NekoError, _ body: @escaping () async throws -> Void,
                              file: StaticString = #filePath, line: UInt = #line) async {
        do {
            try await body()
            XCTFail("no error", file: file, line: line)
        } catch {
            XCTAssertEqual(error as? NekoError, expected, file: file, line: line)
        }
    }
}
