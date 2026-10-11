import Foundation

/// Abstraction over a WebSocket so `Connection` is testable with a fake.
public protocol WebSocketTransport: Sendable {
    /// Opens the socket. Returns only once the socket is actually open (a
    /// ping/pong round trip succeeded). Throws if the connection or auth fails.
    func connect(url: URL, authToken: String) async throws
    /// Sends one text frame.
    func send(text: String) async throws
    /// Receives the next text frame. Returns nil when the socket closes.
    func receiveText() async throws -> String?
    /// Sends a ping and waits for the pong. Throws if the pong does not arrive in time.
    func ping() async throws
    /// Closes the socket.
    func close() async
}

/// URLSession-backed transport used in production.
///
/// Auth is sent in both the upgrade request header and query string for
/// compatibility with URLSession WebSocket handshake behavior on Apple OSes.
///
/// Each transport owns a dedicated ephemeral `URLSession`. Its request timeout
/// acts as an idle timeout for the socket, so it is set long enough that the
/// keepalive pings in `Connection` (every 20 s) always keep it alive.
public actor URLSessionWebSocketTransport: WebSocketTransport {
    /// Idle timeout for the socket. Pings keep the socket warm well inside this.
    static let idleTimeout: TimeInterval = 300
    /// Upper bound on the whole socket lifetime (effectively unlimited).
    static let resourceTimeout: TimeInterval = 7 * 24 * 60 * 60
    /// Deadline for the handshake ping and any ping that uses `ping()`.
    static let pingDeadline: TimeInterval = 10
    /// URLSession rejects incoming WebSocket messages above 1 MB by default and
    /// drops the socket. Session history replies exceed that, so raise the cap.
    static let maximumMessageSize = 64 * 1024 * 1024

    private var session: URLSession?
    private var task: URLSessionWebSocketTask?
    /// A receive started during the handshake; its message is handed to the first `receiveText`.
    private var prefetchedReceive: Task<URLSessionWebSocketTask.Message, Error>?

    public init() {}

    public func connect(url: URL, authToken: String) async throws {
        var request = URLRequest(url: Self.authenticatedURL(url: url, authToken: authToken))
        request.setValue("Bearer \(authToken)", forHTTPHeaderField: "Authorization")
        request.timeoutInterval = Self.idleTimeout

        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = Self.idleTimeout
        configuration.timeoutIntervalForResource = Self.resourceTimeout
        let session = URLSession(configuration: configuration)
        let task = session.webSocketTask(with: request)
        task.maximumMessageSize = Self.maximumMessageSize
        self.session = session
        self.task = task
        task.resume()

        // URLSession reads incoming frames, pongs included, only while a
        // receive is pending. Keep one outstanding during the handshake ping
        // and hand its message to the first `receiveText` call.
        prefetchedReceive = Task { try await task.receive() }

        // A successful pong proves the socket is open and authenticated.
        do {
            try await ping()
        } catch {
            await close()
            throw error
        }
    }

    public func send(text: String) async throws {
        guard let task else { throw TransportError.notConnected }
        do {
            try await task.send(.string(text))
        } catch {
            throw Self.mapTransportError(error, response: task.response)
        }
    }

    public func receiveText() async throws -> String? {
        guard let task else { throw TransportError.notConnected }
        while true {
            let message: URLSessionWebSocketTask.Message
            do {
                if let pending = prefetchedReceive {
                    prefetchedReceive = nil
                    message = try await pending.value
                } else {
                    message = try await task.receive()
                }
            } catch {
                let mapped = Self.mapTransportError(error, response: task.response)
                if case TransportError.unauthorized = mapped { throw mapped }
                // Treat close as end-of-stream rather than error when the
                // task reports a normal closure.
                if task.closeCode != .invalid {
                    return nil
                }
                throw mapped
            }
            switch message {
            case .string(let text):
                return text
            case .data(let data):
                if let text = String(data: data, encoding: .utf8) {
                    return text
                }
            @unknown default:
                continue
            }
        }
    }

    public func ping() async throws {
        guard let task else { throw TransportError.notConnected }
        let failure = await pingWithDeadline(seconds: Self.pingDeadline) { done in
            task.sendPing { error in done(error) }
        }
        if let failure {
            throw Self.mapTransportError(failure, response: task.response)
        }
    }

    public func close() async {
        task?.cancel(with: .normalClosure, reason: nil)
        task = nil
        prefetchedReceive = nil
        session?.finishTasksAndInvalidate()
        session = nil
    }

    static func authenticatedURL(url: URL, authToken: String) -> URL {
        guard var components = URLComponents(url: url, resolvingAgainstBaseURL: false) else {
            return url
        }
        var queryItems = components.queryItems ?? []
        guard !queryItems.contains(where: { $0.name == "token" }) else { return url }
        queryItems.append(URLQueryItem(name: "token", value: authToken))
        components.queryItems = queryItems
        return components.url ?? url
    }

    static func mapTransportError(_ error: Error, response: URLResponse?) -> Error {
        (response as? HTTPURLResponse)?.statusCode == 401 ? TransportError.unauthorized : error
    }
}

/// Runs a callback-style operation and returns its error (nil on success), or
/// `TransportError.pingTimeout` if no callback arrives within `seconds`.
///
/// Never hangs: the deadline resumes the caller even if the callback never
/// fires. The callback may still fire later and is then ignored.
func pingWithDeadline(
    seconds: TimeInterval,
    _ operation: (@escaping @Sendable (Error?) -> Void) -> Void
) async -> Error? {
    await withCheckedContinuation { (continuation: CheckedContinuation<Error?, Never>) in
        let once = OnceContinuation(continuation)
        operation { error in once.resume(error) }
        Task {
            try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
            once.resume(TransportError.pingTimeout)
        }
    }
}

/// Resumes a continuation at most once, whichever of several callbacks fires first.
final class OnceContinuation<T>: @unchecked Sendable {
    private let lock = NSLock()
    private var continuation: CheckedContinuation<T, Never>?

    init(_ continuation: CheckedContinuation<T, Never>) {
        self.continuation = continuation
    }

    func resume(_ value: T) {
        lock.lock()
        let pending = continuation
        continuation = nil
        lock.unlock()
        pending?.resume(returning: value)
    }
}

public enum TransportError: Error, Equatable {
    case notConnected
    /// The server rejected the WebSocket upgrade as unauthorized (401):
    /// the pairing token is unknown or was revoked. Reconnecting with the
    /// same token cannot succeed; the device must re-pair.
    case unauthorized
    /// A ping did not get a pong within the deadline.
    case pingTimeout
}
