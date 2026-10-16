import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

public enum CloudAPIError: Error, LocalizedError, Equatable, Sendable {
    case invalidURL(String)
    case httpError(status: Int, detail: String)
    case staleRevision(String)
    /// The API answered 401 to a request that carried a bearer token: it was
    /// revoked or is invalid. The device must sign in again.
    case unauthorized
    /// Login was refused: wrong username or password.
    case invalidCredentials
    case invalidResponse

    public var errorDescription: String? {
        switch self {
        case .invalidURL(let value): return "Invalid URL: \(value)"
        case .httpError(let status, let detail): return "HTTP \(status): \(detail)"
        case .staleRevision(let detail): return detail
        case .unauthorized: return "Your sign-in has expired. Sign in again to continue."
        case .invalidCredentials: return "Wrong username or password."
        case .invalidResponse: return "The server returned an invalid response."
        }
    }
}

public struct CloudAPIClient: Sendable {
    public let baseURL: URL
    /// The device's bearer token. Sent as `Authorization: Bearer` on every request.
    /// Nil for the login call itself.
    public let bearerToken: String?
    private let session: URLSession

    public init(baseURL: URL, session: URLSession = .shared, bearerToken: String? = nil) {
        self.baseURL = baseURL
        self.session = session
        self.bearerToken = bearerToken
    }

    public init(gateway: Gateway, session: URLSession = .shared, bearerToken: String? = nil) {
        self.init(baseURL: gateway.cloudBaseURL, session: session, bearerToken: bearerToken)
    }

    public func health() async throws -> CloudHealthResponse {
        try await get(["health"])
    }

    /// Exchanges a username and password for this device's bearer token.
    /// Wrong credentials throw `CloudAPIError.invalidCredentials`.
    public func login(username: String, password: String, deviceName: String) async throws -> String {
        let body: [String: Any] = [
            "username": username,
            "password": password,
            "client": "device",
            "device_name": deviceName,
        ]
        let response: CloudAuthLoginResponse
        do {
            response = try await send(["auth", "login"], method: "POST", body: body)
        } catch CloudAPIError.unauthorized {
            throw CloudAPIError.invalidCredentials
        }
        guard !response.token.isEmpty else { throw CloudAPIError.invalidResponse }
        return response.token
    }

    /// Revokes the bearer token on the server.
    public func logout() async throws {
        _ = try await execute(try makeRequest(["auth", "logout"], method: "POST"))
    }

    /// The server's focused session (`GET /api/v2/gateway/focus`), or nil when none is set.
    /// Used only as a target to resume; never subscribe without one.
    public func focusedSessionID() async throws -> String? {
        let focus: CloudGatewayFocusResponse = try await get(["gateway", "focus"])
        return focus.sessionId.flatMap { $0.isEmpty ? nil : $0 }
    }

    /// The signed-in user with today's and this month's token usage and caps.
    public func me() async throws -> CloudAuthMe {
        try await get(["auth", "me"])
    }

    /// Downloads a Cloud file (such as a transcript image) with the bearer token.
    /// Refuses any URL outside the configured API origin, so the token never leaves it.
    public func fetchData(at url: URL) async throws -> Data {
        guard url.scheme == baseURL.scheme, url.host == baseURL.host, url.port == baseURL.port else {
            throw CloudAPIError.invalidURL(url.absoluteString)
        }
        return try await execute(URLRequest(url: url))
    }

    public func fetchUsage(refresh: Bool = false) async throws -> CloudUsageResponse {
        try await get(["usage"], query: refresh ? [URLQueryItem(name: "refresh", value: "1")] : [])
    }

    public func fetchTokens(refresh: Bool = false) async throws -> CloudTokensResponse {
        try await get(["tokens"], query: refresh ? [URLQueryItem(name: "refresh", value: "1")] : [])
    }

    public func fetchSessions(limit: Int = 10, query: String? = nil) async throws -> CloudSessionsResponse {
        var items = [URLQueryItem(name: "limit", value: String(limit))]
        if let query { items.append(URLQueryItem(name: "query", value: query)) }
        return try await get(["sessions"], query: items)
    }

    public func fetchSessionMessages(
        sessionID: String,
        limit: Int = 25,
        before: String? = nil,
        after: String? = nil
    ) async throws -> CloudSessionMessagesResponse {
        var items = [URLQueryItem(name: "limit", value: String(limit))]
        if let before { items.append(URLQueryItem(name: "before", value: before)) }
        if let after { items.append(URLQueryItem(name: "after", value: after)) }
        return try await get(["sessions", sessionID, "messages"], query: items)
    }

    public func fetchSessionMeta(sessionID: String) async throws -> CloudSessionMetaResponse {
        try await get(["sessions", sessionID, "meta"])
    }

    public func fetchModels() async throws -> CloudModelsResponse {
        try await get(["models"])
    }

