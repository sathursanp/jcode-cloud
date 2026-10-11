import Foundation
import Testing

@testable import JCodeKit

private func makeKeepaliveConnection(transport: FakeTransport) -> Connection {
    Connection(
        configuration: .init(
            gateway: Gateway(host: "test.local"),
            authToken: "tok",
            maxReconnectAttempts: 1,
            baseBackoffSeconds: 0.01,
            keepaliveIntervalSeconds: 0.05,
            keepaliveTimeoutSeconds: 0.5
        ),
        makeTransport: { transport }
    )
}

@Test func idleConnectionWithAnsweredPingsDoesNotReconnect() async throws {
    let transport = FakeTransport()
    let connection = makeKeepaliveConnection(transport: transport)
    let stream = await connection.start()

    var iterator = stream.makeAsyncIterator()
    #expect(await iterator.next() == .phase(.connecting))
    #expect(await iterator.next() == .phase(.connected))

    // Several keepalive intervals pass with no server traffic.
    try await Task.sleep(nanoseconds: 400_000_000)
    #expect(await transport.pingCount >= 4)
    #expect(await transport.connectCount == 1)

    await connection.stop()
    var phases: [ConnectionPhase] = []
    while let output = await iterator.next() {
        if case let .phase(phase) = output { phases.append(phase) }
    }
    let reconnected = phases.contains { phase in
        if case .reconnecting = phase { return true }
        return false
    }
    #expect(!reconnected)
}

@Test func failedPingClosesSocketAndReconnects() async throws {
    let transport = FakeTransport()
    await transport.failNextPings(1)
    let connection = makeKeepaliveConnection(transport: transport)
    let stream = await connection.start()

    var iterator = stream.makeAsyncIterator()
    #expect(await iterator.next() == .phase(.connecting))
    #expect(await iterator.next() == .phase(.connected))

    // The failed ping closes the socket; the loop reconnects and reaches connected again.
    var sawReconnect = false
    while let output = await iterator.next() {
        guard case let .phase(phase) = output else { continue }
        if phase == .reconnecting(attempt: 1) { sawReconnect = true }
        if sawReconnect && phase == .connected { break }
    }
    #expect(sawReconnect)
    #expect(await transport.connectCount == 2)

    await connection.stop()
}

@Test func reconnectBannerIsDebouncedForTwoAndAHalfSeconds() {
    let now = Date()
    #expect(!ConnectionBannerDebounce.shouldShowReconnectBanner(since: nil, now: now))
    #expect(!ConnectionBannerDebounce.shouldShowReconnectBanner(
        since: now.addingTimeInterval(-1), now: now))
    #expect(!ConnectionBannerDebounce.shouldShowReconnectBanner(
        since: now.addingTimeInterval(-2.4), now: now))
    #expect(ConnectionBannerDebounce.shouldShowReconnectBanner(
        since: now.addingTimeInterval(-2.5), now: now))
    #expect(ConnectionBannerDebounce.shouldShowReconnectBanner(
        since: now.addingTimeInterval(-10), now: now))
}
