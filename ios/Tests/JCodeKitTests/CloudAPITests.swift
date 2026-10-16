import Foundation
import Testing

@testable import JCodeKit

#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

private final class CloudMockState: @unchecked Sendable {
    private let lock = NSLock()
    private var handler: ((URLRequest) -> (Int, Data))?
    private var lastRequest: URLRequest?
    private var lastBodyData: Data?

    func setHandler(_ handler: @escaping (URLRequest) -> (Int, Data)) {
        lock.lock()
        defer { lock.unlock() }
        self.handler = handler
    }

    func response(for request: URLRequest) -> (Int, Data)? {
        lock.lock()
        defer { lock.unlock() }
        lastRequest = request
        lastBodyData = request.httpBody ?? Self.drain(request.httpBodyStream)
        return handler?(request)
    }

    private static func drain(_ stream: InputStream?) -> Data? {
        guard let stream else { return nil }
        stream.open()
        defer { stream.close() }
        var data = Data()
        var buffer = [UInt8](repeating: 0, count: 4096)
        while stream.hasBytesAvailable {
            let count = stream.read(&buffer, maxLength: buffer.count)
            if count <= 0 { break }
            data.append(buffer, count: count)
        }
        return data
    }

    func lastURL() -> URL? {
        lock.lock()
        defer { lock.unlock() }
        return lastRequest?.url
    }

    func lastBody() -> Data? {
        lock.lock()
        defer { lock.unlock() }
        return lastBodyData
    }

    func lastAuthorization() -> String? {
        lock.lock()
        defer { lock.unlock() }
        return lastRequest?.value(forHTTPHeaderField: "Authorization")
    }
}

private final class CloudMockURLProtocol: URLProtocol {
    static let state = CloudMockState()

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        guard let (status, data) = Self.state.response(for: request),
            let url = request.url,
            let response = HTTPURLResponse(
                url: url,
                statusCode: status,
                httpVersion: "HTTP/1.1",
                headerFields: ["Content-Type": "application/json"]
            )
        else {
            client?.urlProtocol(self, didFailWithError: URLError(.badServerResponse))
            return
        }
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: data)
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

private final class AttachmentMockURLProtocol: URLProtocol {
    static let state = CloudMockState()

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        guard let (status, data) = Self.state.response(for: request),
            let url = request.url,
            let response = HTTPURLResponse(
                url: url,
                statusCode: status,
                httpVersion: "HTTP/1.1",
                headerFields: ["Content-Type": "application/json"]
            )
        else {
            client?.urlProtocol(self, didFailWithError: URLError(.badServerResponse))
            return
        }
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: data)
        client?.urlProtocolDidFinishLoading(self)
    }

    override func stopLoading() {}
}

private func attachmentMockSession() -> URLSession {
    let configuration = URLSessionConfiguration.ephemeral
    configuration.protocolClasses = [AttachmentMockURLProtocol.self]
    return URLSession(configuration: configuration)
}

private func mockSession() -> URLSession {
    let configuration = URLSessionConfiguration.ephemeral
    configuration.protocolClasses = [CloudMockURLProtocol.self]
    return URLSession(configuration: configuration)
}

private func decode<T: Decodable>(_ type: T.Type, _ json: String) throws -> T {
    try JSONDecoder().decode(type, from: Data(json.utf8))
}

