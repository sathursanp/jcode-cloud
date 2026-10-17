import Foundation
import os

/// Connection lifecycle reported to the UI.
public enum ConnectionPhase: Equatable, Sendable {
    case disconnected
    case connecting
    case connected
    /// Waiting before the next reconnect attempt.
    case reconnecting(attempt: Int)
    /// Gave up or was told to stop; `reason` is user-displayable.
    case failed(reason: String)
    /// Another device owns this session. The subscribe was refused (the socket
    /// closed before its `done`). No reconnect is scheduled; the user decides
    /// whether to take the session over.
    case elsewhere
    /// The API rejected the bearer token (revoked or invalid). No reconnect is
    /// scheduled; the app signs the device out and asks for a sign-in.
    case unauthorized
}

/// Everything the UI observes from a connection: lifecycle changes plus
/// decoded server events.
public enum ConnectionOutput: Equatable, Sendable {
    case phase(ConnectionPhase)
    case event(ServerEvent)
}

/// Decides when the "connection lost, retrying" banner may show.
///
/// A short reconnect (a few hundred milliseconds) should not flash the banner,
/// so it only shows once the connection has been down for `delay` seconds.
public enum ConnectionBannerDebounce {
    public static let delay: TimeInterval = 2.5

    /// `since` is when the connection last left `.connected`, or nil if it is up.
    public static func shouldShowReconnectBanner(since: Date?, now: Date) -> Bool {
        guard let since else { return false }
        return now.timeIntervalSince(since) >= delay
    }
}