    public func createSession(
        workingDir: String = "/home/ubuntu",
        title: String? = nil
    ) async throws -> CloudCreateSessionResponse {
        var body: [String: Any] = ["working_dir": workingDir]
        if let title { body["title"] = title }
        return try await send(["sessions"], method: "POST", body: body)
    }

    public func performSessionAction(
        sessionID: String,
        action: String,
        content: String? = nil,
        model: String? = nil,
        effort: String? = nil,
        urgent: Bool? = nil,
        clientOpId: String? = nil,
        attachmentIDs: [String] = []
    ) async throws -> CloudSessionActionResponse {
        var body: [String: Any] = ["action": action]
        if let content { body["content"] = content }
        if let model { body["model"] = model }
        if let effort { body["effort"] = effort }
        if let urgent { body["urgent"] = urgent }
        if let clientOpId { body["client_op_id"] = clientOpId }
        if !attachmentIDs.isEmpty { body["attachment_ids"] = attachmentIDs }
        return try await send(["sessions", sessionID, "messages"], method: "POST", body: body)
    }

    public func goal(sessionID: String) async throws -> CloudGoal? {
        try await get(["sessions", sessionID, "goal"])
    }

    public func setGoal(sessionID: String, objective: String, maxTurns: Int? = nil) async throws -> CloudGoal {
        var body: [String: Any] = ["objective": objective]
        if let maxTurns { body["max_turns"] = maxTurns }
        return try await send(["sessions", sessionID, "goal"], method: "PUT", body: body)
    }

    public func pauseGoal(sessionID: String) async throws -> CloudGoal {
        try await send(["sessions", sessionID, "goal", "pause"], method: "POST")
    }

    public func resumeGoal(sessionID: String) async throws -> CloudGoal {
        try await send(["sessions", sessionID, "goal", "resume"], method: "POST")
    }

    public func clearGoal(sessionID: String) async throws {
        let _: CloudGoalClearResponse = try await send(["sessions", sessionID, "goal"], method: "DELETE")
    }

    /// Whether this server can send push notifications (it has an APNs key configured).
    public func pushStatus() async throws -> CloudPushStatus {
        try await get(["push", "status"])
    }

    /// Registers (or updates) this device's APNs token and the session events it wants.
    public func registerPushDevice(
        token: String,
        environment: CloudPushEnvironment,
        events: [CloudPushEvent]
    ) async throws -> CloudPushDevice {
        try await send(
            ["push", "devices"],
            method: "POST",
            body: ["token": token, "environment": environment.rawValue, "events": events.map(\.rawValue)]
        )
    }

    public func unregisterPushDevice(token: String) async throws {
        let _: CloudPushDeviceRemoval = try await send(["push", "devices", token], method: "DELETE")
    }

    /// Resolves a root-relative transcript image path (`/api/v2/...`) against the Cloud host.
    public func absoluteURL(forPath path: String) -> URL? {
        // "//host/..." is scheme-relative and would leave the API origin.
        guard path.hasPrefix("/"), !path.hasPrefix("//") else { return nil }
        return URL(string: path, relativeTo: baseURL)?.absoluteURL
    }

    public func uploadAttachment(
        sessionID: String,
        data: Data,
        filename: String,
        mimeType: String
    ) async throws -> CloudSessionAttachment {
        let boundary = "jcode-\(UUID().uuidString)"
        let body = Self.multipartBody(boundary: boundary, filename: filename, mimeType: mimeType, data: data)
        var request = URLRequest(url: try url(["sessions", sessionID, "attachments"], query: []))
        request.httpMethod = "POST"
        request.timeoutInterval = 120
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        request.httpBody = body
        return try await perform(request)
    }

    /// Builds a multipart/form-data body with exactly one part, named `file`.
    static func multipartBody(boundary: String, filename: String, mimeType: String, data: Data) -> Data {
        let unsafe: Set<Unicode.Scalar> = ["\"", "\\", "\r", "\n"]
        let safeName = String(String.UnicodeScalarView(filename.unicodeScalars.map { unsafe.contains($0) ? "_" : $0 }))
        let safeType = String(String.UnicodeScalarView(mimeType.unicodeScalars.filter { $0 != "\r" && $0 != "\n" }))
        var body = Data()
        body.append(Data("--\(boundary)\r\n".utf8))
        body.append(Data("Content-Disposition: form-data; name=\"file\"; filename=\"\(safeName)\"\r\n".utf8))
        body.append(Data("Content-Type: \(safeType)\r\n\r\n".utf8))
        body.append(data)
        body.append(Data("\r\n--\(boundary)--\r\n".utf8))
        return body
    }

    public func fetchBrainPages() async throws -> [CloudBrainPageSummary] {
        try await get(["brain", "pages"])
    }

    public func fetchBrainPage(path: String) async throws -> CloudBrainPage {
        try await get(brainPagePath("pages", path: path))
    }