@Test func decodesHealthUsageAndTokenPayloadsWithServerFieldNames() throws {
    let health = try decode(
        CloudHealthResponse.self,
        #"{"status":"ok","version":"2.0","uptime_secs":12.5,"future":true}"#
    )
    #expect(health.status == "ok")
    #expect(health.uptimeSecs == 12.5)

    let usage = try decode(
        CloudUsageResponse.self,
        #"{"providers":[{"id":"zai","name":"Z.AI","kind":"oauth","source":"cli","windows":[{"label":"week","percent_used":25.5,"percent_left":74.5,"resets_at":"tomorrow","reset_in":"1d","future":1}],"missing":false}],"fetched_at":"2026-09-27T08:00:00.250Z","extra":"ignored"}"#
    )
    #expect(usage.providers.first?.windows.first?.id == "week")
    #expect(usage.providers.first?.windows.first?.percentUsed == 25.5)
    #expect(usage.fetchedAt > 0)
    let numericUsage = try decode(CloudUsageResponse.self, #"{"fetched_at":123.75}"#)
    #expect(numericUsage.fetchedAt == 123)

    let tokens = try decode(
        CloudTokensResponse.self,
        #"{"totals":{"input":100,"output":20,"cache_read":60,"cache_creation":4,"uncached_input":40,"total":120,"turns":3},"series":[{"day":"2026-09-27","input":100,"output":20,"cache_read":60,"total":120,"turns":3}],"by_provider":[{"label":"OpenAI","input":100,"output":20,"cache_read":60,"total":120,"turns":3}],"fetched_at":123,"revision":"rev-1","reconciling":false,"future":true}"#
    )
    #expect(tokens.totals.inputPlusOutput == 120)
    #expect(tokens.totals.cacheHitPercent == 60)
    #expect(tokens.series.first?.id == "2026-09-27")
    #expect(tokens.byProvider.first?.id == "OpenAI")
}

@Test func tokenTotalsNeverAddCacheReadToInputPlusOutput() throws {
    let counts = try decode(
        CloudTokenCounts.self,
        #"{"input":120,"output":30,"cache_read":100,"total":250}"#
    )
    #expect(counts.inputPlusOutput == 150)
    #expect(counts.cacheHitPercent == (100.0 / 120.0) * 100.0)
    #expect(CloudTokenCounts().cacheHitPercent == 0)
}

@Test func decodesProviderExtrasAndDailyTokenDetails() throws {
    let usage = try decode(
        CloudUsageResponse.self,
        #"{"providers":[{"id":"deepseek","name":"DeepSeek","provider_name":"DeepSeek API","extra_info":[["Balance","$12.50"],["Last used","today"]],"windows":[]}]}"#
    )
    #expect(usage.providers.first?.providerName == "DeepSeek API")
    #expect(usage.providers.first?.extraInfo == [["Balance", "$12.50"], ["Last used", "today"]])

    let window = try decode(
        CloudUsageWindow.self,
        #"{"label":"week","percent_used":37.5,"percent_left":0}"#
    )
    #expect(window.remainingPercent == 62.5)
    let reported = try decode(
        CloudUsageWindow.self,
        #"{"label":"day","percent_used":85,"percent_left":20}"#
    )
    #expect(reported.remainingPercent == 20)

    let point = try decode(
        CloudTokenSeriesPoint.self,
        #"{"day":"2026-09-27","input":100,"output":25,"cache_read":40,"turns":3,"by_provider":[{"label":"OpenAI","input":90,"output":20,"turns":2}]}"#
    )
    #expect(point.inputPlusOutput == 125)
    #expect(point.cacheHitPercent == 40)
    #expect(point.uncachedInput == 60)
    #expect(point.byProvider.first?.label == "OpenAI")
    #expect(point.byProvider.first?.input == 90)
}

@Test func decodesSessionsMessagesMetadataAndModelPayloads() throws {
    let sessions = try decode(
        CloudSessionsResponse.self,
        #"{"sessions":[{"id":"session_abc","title":"","short_name":"abc","working_dir":"/repo","status":"Active","alive":true,"last_active_at":10,"created_at":9,"is_internal":false,"provider":"openai-oauth","model":"gpt-6-luna","parent_id":null,"reasoning_effort":"max","saved":true,"future":"ignored"}],"counts":{"total":1,"alive":1},"revision":"list-r"}"#
    )
    #expect(sessions.totalCount == 1)
    #expect(sessions.aliveCount == 1)
    #expect(sessions.sessions.first?.displayTitle == "abc")

    let response = try decode(
        CloudSessionMessagesResponse.self,
        #"{"session":{"id":"session_abc","title":"Chat","short_name":"abc","working_dir":"/repo","status":"Active","alive":true,"provider":"zai","model":"glm-5.3-flash","reasoning_effort":"high"},"messages":[{"id":"m1","role":"assistant","content":"hello","timestamp":5,"reasoning":"thought","tool_calls":[{"id":"t1","name":"bash","intent":"run","input":"ls","output":"ok","status":"succeeded"}],"input_tokens":8,"display_role":"assistant","is_machine":false}],"page":{"next_older":"old","next_newer":"new"},"revision":"window-r","token_totals":{"input":9,"output":2},"fetched_at":100}"#
    )
    #expect(response.messages.first?.toolCalls.first?.name == "bash")
    #expect(response.page.nextOlder == "old")
    #expect(response.tokenTotals.input == 9)
    #expect(response.session.model == "glm-5.3-flash")

    let meta = try decode(
        CloudSessionMetaResponse.self,
        #"{"session":{"id":"session_abc"},"todos":[{"id":"todo1","content":"ship","status":"pending","priority":"high","confidence":"high","group":"app"}],"swarm_workers":[{"id":"session_worker","short_name":"worker","label":"ios","title":"iOS","status":"Active","alive":true,"model":"gpt-6-luna","provider":"openai","working_dir":"/repo","last_active_at":4,"todos_completed":1,"todos_total":2,"todos":[],"output_tail":"done"}],"token_totals":{"input":4,"output":2},"revision":"meta-r","fetched_at":200}"#
    )
    #expect(meta.todos.first?.group == "app")
    #expect(meta.swarmWorkers.first?.todosCompleted == 1)

    let models = try decode(
        CloudModelsResponse.self,
        #"{"selected_model":"openai-oauth:gpt-6-luna","default_effort":"max","efforts":["low","max"],"models":[{"id":"m","model":"gpt-6-luna","provider":"openai-oauth","provider_label":"OpenAI","label":"GPT-6 Luna","available":true,"context_window":1050000}],"fetched_at":300}"#
    )
    #expect(models.selectedModel == "openai-oauth:gpt-6-luna")
    #expect(models.models.first?.contextWindow == 1_050_000)
}

@Test func decodesBrainAndFlexibleGraphPayloads() throws {
    let page = try decode(
        CloudBrainPage.self,
        ##"{"path":"Docs/test.md","mtime":12,"revision":"r1","tags":["ios"],"title":"Test","content":"# Test"}"##
    )
    #expect(page.id == "Docs/test.md")
    #expect(page.content == "# Test")

    let summary = try decode(
        CloudBrainPageSummary.self,
        #"{"path":"Docs/test.md","mtime":12,"size":8,"tags":["ios"],"title":"Test","revision":"r1"}"#
    )
    #expect(summary.size == 8)

    let results = try decode(
        [CloudBrainSearchResult].self,
        #"[{"path":"Docs/test.md","snippet":"hello"}]"#
    )
    #expect(results.first?.id == "Docs/test.md:hello")

    let graph = try decode(
        CloudGraphResponse.self,
        #"{"nodes":[{"id":12,"label":"Node","file":"node.rs","degree":3,"community":4,"community_name":"Core"}],"links":[{"source":12,"target":"13"}],"total_nodes":1,"total_links":1,"trimmed":false,"future":"ignored"}"#
    )
    #expect(graph.nodes.first?.id == "12")
    #expect(graph.nodes.first?.community == "Core")
    #expect(graph.links.first?.source == "12")
    #expect(graph.links.first?.id == "12->13")
}

@Test func decodesAuthSessionAndActionResponsePayloads() throws {
    let login = try decode(CloudAuthLoginResponse.self, #"{"token":"device-token","future":1}"#)
    #expect(login.token == "device-token")

    let me = try decode(
        CloudAuthMe.self,
        #"{"username":"admin","usage":{"day":{"input":10,"output":5,"total":15},"month":{"input":100,"output":50,"total":150}},"caps":{"daily_tokens":1000,"monthly_tokens":null}}"#
    )
    #expect(me.username == "admin")
    #expect(me.usage.day.total == 15)
    #expect(me.usage.month.output == 50)
    #expect(me.caps.dailyTokens == 1000)
    #expect(me.caps.monthlyTokens == nil)

    let focus = try decode(CloudGatewayFocusResponse.self, #"{"session_id":"session_focus"}"#)
    #expect(focus.sessionId == "session_focus")
    let unfocused = try decode(CloudGatewayFocusResponse.self, #"{"session_id":null}"#)
    #expect(unfocused.sessionId == nil)

    let created = try decode(
        CloudCreateSessionResponse.self,
        #"{"session_id":"session_new","working_dir":"/home/ubuntu"}"#
    )
    #expect(created.sessionId == "session_new")

    let action = try decode(
        CloudSessionActionResponse.self,
        #"{"ok":true,"session_id":"session_abc","action":"message","delivery":"sent","detail":null,"deduplicated":true,"client_op_id":"op-123"}"#
    )
    #expect(action.ok)
    #expect(action.sessionId == "session_abc")
    #expect(action.deduplicated == true)
    #expect(action.clientOpId == "op-123")
    #expect(action.handoff == nil)

    let handoff = try decode(
        CloudSessionActionResponse.self,
        #"{"ok":true,"session_id":"session_abc","action":"handoff","delivery":"handoff","detail":"https://discord.com/channels/g/t","handoff":{"thread_url":"https://discord.com/channels/g/t","thread_name":"Fix reconnect","channel_name":"handoffs","guild_name":"jcode"}}"#
    )
    #expect(handoff.handoff?.threadName == "Fix reconnect")
    #expect(handoff.handoff?.channelName == "handoffs")
    #expect(handoff.handoff?.guildName == "jcode")

    let request = CloudSessionActionRequest(action: "message", content: "hello", clientOpId: "op-123")
    let requestJSON = try JSONSerialization.jsonObject(with: JSONEncoder().encode(request)) as? [String: Any]
    #expect(requestJSON?["client_op_id"] as? String == "op-123")
}

@Test func replaceTranscriptKeepsMachineMessagesAndUpdatesSessionMetadata() throws {
    let response = try decode(
        CloudSessionMessagesResponse.self,
        #"{"session":{"id":"session_abc","title":"Hydrated","short_name":"abc","provider":"zai","model":"glm-5.3-flash","reasoning_effort":"high"},"messages":[{"id":"u1","role":"user","content":"prompt","is_machine":false},{"id":"m1","role":"user","content":"internal note","is_machine":true},{"id":"a1","role":"assistant","content":"answer","tool_calls":[{"id":"t1","name":"bash","input":"pwd","output":"/repo","status":"running"}]}],"page":{},"revision":"rev","token_totals":{"input":80,"output":12},"fetched_at":1}"#
    )

    let state = SessionReducer.replaceTranscript(
        in: SessionState(),
        with: response.messages,
        session: response.session,
        tokenTotals: response.tokenTotals
    )
    #expect(state.transcript.count == 3)
    #expect(state.transcript.map(\.text) == ["prompt", "internal note", "answer"])
    #expect(state.transcript[1].isMachine)
    #expect(TranscriptTurnGrouper.group(state.transcript)[0].machineItems.count == 1)
    #expect(state.transcript[2].toolCalls.first?.status == .running)
    #expect(state.sessionID == "session_abc")
    #expect(state.sessionTitle == "Hydrated")
    #expect(state.modelName == "glm-5.3-flash")
    #expect(state.providerName == "zai")
    #expect(state.reasoningEffort == "high")
    #expect(state.tokenInput == 80)
    #expect(state.tokenOutput == 12)
}

@Test func replaceTranscriptUsesStableIDsAndRunningSessionStatus() throws {
    let response = try decode(
        CloudSessionMessagesResponse.self,
        #"{"session":{"id":"session_stable","status":"running","alive":true},"messages":[{"id":"rest-message-1","role":"assistant","content":"thinking","tool_calls":[{"id":"tool-1","name":"bash","input":"pwd","status":"running"}]}],"page":{}}"#
    )
    let first = SessionReducer.replaceTranscript(
        in: SessionState(), with: response.messages, session: response.session
    )
    let second = SessionReducer.replaceTranscript(
        in: SessionState(), with: response.messages, session: response.session
    )
    #expect(first.transcript.first?.id == second.transcript.first?.id)
    #expect(first.isProcessing)
}

@Test func replaceTranscriptPreservesAndGroupsExpandedPlanningPrompts() throws {
    let response = try decode(
        CloudSessionMessagesResponse.self,
        #"{"session":{"id":"session_prompts"},"messages":[{"id":"plan","role":"user","content":"You are entering planning mode.\n\nGoal: write a focused plan\n\nYour job is to produce a clear, concrete plan inside ```plan.","is_machine":false},{"id":"continue","role":"user","content":"You are continuing this session.\n\nContinue where you left off.\n\nAdditional instructions: check the current behavior","is_machine":false},{"id":"answer","role":"assistant","content":"answer"}],"page":{}}"#
    )
    let state = SessionReducer.replaceTranscript(in: SessionState(), with: response.messages)
    #expect(state.transcript.count == 3)
    let turns = TranscriptTurnGrouper.group(state.transcript)
    #expect(turns.map { $0.userEntry?.text } == [
        "/plan write a focused plan", "/continue check the current behavior"
    ])
    #expect(turns[1].assistantEntries.first?.entry.text == "answer")
}

@Test func historyPreservesExpandedPlanningPromptsForCommandLabels() throws {
    let history = #"{"type":"history","id":1,"session_id":"session_prompts","messages":[{"role":"user","content":"You are entering planning mode.\n\nGoal: write a focused plan\n\nYour job is to produce a clear, concrete plan inside ```plan."},{"role":"user","content":"You are continuing this session.\n\nContinue where you left off.\n\nAdditional instructions: check the current behavior"}]}"#
    let event = try ServerEvent.decode(line: history)
    let state = SessionReducer.reduce(SessionState(), .event(event))
    #expect(state.transcript.count == 2)
    #expect(TranscriptTurnGrouper.group(state.transcript).map { $0.userEntry?.text } == [
        "/plan write a focused plan", "/continue check the current behavior"
    ])
}