/// Actor owning one WebSocket connection to a jcode server.
///
/// Responsibilities:
/// - connect, authenticate, subscribe
/// - decode incoming NDJSON frames into `ServerEvent`s
/// - keepalive pings while connected; a dead socket is closed and reconnected
/// - automatic reconnect with capped exponential backoff
/// - request-ID assignment
///
/// It deliberately knows nothing about app state; consumers feed the output
/// stream into `SessionReducer`.
public actor Connection {
    public struct Configuration: Sendable {
        public var gateway: Gateway
        public var authToken: String
        /// Maximum reconnect attempts before reporting `.failed`. Nil retries forever.
        public var maxReconnectAttempts: Int?
        /// Base backoff delay in seconds, doubled per attempt and capped at 30s.
        public var baseBackoffSeconds: Double
        /// Seconds between keepalive pings while connected.
        public var keepaliveIntervalSeconds: Double
        /// A keepalive ping that takes longer than this closes the socket.
        public var keepaliveTimeoutSeconds: Double

        public init(
            gateway: Gateway,
            authToken: String,
            maxReconnectAttempts: Int? = nil,
            baseBackoffSeconds: Double = 1.0,
            keepaliveIntervalSeconds: Double = 20.0,
            keepaliveTimeoutSeconds: Double = 10.0
        ) {
            self.gateway = gateway
            self.authToken = authToken
            self.maxReconnectAttempts = maxReconnectAttempts
            self.baseBackoffSeconds = baseBackoffSeconds
            self.keepaliveIntervalSeconds = keepaliveIntervalSeconds
            self.keepaliveTimeoutSeconds = keepaliveTimeoutSeconds
        }
    }

    private static let log = Logger(subsystem: "com.jcode.cloud", category: "connection")

    private let configuration: Configuration
    private let makeTransport: @Sendable () -> any WebSocketTransport
    private var transport: (any WebSocketTransport)?
    private var nextRequestID: UInt64 = 1
    private var runTask: Task<Void, Never>?
    private var continuation: AsyncStream<ConnectionOutput>.Continuation?
    private var targetSessionID: String?
    private var workingDir = "/home/ubuntu"
    private var stopped = false
    /// Set when the server announced a reload; the next reconnect attempt
    /// skips backoff because the drop is expected and the server returns fast.
    private var expectServerReload = false
    /// Set when the server asked this client to close; reconnecting would
    /// fight the server, so the loop ends with a failed phase instead.
    private var closeRequestedReason: String?
    /// True until the first socket opens for a user-initiated connect. Such a
    /// connect subscribes with takeover; automatic reconnects never do.
    private var takeoverPending = false
    /// Request ID of the subscribe sent on the current socket, if any.
    private var pendingSubscribeID: UInt64?
    /// Set once any inbound frame arrives after the current subscribe was sent.
    /// The gateway's silent refusal sends nothing, so only a close with this
    /// still false is treated as a rejection.
    private var serverAnsweredSubscribe = false
    /// Set by the keepalive right before it closes a dead socket. A close we
    /// caused is a network failure, never a gateway refusal.
    private var closedByKeepalive = false

    public init(
        configuration: Configuration,
        makeTransport: @escaping @Sendable () -> any WebSocketTransport = {
            URLSessionWebSocketTransport()
        }
    ) {
        self.configuration = configuration
        self.makeTransport = makeTransport
    }

    /// Starts the connection loop. The returned stream yields phase changes
    /// and decoded events until `stop()` is called or the stream is cancelled.
    ///
    /// `takeover` marks a user-initiated connect: its subscribe asks to supersede
    /// another device's live session. Automatic reconnects never take over.
    public func start(
        resumeSessionID: String? = nil,
        workingDir: String = "/home/ubuntu",
        takeover: Bool = false
    ) -> AsyncStream<ConnectionOutput> {
        targetSessionID = resumeSessionID
        self.workingDir = workingDir.isEmpty ? "/home/ubuntu" : workingDir
        stopped = false
        expectServerReload = false
        closeRequestedReason = nil
        takeoverPending = takeover
        let (stream, continuation) = AsyncStream.makeStream(of: ConnectionOutput.self)
        self.continuation = continuation
        runTask = Task { await runLoop() }
        continuation.onTermination = { _ in
            Task { [weak self] in await self?.stop() }
        }
        return stream
    }

    public func stop() async {
        guard !stopped else { return }
        stopped = true
        runTask?.cancel()
        runTask = nil
        if let transport {
            await transport.close()
        }
        transport = nil
        emitPhase(.disconnected)
        continuation?.finish()
        continuation = nil
    }

    /// Sends a request, assigning it a fresh ID. Returns the assigned ID.
    @discardableResult
    public func send(_ build: @Sendable (UInt64) -> Request) async throws -> UInt64 {
        guard let transport else { throw TransportError.notConnected }
        let id = nextRequestID
        nextRequestID += 1
        let request = build(id)
        try await transport.send(text: request.encodedLine())
        return id
    }

    // MARK: - Internals

    private func runLoop() async {
        var attempt = 0
        while !Task.isCancelled && !stopped {
            emitPhase(attempt == 0 ? .connecting : .reconnecting(attempt: attempt))
            let transport = makeTransport()
            pendingSubscribeID = nil
            serverAnsweredSubscribe = false
            closedByKeepalive = false
            do {
                try await transport.connect(
                    url: configuration.gateway.webSocketURL,
                    authToken: configuration.authToken
                )
                self.transport = transport
                // Only a user-initiated connect takes over. The flag clears once its
                // subscribe is sent, so a failed send keeps the takeover on retry.
                let takeover = takeoverPending
                emitPhase(.connected)
                attempt = 0
                try await subscribeAndSync(takeover: takeover)
                takeoverPending = false
                try await receiveLoopWithKeepalive(transport: transport)
                // Clean close: fall through to reconnect.
            } catch {
                if Task.isCancelled || stopped { break }
                if case TransportError.unauthorized = error {
                    // Retrying with the same token can never succeed.
                    self.transport = nil
                    await transport.close()
                    emitPhase(.unauthorized)
                    return
                }
            }
            self.transport = nil
            await transport.close()
            if Task.isCancelled || stopped { break }
            // The subscribe went out but the socket closed before its `done`:
            // the gateway refused it because another viewer owns the session.
            // Stop here. Retrying would loop against the owner.
            if pendingSubscribeID != nil, !serverAnsweredSubscribe, !closedByKeepalive {
                emitPhase(.elsewhere)
                return
            }
            if let reason = closeRequestedReason {
                emitPhase(.failed(reason: reason))
                return
            }
            attempt += 1
            if let max = configuration.maxReconnectAttempts, attempt > max {
                emitPhase(.failed(reason: "Could not reach server after \(max) attempts"))
                return
            }
            if expectServerReload {
                // The server told us it is restarting: reconnect eagerly with a
                // short fixed delay instead of exponential backoff.
                expectServerReload = false
                try? await Task.sleep(nanoseconds: UInt64(configuration.baseBackoffSeconds * 500_000_000))
                continue
            }
            let delay = min(
                configuration.baseBackoffSeconds * pow(2.0, Double(attempt - 1)), 30.0)
            try? await Task.sleep(nanoseconds: UInt64(delay * 1_000_000_000))
        }
    }

    private func subscribeAndSync(takeover: Bool) async throws {
        let sessionID = targetSessionID
        let workingDir = self.workingDir
        let subscribeID = try await send {
            .subscribe(
                id: $0,
                workingDir: workingDir,
                targetSessionID: sessionID,
                allowSessionTakeover: takeover,
                clientHasLocalHistory: takeover
            )
        }
        pendingSubscribeID = subscribeID
        try await send { .getHistory(id: $0) }
    }

    /// Runs the receive loop with a keepalive task alongside it. If a ping
    /// fails or times out, the keepalive closes the transport, which ends the
    /// receive loop so `runLoop` reconnects.
    private func receiveLoopWithKeepalive(transport: any WebSocketTransport) async throws {
        let keepalive = Task { await keepaliveLoop(transport: transport) }
        defer { keepalive.cancel() }
        try await receiveLoop(transport: transport)
    }

    private func keepaliveLoop(transport: any WebSocketTransport) async {
        let interval = configuration.keepaliveIntervalSeconds
        let timeout = configuration.keepaliveTimeoutSeconds
        while !Task.isCancelled {
            try? await Task.sleep(nanoseconds: UInt64(interval * 1_000_000_000))
            guard !Task.isCancelled else { return }
            let failure = await pingWithDeadline(seconds: timeout) { done in
                Task {
                    do {
                        try await transport.ping()
                        done(nil)
                    } catch {
                        done(error)
                    }
                }
            }
            guard !Task.isCancelled else { return }
            if failure != nil {
                closedByKeepalive = true
                await transport.close()
                return
            }
        }
    }

    private func receiveLoop(transport: any WebSocketTransport) async throws {
        while !Task.isCancelled && !stopped {
            guard let text = try await transport.receiveText() else { return }
            // Any inbound frame after the subscribe proves the gateway accepted it.
            if pendingSubscribeID != nil { serverAnsweredSubscribe = true }
            // A frame may contain multiple newline-delimited events.
            for line in text.split(separator: "\n", omittingEmptySubsequences: true) {
                if let event = try? ServerEvent.decode(line: String(line)) {
                    switch event {
                    case .sessionID(let sessionID):
                        targetSessionID = sessionID
                    case .reloading:
                        expectServerReload = true
                    case .sessionCloseRequested(let reason):
                        closeRequestedReason =
                            reason.isEmpty ? "Server closed this session" : reason
                    default:
                        break
                    }
                    yield(.event(event))
                    if closeRequestedReason != nil { return }
                }
            }
        }
    }

    private func emitPhase(_ phase: ConnectionPhase) {
        Self.log.info("\(Self.logLine(for: phase), privacy: .public)")
        yield(.phase(phase))
    }

    private static func logLine(for phase: ConnectionPhase) -> String {
        switch phase {
        case .disconnected: "phase=disconnected"
        case .connecting: "phase=connecting"
        case .connected: "phase=connected"
        case .reconnecting(let attempt): "phase=reconnecting attempt=\(attempt)"
        case .failed: "phase=failed"
        case .elsewhere: "phase=elsewhere"
        case .unauthorized: "phase=unauthorized"
        }
    }

    private func yield(_ output: ConnectionOutput) {
        continuation?.yield(output)
    }
}