    public func saveBrainPage(
        path: String,
        content: String,
        expectedRevision: String?
    ) async throws -> CloudBrainPage {
        var body: [String: Any] = ["content": content]
        if let expectedRevision { body["expected_revision"] = expectedRevision }
        return try await send(
            brainPagePath("pages", path: path),
            method: "PUT",
            body: body,
            staleRevisionOnConflict: true
        )
    }

    public func searchBrain(query: String) async throws -> [CloudBrainSearchResult] {
        try await get(["brain", "search"], query: [URLQueryItem(name: "q", value: query)])
    }

    public func fetchBrainBacklinks(path: String) async throws -> [CloudBrainSearchResult] {
        try await get(brainPagePath("backlinks", path: path))
    }

    public func fetchGraph(name: String) async throws -> CloudGraphResponse {
        try await get(["graphs", name])
    }

    private func brainPagePath(_ endpoint: String, path: String) -> [String] {
        ["brain", endpoint] + path.split(separator: "/", omittingEmptySubsequences: false).map(String.init)
    }

    private func get<T: Decodable>(
        _ path: [String],
        query: [URLQueryItem] = []
    ) async throws -> T {
        try await send(path, method: "GET", query: query)
    }

    private func send<T: Decodable>(
        _ path: [String],
        method: String,
        query: [URLQueryItem] = [],
        body: [String: Any]? = nil,
        staleRevisionOnConflict: Bool = false
    ) async throws -> T {
        let request = try makeRequest(path, method: method, query: query, body: body)
        return try await perform(request, staleRevisionOnConflict: staleRevisionOnConflict)
    }

    private func makeRequest(
        _ path: [String],
        method: String,
        query: [URLQueryItem] = [],
        body: [String: Any]? = nil
    ) throws -> URLRequest {
        var request = URLRequest(url: try url(path, query: query))
        request.httpMethod = method
        request.timeoutInterval = 30
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let body {
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
            do { request.httpBody = try JSONSerialization.data(withJSONObject: body) }
            catch { throw CloudAPIError.invalidResponse }
        }
        return request
    }

    private func perform<T: Decodable>(
        _ request: URLRequest,
        staleRevisionOnConflict: Bool = false
    ) async throws -> T {
        let data = try await execute(request, staleRevisionOnConflict: staleRevisionOnConflict)
        do { return try JSONDecoder().decode(T.self, from: data) }
        catch { throw CloudAPIError.invalidResponse }
    }

    /// Single choke point for every Cloud request: attaches the bearer token,
    /// maps 401 to `.unauthorized`, and returns the body of a 2xx response.
    private func execute(
        _ request: URLRequest,
        staleRevisionOnConflict: Bool = false
    ) async throws -> Data {
        var request = request
        if let bearerToken, !bearerToken.isEmpty {
            request.setValue("Bearer \(bearerToken)", forHTTPHeaderField: "Authorization")
        }
        let (data, response) = try await session.data(for: request)
        guard let response = response as? HTTPURLResponse else { throw CloudAPIError.invalidResponse }
        if response.statusCode == 401 { throw CloudAPIError.unauthorized }
        guard (200..<300).contains(response.statusCode) else {
            let detail = Self.errorDetail(from: data, status: response.statusCode)
            if staleRevisionOnConflict, response.statusCode == 409 {
                throw CloudAPIError.staleRevision(detail)
            }
            throw CloudAPIError.httpError(status: response.statusCode, detail: detail)
        }
        return data
    }

    private func url(_ path: [String], query: [URLQueryItem]) throws -> URL {
        guard var components = URLComponents(url: baseURL, resolvingAgainstBaseURL: false) else {
            throw CloudAPIError.invalidURL(baseURL.absoluteString)
        }
        guard components.scheme != nil, components.host != nil else {
            throw CloudAPIError.invalidURL(baseURL.absoluteString)
        }
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-._~"))
        let encodedPath = path.compactMap { $0.addingPercentEncoding(withAllowedCharacters: allowed) }
        guard encodedPath.count == path.count else {
            throw CloudAPIError.invalidURL(path.joined(separator: "/"))
        }
        let prefix = components.percentEncodedPath.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        components.percentEncodedPath = "/" + ([prefix] + ["api", "v2"] + encodedPath)
            .filter { !$0.isEmpty }
            .joined(separator: "/")
        components.queryItems = query.isEmpty ? nil : query
        guard let url = components.url else {
            throw CloudAPIError.invalidURL(path.joined(separator: "/"))
        }
        return url
    }

    private static func errorDetail(from data: Data, status: Int) -> String {
        if let value = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            if let detail = value["detail"] as? String { return detail }
            if let error = value["error"] as? String { return error }
        }
        return String(data: data, encoding: .utf8).flatMap { $0.isEmpty ? nil : $0 } ?? "HTTP \(status)"
    }
}