@Test func historyPreservesRicherRESTTranscriptAndFoldsMachineUserMessages() throws {
    let rest = try decode(
        CloudSessionMessagesResponse.self,
        #"{"session":{"id":"session_abc","title":"REST title","provider":"zai","model":"glm-5.3-flash"},"messages":[{"id":"user-1","role":"user","content":"real prompt"},{"id":"assistant-1","role":"assistant","content":"answer","reasoning":"private reasoning","tool_calls":[{"id":"tool-1","name":"bash","input":"pwd","output":"/repo","status":"succeeded"}]},{"id":"user-2","role":"user","content":"follow-up"},{"id":"assistant-2","role":"assistant","content":"follow-up answer"}],"page":{},"token_totals":{"input":30,"output":4}}"#
    )
    let hydrated = SessionReducer.replaceTranscript(
        in: SessionState(), with: rest.messages, session: rest.session, tokenTotals: rest.tokenTotals
    )
    let history = ServerEvent.HistoryPayload(
        id: 5,
        sessionID: "session_abc",
        messages: [
            HistoryMessage(role: "user", content: "real prompt"),
            HistoryMessage(role: "user", content: "[auto] runtime context"),
            HistoryMessage(role: "user", content: "<system-reminder>internal</system-reminder>"),
            HistoryMessage(role: "assistant", content: "answer")
        ],
        providerName: "openai-oauth",
        providerModel: "gpt-6-luna",
        availableModels: ["gpt-6-luna"],
        totalTokens: .init(input: 40, output: 8),
        allSessions: ["session_abc", "session_other"],
        serverVersion: "v0.88.0",
        displayTitle: "WebSocket title",
        reasoningEffort: "high"
    )

    let updated = SessionReducer.reduce(hydrated, .event(.history(history)))
    #expect(updated.transcript == hydrated.transcript)
    #expect(updated.transcript[1].reasoning == "private reasoning")
    #expect(updated.transcript[1].toolCalls.first?.name == "bash")
    #expect(updated.sessionID == "session_abc")
    #expect(updated.sessionTitle == "WebSocket title")
    #expect(updated.providerName == "openai-oauth")
    #expect(updated.modelName == "gpt-6-luna")
    #expect(updated.availableModels == ["gpt-6-luna"])
    #expect(updated.allSessions == ["session_abc", "session_other"])
    #expect(updated.serverVersion == "v0.88.0")
    #expect(updated.reasoningEffort == "high")
    #expect(updated.tokenInput == 40)
    #expect(updated.tokenOutput == 8)

    let unhydrated = SessionReducer.reduce(
        SessionState(),
        .event(.history(.init(
            id: 6,
            sessionID: "session_machine",
            messages: [
                HistoryMessage(role: "user", content: "visible question"),
                HistoryMessage(role: "user", content: "🐝 **Swarm await finished** (1/1)"),
                HistoryMessage(role: "user", content: "Broadcast from another session")
            ]
        )))
    )
    #expect(unhydrated.transcript.map(\.text) == [
        "visible question", "🐝 **Swarm await finished** (1/1)", "Broadcast from another session"
    ])
    let turns = TranscriptTurnGrouper.group(unhydrated.transcript)
    #expect(turns.count == 1)
    #expect(turns[0].userEntry?.text == "visible question")
    #expect(turns[0].machineItems.count == 2)
}

@Test func gatewayAndOlderCredentialsKeepCloudDefaults() throws {
    let gateway = Gateway(host: "jcode-cloud")
    #expect(gateway.cloudBaseURL.absoluteString == "http://jcode-cloud:8080")
    #expect(Gateway.defaultTailscaleHost == "jcode-cloud")
    #expect(Gateway.fallbackTailscaleIP == "100.69.126.47")

    // Credentials saved before login existed still decode; the old gateway port is ignored.
    let old = try decode(
        ServerCredential.self,
        #"{"host":"jcode-cloud","port":7643,"token":"tok","serverName":"jcode","serverVersion":"1","pairedAt":0}"#
    )
    #expect(old.cloudPort == Gateway.defaultCloudPort)
    #expect(old.usesTLS == false)
    #expect(old.gateway.cloudBaseURL.absoluteString == "http://jcode-cloud:8080")
    #expect(old.id == "http://jcode-cloud:8080")
}

// Both use CloudMockURLProtocol's shared handler, so they must not run in parallel.
@Suite(.serialized) struct CloudMockTransportTests {
@Test func cloudAPIConstructsURLsAndMaps409BrainSave() async throws {
    let session = mockSession()
    let client = CloudAPIClient(
        baseURL: URL(string: "https://cloud.example:8080")!,
        session: session
    )
    CloudMockURLProtocol.state.setHandler { _ in
        let body = Data(#"{"sessions":[],"counts":{"total":0,"alive":0},"revision":"r"}"#.utf8)
        return (200, body)
    }

    let list = try await client.fetchSessions(limit: 12, query: "foo bar")
    #expect(list.sessions.isEmpty)
    let capturedURL = CloudMockURLProtocol.state.lastURL()
    #expect(capturedURL?.path == "/api/v2/sessions")
    let components = capturedURL.flatMap { URLComponents(url: $0, resolvingAgainstBaseURL: false) }
    #expect(components?.queryItems?.first(where: { $0.name == "limit" })?.value == "12")
    #expect(components?.queryItems?.first(where: { $0.name == "query" })?.value == "foo bar")

    CloudMockURLProtocol.state.setHandler { _ in
        (409, Data(#"{"detail":"Page changed since it was loaded. Reload before saving."}"#.utf8))
    }
    do {
        _ = try await client.saveBrainPage(path: "Docs/test.md", content: "new", expectedRevision: "old")
        Issue.record("expected a stale revision error")
    } catch let error as CloudAPIError {
        #expect(error == .staleRevision("Page changed since it was loaded. Reload before saving."))
    }

    session.invalidateAndCancel()
}

@Test func cloudAPISendsBearerTokenAndMapsRejectedTokenToUnauthorized() async throws {
    let session = mockSession()
    let client = CloudAPIClient(
        baseURL: URL(string: "https://cloud.example")!,
        session: session,
        bearerToken: "device-token"
    )
    CloudMockURLProtocol.state.setHandler { _ in
        (200, Data(#"{"username":"admin","usage":{},"caps":{}}"#.utf8))
    }
    let me = try await client.me()
    #expect(me.username == "admin")
    #expect(CloudMockURLProtocol.state.lastURL()?.path == "/api/v2/auth/me")
    #expect(CloudMockURLProtocol.state.lastAuthorization() == "Bearer device-token")

    CloudMockURLProtocol.state.setHandler { _ in
        (401, Data(#"{"detail":"Invalid token"}"#.utf8))
    }
    do {
        _ = try await client.me()
        Issue.record("expected unauthorized")
    } catch let error as CloudAPIError {
        #expect(error == .unauthorized)
    }
    session.invalidateAndCancel()
}

@Test func cloudAPILoginPostsDeviceCredentialsAndMapsWrongPassword() async throws {
    let session = mockSession()
    let client = CloudAPIClient(baseURL: URL(string: "http://cloud.example:8080")!, session: session)
    CloudMockURLProtocol.state.setHandler { _ in
        (200, Data(#"{"token":"device-token"}"#.utf8))
    }
    let token = try await client.login(username: "admin", password: "secret", deviceName: "iPhone")
    #expect(token == "device-token")
    #expect(CloudMockURLProtocol.state.lastURL()?.path == "/api/v2/auth/login")
    #expect(CloudMockURLProtocol.state.lastAuthorization() == nil)
    let body = try JSONSerialization.jsonObject(with: CloudMockURLProtocol.state.lastBody() ?? Data()) as? [String: Any]
    #expect(body?["username"] as? String == "admin")
    #expect(body?["client"] as? String == "device")
    #expect(body?["device_name"] as? String == "iPhone")

    CloudMockURLProtocol.state.setHandler { _ in
        (401, Data(#"{"detail":"Invalid credentials"}"#.utf8))
    }
    do {
        _ = try await client.login(username: "admin", password: "wrong", deviceName: "iPhone")
        Issue.record("expected invalid credentials")
    } catch let error as CloudAPIError {
        #expect(error == .invalidCredentials)
    }
    session.invalidateAndCancel()
}

@Test func pushDeviceCallsUseTheirPathsAndBody() async throws {
    let client = CloudAPIClient(baseURL: URL(string: "https://cloud.example:8080")!, session: mockSession())
    CloudMockURLProtocol.state.setHandler { request in
        switch request.httpMethod {
        case "DELETE": (200, Data(#"{"ok":true,"removed":true}"#.utf8))
        case "POST": (200, Data(#"{"ok":true,"configured":true,"environment":"sandbox","events":["turn_finished","goal"],"updated_at":1}"#.utf8))
        default: (200, Data(#"{"configured":false,"events":[]}"#.utf8))
        }
    }

    let status = try await client.pushStatus()
    #expect(status.configured == false)
    #expect(CloudMockURLProtocol.state.lastURL()?.path == "/api/v2/push/status")

    let token = String(repeating: "ab", count: 32)
    let device = try await client.registerPushDevice(token: token, environment: .sandbox, events: [.turnFinished, .goal])
    #expect(device.events == ["turn_finished", "goal"])
    #expect(CloudMockURLProtocol.state.lastURL()?.path == "/api/v2/push/devices")
    let body = try JSONSerialization.jsonObject(with: CloudMockURLProtocol.state.lastBody() ?? Data()) as? [String: Any]
    #expect(body?["token"] as? String == token)
    #expect(body?["environment"] as? String == "sandbox")
    #expect(body?["events"] as? [String] == ["turn_finished", "goal"])

    try await client.unregisterPushDevice(token: token)
    #expect(CloudMockURLProtocol.state.lastURL()?.path == "/api/v2/push/devices/\(token)")
}
}

private func lastBodyString(_ data: Data?) -> String {
    String(decoding: data ?? Data(), as: UTF8.self)
}

@Test func multipartUploadBodyCarriesOneFilePartWithBytes() throws {
    let bytes = Data([0x89, 0x50, 0x4E, 0x47, 0x00, 0xFF])
    let body = CloudAPIClient.multipartBody(
        boundary: "BOUNDARY123", filename: "x.png", mimeType: "image/png", data: bytes
    )
    let text = String(decoding: body, as: UTF8.self)
    #expect(text.hasPrefix("--BOUNDARY123\r\n"))
    #expect(text.contains("Content-Disposition: form-data; name=\"file\"; filename=\"x.png\"\r\n"))
    #expect(text.contains("Content-Type: image/png\r\n\r\n"))
    #expect(text.hasSuffix("\r\n--BOUNDARY123--\r\n"))
    #expect(body.range(of: bytes) != nil)

    let hostile = CloudAPIClient.multipartBody(
        boundary: "B", filename: "a\"b\r\nc.txt", mimeType: "text/plain", data: Data()
    )
    let hostileText = String(decoding: hostile, as: UTF8.self)
    #expect(hostileText.contains("filename=\"a_b__c.txt\""))
}

@Suite(.serialized) struct CloudAttachmentTransportTests {
@Test func uploadAttachmentPostsMultipartAndDecodesRecord() async throws {
    AttachmentMockURLProtocol.state.setHandler { _ in
        (201, Data(#"{"id":"attachment_\#(String(repeating: "a", count: 32))","name":"x.png","size":6,"mime_type":"image/png","state":"pending"}"#.utf8))
    }
    let client = CloudAPIClient(baseURL: URL(string: "http://127.0.0.1:8081")!, session: attachmentMockSession())
    let uploaded = try await client.uploadAttachment(
        sessionID: "session_abc", data: Data([1, 2, 3, 4, 5, 6]), filename: "x.png", mimeType: "image/png"
    )
    #expect(uploaded.id == "attachment_" + String(repeating: "a", count: 32))
    #expect(uploaded.size == 6)
    #expect(uploaded.mimeType == "image/png")
    #expect(uploaded.state == "pending")
    #expect(AttachmentMockURLProtocol.state.lastURL()?.path == "/api/v2/sessions/session_abc/attachments")
    let body = lastBodyString(AttachmentMockURLProtocol.state.lastBody())
    #expect(body.contains("name=\"file\"; filename=\"x.png\""))
    #expect(body.contains("Content-Type: image/png"))
}

@Test func sessionActionIncludesAttachmentIDsOnlyWhenNonEmpty() async throws {
    AttachmentMockURLProtocol.state.setHandler { _ in
        (200, Data(#"{"ok":true,"session_id":"session_abc","action":"message","delivery":"queued"}"#.utf8))
    }
    let client = CloudAPIClient(baseURL: URL(string: "http://127.0.0.1:8081")!, session: attachmentMockSession())

    _ = try await client.performSessionAction(sessionID: "session_abc", action: "message", content: "hi")
    let without = try #require(JSONSerialization.jsonObject(with: AttachmentMockURLProtocol.state.lastBody() ?? Data()) as? [String: Any])
    #expect(without["attachment_ids"] == nil)

    let ids = ["attachment_" + String(repeating: "b", count: 32)]
    _ = try await client.performSessionAction(
        sessionID: "session_abc", action: "message", content: "hi", attachmentIDs: ids
    )
    let with = try #require(JSONSerialization.jsonObject(with: AttachmentMockURLProtocol.state.lastBody() ?? Data()) as? [String: Any])
    #expect(with["attachment_ids"] as? [String] == ids)
    #expect(with["content"] as? String == "hi")
}

@Test func decodesCloudSessionAttachmentRecord() throws {
    let attachment = try decode(
        CloudSessionAttachment.self,
        #"{"id":"attachment_0123456789abcdef0123456789abcdef","name":"notes.pdf","size":2048,"mime_type":"application/pdf","state":"sent","future":true}"#
    )
    #expect(attachment.id == "attachment_0123456789abcdef0123456789abcdef")
    #expect(attachment.name == "notes.pdf")
    #expect(attachment.size == 2048)
    #expect(attachment.mimeType == "application/pdf")
    #expect(attachment.state == "sent")

    let sparse = try decode(CloudSessionAttachment.self, #"{"id":"attachment_x"}"#)
    #expect(sparse.size == 0)
    #expect(sparse.name == "")
}
}

@Test func decodesAntigravityGroupedWindowsInAPIOrder() throws {
    let usage = try decode(
        CloudUsageResponse.self,
        #"{"providers":[{"id":"antigravity","name":"Antigravity","provider_name":"Antigravity","kind":"oauth","source":"cli","extra_info":[["Plan","Google AI Pro"]],"windows":[{"label":"Gemini weekly","percent_used":20,"percent_left":80,"reset_in":"3d","group":"Gemini Models","window":"weekly"},{"label":"Gemini 5-hour","percent_used":5,"percent_left":95,"group":"Gemini Models","window":"5h"},{"label":"Claude and GPT weekly","percent_used":60,"percent_left":40,"group":"Claude and GPT models","window":"weekly"},{"label":"Claude and GPT 5-hour","percent_used":90,"percent_left":10,"group":"Claude and GPT models","window":"5h"}]}]}"#
    )
    let provider = try #require(usage.providers.first)
    #expect(provider.id == "antigravity")
    #expect(provider.name == "Antigravity")
    #expect(provider.extraInfo == [["Plan", "Google AI Pro"]])
    #expect(provider.windows.map(\.label) == ["Gemini weekly", "Gemini 5-hour", "Claude and GPT weekly", "Claude and GPT 5-hour"])
    #expect(provider.windows.map(\.id) == provider.windows.map(\.label))
    #expect(provider.windows.map(\.group) == ["Gemini Models", "Gemini Models", "Claude and GPT models", "Claude and GPT models"])
    #expect(provider.windows.map(\.window) == ["weekly", "5h", "weekly", "5h"])
    #expect(provider.windows[3].remainingPercent == 10)

    let plain = try decode(CloudUsageWindow.self, #"{"label":"5-hour window","percent_used":1,"percent_left":99}"#)
    #expect(plain.group == nil)
    #expect(plain.window == nil)

    let manual = CloudUsageWindow(label: "Gemini weekly", percentUsed: 0, percentLeft: 100)
    #expect(manual.group == nil && manual.window == nil)
}
