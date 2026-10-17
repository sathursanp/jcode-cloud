import Foundation

private extension KeyedDecodingContainer {
    func value<T: Decodable>(_ type: T.Type, forKey key: Key, default fallback: T) -> T {
        do { return try decodeIfPresent(type, forKey: key) ?? fallback }
        catch { return fallback }
    }

    func optional<T: Decodable>(_ type: T.Type, forKey key: Key) -> T? {
        do { return try decodeIfPresent(type, forKey: key) }
        catch { return nil }
    }

    func stringOrNumber(forKey key: Key, default fallback: String = "") -> String {
        if let value = try? decode(String.self, forKey: key) { return value }
        if let value = try? decode(Int.self, forKey: key) { return String(value) }
        if let value = try? decode(Double.self, forKey: key) { return String(value) }
        return fallback
    }

    func integerOrNil(forKey key: Key) -> Int? {
        if let value = try? decode(Int.self, forKey: key) { return value }
        if let value = try? decode(Double.self, forKey: key) { return Int(value) }
        if let value = try? decode(String.self, forKey: key) {
            if let integer = Int(value) { return integer }
            if let double = Double(value) { return Int(double) }
        }
        return nil
    }

    func timestamp(forKey key: Key) -> Int {
        if let integer = integerOrNil(forKey: key) { return integer }
        guard let value = try? decode(String.self, forKey: key) else { return 0 }
        let formatter = ISO8601DateFormatter()
        var date = formatter.date(from: value)
        if date == nil {
            formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            date = formatter.date(from: value)
        }
        return date.map { Int($0.timeIntervalSince1970) } ?? 0
    }
}

public struct CloudHealthResponse: Codable, Equatable, Sendable {
    public var status: String
    public var version: String
    public var uptimeSecs: Double

    private enum CodingKeys: String, CodingKey { case status, version, uptimeSecs = "uptime_secs" }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        status = c.value(String.self, forKey: .status, default: "unknown")
        version = c.value(String.self, forKey: .version, default: "")
        uptimeSecs = c.value(Double.self, forKey: .uptimeSecs, default: 0)
    }
}

public struct CloudUsageWindow: Codable, Equatable, Sendable, Identifiable {
    public var id: String { label }
    public var label: String
    public var percentUsed: Double
    public var percentLeft: Double
    public var resetsAt: String?
    public var resetIn: String?
    /// Optional quota group, e.g. "Gemini Models" or "Claude and GPT models" (Antigravity).
    public var group: String?
    /// Optional window kind: "weekly" or "5h".
    public var window: String?

    public var remainingPercent: Double {
        max(0, min(100, percentLeft > 0 || percentUsed == 0 ? percentLeft : 100 - percentUsed))
    }

    private enum CodingKeys: String, CodingKey {
        case label, percentUsed = "percent_used", percentLeft = "percent_left"
        case resetsAt = "resets_at", resetIn = "reset_in", group, window
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        label = c.value(String.self, forKey: .label, default: "")
        percentUsed = c.value(Double.self, forKey: .percentUsed, default: 0)
        percentLeft = c.value(Double.self, forKey: .percentLeft, default: 0)
        resetsAt = c.optional(String.self, forKey: .resetsAt)
        resetIn = c.optional(String.self, forKey: .resetIn)
        group = c.optional(String.self, forKey: .group)
        window = c.optional(String.self, forKey: .window)
    }

    public init(
        label: String,
        percentUsed: Double,
        percentLeft: Double,
        resetsAt: String? = nil,
        resetIn: String? = nil,
        group: String? = nil,
        window: String? = nil
    ) {
        self.label = label
        self.percentUsed = percentUsed
        self.percentLeft = percentLeft
        self.resetsAt = resetsAt
        self.resetIn = resetIn
        self.group = group
        self.window = window
    }
}

public struct CloudUsageProvider: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var providerName: String
    public var kind: String
    public var source: String
    public var windows: [CloudUsageWindow]
    public var extraInfo: [[String]]
    public var lastUsed: String?
    public var missing: Bool
    public var error: String?

    private enum CodingKeys: String, CodingKey {
        case id, name, providerName = "provider_name", kind, source, windows
        case extraInfo = "extra_info", lastUsed = "last_used", missing, error
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.value(String.self, forKey: .id, default: "")
        name = c.value(String.self, forKey: .name, default: "")
        providerName = c.value(String.self, forKey: .providerName, default: "")
        kind = c.value(String.self, forKey: .kind, default: "")
        source = c.value(String.self, forKey: .source, default: "")
        windows = c.value([CloudUsageWindow].self, forKey: .windows, default: [])
        extraInfo = c.value([[String]].self, forKey: .extraInfo, default: [])
        lastUsed = c.optional(String.self, forKey: .lastUsed)
        missing = c.value(Bool.self, forKey: .missing, default: false)
        error = c.optional(String.self, forKey: .error)
    }
}

public struct CloudUsageResponse: Codable, Equatable, Sendable {
    public var providers: [CloudUsageProvider]
    public var fetchedAt: Int
    public var error: String?

    private enum CodingKeys: String, CodingKey { case providers, fetchedAt = "fetched_at", error }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        providers = c.value([CloudUsageProvider].self, forKey: .providers, default: [])
        fetchedAt = c.timestamp(forKey: .fetchedAt)
        error = c.optional(String.self, forKey: .error)
    }
}

public struct CloudTokenCounts: Codable, Equatable, Sendable {
    public var input: Int
    public var output: Int
    public var cacheRead: Int
    public var cacheCreation: Int
    public var uncachedInput: Int
    public var total: Int
    public var turns: Int

    public var inputPlusOutput: Int { input + output }
    public var cacheHitPercent: Double { input > 0 ? (Double(cacheRead) / Double(input)) * 100.0 : 0.0 }

    private enum CodingKeys: String, CodingKey {
        case input, output, cacheRead = "cache_read", cacheCreation = "cache_creation"
        case uncachedInput = "uncached_input", total, turns
    }

    public init(
        input: Int = 0, output: Int = 0, cacheRead: Int = 0,
        cacheCreation: Int = 0, uncachedInput: Int = 0, total: Int = 0, turns: Int = 0
    ) {
        self.input = input
        self.output = output
        self.cacheRead = cacheRead
        self.cacheCreation = cacheCreation
        self.uncachedInput = uncachedInput
        self.total = total
        self.turns = turns
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        input = c.value(Int.self, forKey: .input, default: 0)
        output = c.value(Int.self, forKey: .output, default: 0)
        cacheRead = c.value(Int.self, forKey: .cacheRead, default: 0)
        cacheCreation = c.value(Int.self, forKey: .cacheCreation, default: 0)
        uncachedInput = c.value(Int.self, forKey: .uncachedInput, default: 0)
        total = c.value(Int.self, forKey: .total, default: 0)
        turns = c.value(Int.self, forKey: .turns, default: 0)
    }
}

public struct CloudTokenSeriesPoint: Codable, Equatable, Sendable, Identifiable {
    public var id: String { day }
    public var day: String
    public var input: Int
    public var output: Int
    public var cacheRead: Int
    public var uncachedInput: Int
    public var total: Int
    public var turns: Int
    public var byProvider: [CloudTokenProvider]

    public var inputPlusOutput: Int { input + output }
    public var cacheHitPercent: Double { input > 0 ? (Double(cacheRead) / Double(input)) * 100.0 : 0.0 }

    private enum CodingKeys: String, CodingKey {
        case day, input, output, cacheRead = "cache_read", uncachedInput = "uncached_input"
        case total, turns, byProvider = "by_provider"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        day = c.value(String.self, forKey: .day, default: "")
        input = c.value(Int.self, forKey: .input, default: 0)
        output = c.value(Int.self, forKey: .output, default: 0)
        cacheRead = c.value(Int.self, forKey: .cacheRead, default: 0)
        uncachedInput = c.value(Int.self, forKey: .uncachedInput, default: max(0, input - cacheRead))
        total = c.value(Int.self, forKey: .total, default: 0)
        turns = c.value(Int.self, forKey: .turns, default: 0)
        byProvider = c.value([CloudTokenProvider].self, forKey: .byProvider, default: [])
    }
}

public struct CloudTokenProvider: Codable, Equatable, Sendable, Identifiable {
    public var id: String { label }
    public var label: String
    public var input: Int
    public var output: Int
    public var cacheRead: Int
    public var total: Int
    public var turns: Int

    private enum CodingKeys: String, CodingKey {
        case label, input, output, cacheRead = "cache_read", total, turns
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        label = c.value(String.self, forKey: .label, default: "")
        input = c.value(Int.self, forKey: .input, default: 0)
        output = c.value(Int.self, forKey: .output, default: 0)
        cacheRead = c.value(Int.self, forKey: .cacheRead, default: 0)
        total = c.value(Int.self, forKey: .total, default: 0)
        turns = c.value(Int.self, forKey: .turns, default: 0)
    }
}

public struct CloudTokensResponse: Codable, Equatable, Sendable {
    public var totals: CloudTokenCounts
    public var series: [CloudTokenSeriesPoint]
    public var byProvider: [CloudTokenProvider]
    public var fetchedAt: Int
    public var revision: String
    public var reconciling: Bool

    private enum CodingKeys: String, CodingKey {
        case totals, series, byProvider = "by_provider", fetchedAt = "fetched_at", revision, reconciling
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        totals = c.value(CloudTokenCounts.self, forKey: .totals, default: CloudTokenCounts())
        series = c.value([CloudTokenSeriesPoint].self, forKey: .series, default: [])
        byProvider = c.value([CloudTokenProvider].self, forKey: .byProvider, default: [])
        fetchedAt = c.timestamp(forKey: .fetchedAt)
        revision = c.value(String.self, forKey: .revision, default: "")
        reconciling = c.value(Bool.self, forKey: .reconciling, default: false)
    }
}

public struct CloudSessionSummary: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    public var title: String
    public var shortName: String
    public var workingDir: String
    public var status: String
    public var alive: Bool
    public var lastActiveAt: Int?
    public var createdAt: Int?
    public var isInternal: Bool
    public var provider: String
    public var model: String
    public var parentId: String?
    public var reasoningEffort: String
    public var saved: Bool

    public var displayTitle: String {
        if !title.isEmpty { return title }
        if !shortName.isEmpty { return shortName }
        return id
    }

    private enum CodingKeys: String, CodingKey {
        case id, title, shortName = "short_name", workingDir = "working_dir", status, alive
        case lastActiveAt = "last_active_at", createdAt = "created_at", isInternal = "is_internal"
        case provider, model, parentId = "parent_id", reasoningEffort = "reasoning_effort", saved
    }

    public init() {
        id = ""
        title = ""
        shortName = ""
        workingDir = ""
        status = "Unknown"
        alive = false
        lastActiveAt = nil
        createdAt = nil
        isInternal = false
        provider = ""
        model = ""
        parentId = nil
        reasoningEffort = ""
        saved = false
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.value(String.self, forKey: .id, default: "")
        title = c.value(String.self, forKey: .title, default: "")
        shortName = c.value(String.self, forKey: .shortName, default: "")
        workingDir = c.value(String.self, forKey: .workingDir, default: "")
        status = c.value(String.self, forKey: .status, default: "Unknown")
        alive = c.value(Bool.self, forKey: .alive, default: false)
        lastActiveAt = c.integerOrNil(forKey: .lastActiveAt)
        createdAt = c.integerOrNil(forKey: .createdAt)
        isInternal = c.value(Bool.self, forKey: .isInternal, default: false)
        provider = c.value(String.self, forKey: .provider, default: "")
        model = c.value(String.self, forKey: .model, default: "")
        parentId = c.optional(String.self, forKey: .parentId)
        reasoningEffort = c.value(String.self, forKey: .reasoningEffort, default: "")
        saved = c.value(Bool.self, forKey: .saved, default: false)
    }
}

public struct CloudSessionsResponse: Codable, Equatable, Sendable {
    public var sessions: [CloudSessionSummary]
    public var totalCount: Int
    public var aliveCount: Int
    public var revision: String

    private enum CodingKeys: String, CodingKey {
        case sessions, revision, totalCount = "total_count", aliveCount = "alive_count"
    }
    private enum AdditionalKeys: String, CodingKey { case counts }
    private enum CountKeys: String, CodingKey { case total, alive }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let additional = try decoder.container(keyedBy: AdditionalKeys.self)
        sessions = c.value([CloudSessionSummary].self, forKey: .sessions, default: [])
        revision = c.value(String.self, forKey: .revision, default: "")
        let counts = additional.optional(Counts.self, forKey: .counts)
        totalCount = c.value(Int.self, forKey: .totalCount, default: counts?.total ?? 0)
        aliveCount = c.value(Int.self, forKey: .aliveCount, default: counts?.alive ?? 0)
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(sessions, forKey: .sessions)
        try c.encode(revision, forKey: .revision)
        var additional = encoder.container(keyedBy: AdditionalKeys.self)
        var counts = additional.nestedContainer(keyedBy: CountKeys.self, forKey: .counts)
        try counts.encode(totalCount, forKey: .total)
        try counts.encode(aliveCount, forKey: .alive)
    }

    private struct Counts: Decodable {
        var total: Int
        var alive: Int
        private enum CodingKeys: String, CodingKey { case total, alive }
        init(from decoder: Decoder) throws {
            let c = try decoder.container(keyedBy: CodingKeys.self)
            total = c.value(Int.self, forKey: .total, default: 0)
            alive = c.value(Int.self, forKey: .alive, default: 0)
        }
    }
}

/// An image block in a transcript (tool screenshot or sent photo), served by the Cloud API.
public struct CloudTranscriptImage: Codable, Equatable, Sendable {
    /// Root-relative API path, e.g. `/api/v2/sessions/<id>/images/<message>/<block>`.
    public var url: String
    public var mediaType: String

    private enum CodingKeys: String, CodingKey { case url, mediaType = "media_type" }

    public init(url: String, mediaType: String) {
        self.url = url
        self.mediaType = mediaType
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        url = c.value(String.self, forKey: .url, default: "")
        mediaType = c.value(String.self, forKey: .mediaType, default: "")
    }
}

/// A session `/goal`: the objective and the judge loop's progress.
public struct CloudGoal: Codable, Equatable, Sendable {
    public var sessionId: String
    public var objective: String
    /// One of `active`, `paused`, `met`, `stopped`, `failed`.
    public var status: String
    public var turns: Int
    public var maxTurns: Int
    public var lastVerdict: String?
    public var lastReason: String
    public var judging: Bool

    private enum CodingKeys: String, CodingKey {
        case sessionId = "session_id", objective, status, turns, maxTurns = "max_turns"
        case lastVerdict = "last_verdict", lastReason = "last_reason", judging
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        sessionId = c.value(String.self, forKey: .sessionId, default: "")
        objective = c.value(String.self, forKey: .objective, default: "")
        status = c.value(String.self, forKey: .status, default: "paused")
        turns = c.value(Int.self, forKey: .turns, default: 0)
        maxTurns = c.value(Int.self, forKey: .maxTurns, default: 20)
        lastVerdict = c.optional(String.self, forKey: .lastVerdict)
        lastReason = c.value(String.self, forKey: .lastReason, default: "")
        judging = c.value(Bool.self, forKey: .judging, default: false)
    }

    public var isActive: Bool { status == "active" }
}

public struct CloudGoalClearResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var deleted: Bool
}

/// Session events a device can ask to be pushed. Raw values match the API.
public enum CloudPushEvent: String, Codable, CaseIterable, Sendable {
    case turnFinished = "turn_finished"
    case turnFailed = "turn_failed"
    case goal
    case sessionStopped = "session_stopped"
}

/// Which APNs host the server sends to: development builds get sandbox tokens.
public enum CloudPushEnvironment: String, Codable, Sendable {
    case sandbox
    case production
}

public struct CloudPushStatus: Codable, Equatable, Sendable {
    public var configured: Bool
}

public struct CloudPushDevice: Codable, Equatable, Sendable {
    public var ok: Bool
    public var configured: Bool
    public var environment: String
    public var events: [String]
}

public struct CloudPushDeviceRemoval: Codable, Equatable, Sendable {
    public var ok: Bool
    public var removed: Bool
}

public struct CloudTranscriptToolCall: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var intent: String
    public var input: String
    public var output: String
    public var error: String?
    public var status: String
    public var spawnedSessionId: String?
    public var images: [CloudTranscriptImage]

    private enum CodingKeys: String, CodingKey {
        case id, name, intent, input, output, error, status, spawnedSessionId = "spawned_session_id", images
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.value(String.self, forKey: .id, default: "")
        name = c.value(String.self, forKey: .name, default: "")
        intent = c.value(String.self, forKey: .intent, default: "")
        input = c.value(String.self, forKey: .input, default: "")
        output = c.value(String.self, forKey: .output, default: "")
        error = c.optional(String.self, forKey: .error)
        status = c.value(String.self, forKey: .status, default: "succeeded")
        spawnedSessionId = c.optional(String.self, forKey: .spawnedSessionId)
        images = c.value([CloudTranscriptImage].self, forKey: .images, default: [])
    }
}

public struct CloudTranscriptMessage: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    public var role: String
    public var content: String
    public var timestamp: Int?
    public var reasoning: String
    public var toolCalls: [CloudTranscriptToolCall]
    public var inputTokens: Int?
    public var displayRole: String?
    public var isMachine: Bool
    public var images: [CloudTranscriptImage]

    private enum CodingKeys: String, CodingKey {
        case id, role, content, timestamp, reasoning, toolCalls = "tool_calls"
        case inputTokens = "input_tokens", displayRole = "display_role", isMachine = "is_machine", images
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.value(String.self, forKey: .id, default: "")
        role = c.value(String.self, forKey: .role, default: "system")
        content = c.value(String.self, forKey: .content, default: "")
        timestamp = c.integerOrNil(forKey: .timestamp)
        reasoning = c.value(String.self, forKey: .reasoning, default: "")
        toolCalls = c.value([CloudTranscriptToolCall].self, forKey: .toolCalls, default: [])
        inputTokens = c.integerOrNil(forKey: .inputTokens)
        displayRole = c.optional(String.self, forKey: .displayRole)
        isMachine = c.value(Bool.self, forKey: .isMachine, default: false)
        images = c.value([CloudTranscriptImage].self, forKey: .images, default: [])
    }
}

public struct CloudTodoItem: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    public var content: String
    public var status: String
    public var priority: String
    public var confidence: String
    public var group: String?

    private enum CodingKeys: String, CodingKey { case id, content, status, priority, confidence, group }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.value(String.self, forKey: .id, default: "")
        content = c.value(String.self, forKey: .content, default: "")
        status = c.value(String.self, forKey: .status, default: "pending")
        priority = c.value(String.self, forKey: .priority, default: "medium")
        confidence = c.value(String.self, forKey: .confidence, default: "")
        group = c.optional(String.self, forKey: .group)
    }
}

public struct CloudSwarmWorker: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    public var shortName: String
    public var label: String
    public var title: String
    public var status: String
    public var alive: Bool
    public var model: String
    public var provider: String
    public var workingDir: String
    public var lastActiveAt: Int?
    public var todosCompleted: Int
    public var todosTotal: Int
    public var todos: [CloudTodoItem]
    public var outputTail: String

    private enum CodingKeys: String, CodingKey {
        case id, shortName = "short_name", label, title, status, alive, model, provider
        case workingDir = "working_dir", lastActiveAt = "last_active_at"
        case todosCompleted = "todos_completed", todosTotal = "todos_total", todos
        case outputTail = "output_tail"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.value(String.self, forKey: .id, default: "")
        shortName = c.value(String.self, forKey: .shortName, default: "")
        label = c.value(String.self, forKey: .label, default: "")
        title = c.value(String.self, forKey: .title, default: "")
        status = c.value(String.self, forKey: .status, default: "Unknown")
        alive = c.value(Bool.self, forKey: .alive, default: false)
        model = c.value(String.self, forKey: .model, default: "")
        provider = c.value(String.self, forKey: .provider, default: "")
        workingDir = c.value(String.self, forKey: .workingDir, default: "")
        lastActiveAt = c.integerOrNil(forKey: .lastActiveAt)
        todosCompleted = c.value(Int.self, forKey: .todosCompleted, default: 0)
        todosTotal = c.value(Int.self, forKey: .todosTotal, default: 0)
        todos = c.value([CloudTodoItem].self, forKey: .todos, default: [])
        outputTail = c.value(String.self, forKey: .outputTail, default: "")
    }
}

public struct CloudSessionTokenTotals: Codable, Equatable, Sendable {
    public var input: Int
    public var output: Int

    private enum CodingKeys: String, CodingKey { case input, output }

    public init(input: Int = 0, output: Int = 0) {
        self.input = input
        self.output = output
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        input = c.value(Int.self, forKey: .input, default: 0)
        output = c.value(Int.self, forKey: .output, default: 0)
    }
}

public struct CloudMessagePage: Codable, Equatable, Sendable {
    public var nextOlder: String?
    public var nextNewer: String?

    private enum CodingKeys: String, CodingKey { case nextOlder = "next_older", nextNewer = "next_newer" }

    public init(nextOlder: String? = nil, nextNewer: String? = nil) {
        self.nextOlder = nextOlder
        self.nextNewer = nextNewer
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        nextOlder = c.optional(String.self, forKey: .nextOlder)
        nextNewer = c.optional(String.self, forKey: .nextNewer)
    }
}

public struct CloudSessionMessagesResponse: Codable, Equatable, Sendable {
    public var session: CloudSessionSummary
    public var messages: [CloudTranscriptMessage]
    public var page: CloudMessagePage
    public var revision: String
    public var tokenTotals: CloudSessionTokenTotals
    public var fetchedAt: Int

    private enum CodingKeys: String, CodingKey {
        case session, messages, page, revision, tokenTotals = "token_totals", fetchedAt = "fetched_at"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        session = c.value(CloudSessionSummary.self, forKey: .session, default: CloudSessionSummary())
        messages = c.value([CloudTranscriptMessage].self, forKey: .messages, default: [])
        page = c.value(CloudMessagePage.self, forKey: .page, default: CloudMessagePage())
        revision = c.value(String.self, forKey: .revision, default: "")
        tokenTotals = c.value(CloudSessionTokenTotals.self, forKey: .tokenTotals, default: CloudSessionTokenTotals())
        fetchedAt = c.timestamp(forKey: .fetchedAt)
    }
}

public struct CloudSessionMetaResponse: Codable, Equatable, Sendable {
    public var session: CloudSessionSummary
    public var todos: [CloudTodoItem]
    public var swarmWorkers: [CloudSwarmWorker]
    public var tokenTotals: CloudSessionTokenTotals
    public var revision: String
    public var fetchedAt: Int

    private enum CodingKeys: String, CodingKey {
        case session, todos, swarmWorkers = "swarm_workers", tokenTotals = "token_totals"
        case revision, fetchedAt = "fetched_at"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        session = c.value(CloudSessionSummary.self, forKey: .session, default: CloudSessionSummary())
        todos = c.value([CloudTodoItem].self, forKey: .todos, default: [])
        swarmWorkers = c.value([CloudSwarmWorker].self, forKey: .swarmWorkers, default: [])
        tokenTotals = c.value(CloudSessionTokenTotals.self, forKey: .tokenTotals, default: CloudSessionTokenTotals())
        revision = c.value(String.self, forKey: .revision, default: "")
        fetchedAt = c.timestamp(forKey: .fetchedAt)
    }
}

public struct CloudModelOption: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    public var model: String
    public var provider: String
    public var providerLabel: String
    public var label: String
    public var available: Bool
    public var contextWindow: Int?
    /// "configured" or "default" (a fallback estimate). Nil when the server omits it.
    public var contextWindowSource: String?

    private enum CodingKeys: String, CodingKey {
        case id, model, provider, providerLabel = "provider_label", label, available
        case contextWindow = "context_window"
        case contextWindowSource = "context_window_source"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.value(String.self, forKey: .id, default: "")
        model = c.value(String.self, forKey: .model, default: "")
        provider = c.value(String.self, forKey: .provider, default: "")
        providerLabel = c.value(String.self, forKey: .providerLabel, default: "")
        label = c.value(String.self, forKey: .label, default: "")
        available = c.value(Bool.self, forKey: .available, default: true)
        contextWindow = c.integerOrNil(forKey: .contextWindow)
        contextWindowSource = c.optional(String.self, forKey: .contextWindowSource)
    }
}

public struct CloudModelsResponse: Codable, Equatable, Sendable {
    public var selectedModel: String
    public var defaultEffort: String
    public var efforts: [String]
    public var models: [CloudModelOption]
    public var fetchedAt: Int

    private enum CodingKeys: String, CodingKey {
        case selectedModel = "selected_model", defaultEffort = "default_effort", efforts, models
        case fetchedAt = "fetched_at"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        selectedModel = c.value(String.self, forKey: .selectedModel, default: "")
        defaultEffort = c.value(String.self, forKey: .defaultEffort, default: "max")
        efforts = c.value([String].self, forKey: .efforts, default: [])
        models = c.value([CloudModelOption].self, forKey: .models, default: [])
        fetchedAt = c.timestamp(forKey: .fetchedAt)
    }
}

/// `POST /api/v2/auth/login` with `client: "device"`: this device's bearer token.
public struct CloudAuthLoginResponse: Codable, Equatable, Sendable {
    public var token: String

    private enum CodingKeys: String, CodingKey { case token }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        token = c.value(String.self, forKey: .token, default: "")
    }
}

/// `GET /api/v2/gateway/focus`: the server's focused session, if any.
public struct CloudGatewayFocusResponse: Codable, Equatable, Sendable {
    public var sessionId: String?

    private enum CodingKeys: String, CodingKey { case sessionId = "session_id" }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        sessionId = c.optional(String.self, forKey: .sessionId)
    }
}

/// Tokens used in one period (a UTC day or month).
public struct CloudAuthUsagePeriod: Codable, Equatable, Sendable {
    public var input: Int
    public var output: Int
    public var total: Int

    private enum CodingKeys: String, CodingKey { case input, output, total }

    public init(input: Int = 0, output: Int = 0, total: Int = 0) {
        self.input = input
        self.output = output
        self.total = total
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        input = c.value(Int.self, forKey: .input, default: 0)
        output = c.value(Int.self, forKey: .output, default: 0)
        total = c.value(Int.self, forKey: .total, default: 0)
    }
}

public struct CloudAuthUsage: Codable, Equatable, Sendable {
    public var day: CloudAuthUsagePeriod
    public var month: CloudAuthUsagePeriod

    private enum CodingKeys: String, CodingKey { case day, month }

    public init(day: CloudAuthUsagePeriod = CloudAuthUsagePeriod(), month: CloudAuthUsagePeriod = CloudAuthUsagePeriod()) {
        self.day = day
        self.month = month
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        day = c.value(CloudAuthUsagePeriod.self, forKey: .day, default: CloudAuthUsagePeriod())
        month = c.value(CloudAuthUsagePeriod.self, forKey: .month, default: CloudAuthUsagePeriod())
    }
}

/// Token caps. A nil cap means unlimited.
public struct CloudAuthCaps: Codable, Equatable, Sendable {
    public var dailyTokens: Int?
    public var monthlyTokens: Int?

    private enum CodingKeys: String, CodingKey {
        case dailyTokens = "daily_tokens", monthlyTokens = "monthly_tokens"
    }

    public init(dailyTokens: Int? = nil, monthlyTokens: Int? = nil) {
        self.dailyTokens = dailyTokens
        self.monthlyTokens = monthlyTokens
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        dailyTokens = c.optional(Int.self, forKey: .dailyTokens)
        monthlyTokens = c.optional(Int.self, forKey: .monthlyTokens)
    }
}

/// `GET /api/v2/auth/me`: the signed-in user with usage against caps.
public struct CloudAuthMe: Codable, Equatable, Sendable {
    public var username: String
    public var usage: CloudAuthUsage
    public var caps: CloudAuthCaps

    private enum CodingKeys: String, CodingKey { case username, usage, caps }

    public init(username: String, usage: CloudAuthUsage = CloudAuthUsage(), caps: CloudAuthCaps = CloudAuthCaps()) {
        self.username = username
        self.usage = usage
        self.caps = caps
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        username = c.value(String.self, forKey: .username, default: "")
        usage = c.value(CloudAuthUsage.self, forKey: .usage, default: CloudAuthUsage())
        caps = c.value(CloudAuthCaps.self, forKey: .caps, default: CloudAuthCaps())
    }
}

public struct CloudCreateSessionResponse: Codable, Equatable, Sendable {
    public var sessionId: String
    public var workingDir: String

    private enum CodingKeys: String, CodingKey { case sessionId = "session_id", workingDir = "working_dir" }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        sessionId = c.value(String.self, forKey: .sessionId, default: "")
        workingDir = c.value(String.self, forKey: .workingDir, default: "")
    }
}

public struct CloudSessionActionRequest: Codable, Equatable, Sendable {
    public var action: String
    public var content: String?
    public var model: String?
    public var effort: String?
    public var urgent: Bool?
    public var clientOpId: String?

    private enum CodingKeys: String, CodingKey {
        case action, content, model, effort, urgent, clientOpId = "client_op_id"
    }

    public init(
        action: String,
        content: String? = nil,
        model: String? = nil,
        effort: String? = nil,
        urgent: Bool? = nil,
        clientOpId: String? = nil
    ) {
        self.action = action
        self.content = content
        self.model = model
        self.effort = effort
        self.urgent = urgent
        self.clientOpId = clientOpId
    }
}

public struct CloudSessionActionResponse: Codable, Equatable, Sendable {
    public var ok: Bool
    public var sessionId: String
    public var action: String
    public var delivery: String
    public var detail: String?
    public var deduplicated: Bool?
    public var clientOpId: String?
    /// The Discord thread, on a successful `handoff` action.
    public var handoff: CloudHandoffThread?

    private enum CodingKeys: String, CodingKey {
        case ok, sessionId = "session_id", action, delivery, detail
        case deduplicated, clientOpId = "client_op_id", handoff
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        ok = c.value(Bool.self, forKey: .ok, default: false)
        sessionId = c.value(String.self, forKey: .sessionId, default: "")
        action = c.value(String.self, forKey: .action, default: "")
        delivery = c.value(String.self, forKey: .delivery, default: "")
        detail = c.optional(String.self, forKey: .detail)
        deduplicated = c.optional(Bool.self, forKey: .deduplicated)
        clientOpId = c.optional(String.self, forKey: .clientOpId)
        handoff = c.optional(CloudHandoffThread.self, forKey: .handoff)
    }
}

public struct CloudHandoffThread: Codable, Equatable, Sendable {
    public var threadURL: String
    public var threadName: String
    public var channelName: String
    public var guildName: String

    private enum CodingKeys: String, CodingKey {
        case threadURL = "thread_url", threadName = "thread_name"
        case channelName = "channel_name", guildName = "guild_name"
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        threadURL = c.value(String.self, forKey: .threadURL, default: "")
        threadName = c.value(String.self, forKey: .threadName, default: "")
        channelName = c.value(String.self, forKey: .channelName, default: "")
        guildName = c.value(String.self, forKey: .guildName, default: "")
    }
}

public struct CloudBrainPageSummary: Codable, Equatable, Sendable, Identifiable {
    public var id: String { path }
    public var path: String
    public var mtime: Int
    public var size: Int
    public var tags: [String]
    public var title: String
    public var revision: String

    private enum CodingKeys: String, CodingKey { case path, mtime, size, tags, title, revision }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        path = c.value(String.self, forKey: .path, default: "")
        mtime = c.value(Int.self, forKey: .mtime, default: 0)
        size = c.value(Int.self, forKey: .size, default: 0)
        tags = c.value([String].self, forKey: .tags, default: [])
        title = c.value(String.self, forKey: .title, default: "")
        revision = c.value(String.self, forKey: .revision, default: "")
    }
}

public struct CloudBrainPage: Codable, Equatable, Sendable, Identifiable {
    public var id: String { path }
    public var path: String
    public var mtime: Int
    public var revision: String
    public var tags: [String]
    public var title: String
    public var content: String

    private enum CodingKeys: String, CodingKey { case path, mtime, revision, tags, title, content }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        path = c.value(String.self, forKey: .path, default: "")
        mtime = c.value(Int.self, forKey: .mtime, default: 0)
        revision = c.value(String.self, forKey: .revision, default: "")
        tags = c.value([String].self, forKey: .tags, default: [])
        title = c.value(String.self, forKey: .title, default: "")
        content = c.value(String.self, forKey: .content, default: "")
    }
}

public struct CloudBrainSearchResult: Codable, Equatable, Sendable, Identifiable {
    public var id: String { path + ":" + snippet }
    public var path: String
    public var snippet: String

    private enum CodingKeys: String, CodingKey { case path, snippet }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        path = c.value(String.self, forKey: .path, default: "")
        snippet = c.value(String.self, forKey: .snippet, default: "")
    }
}

public struct CloudGraphNode: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    public var label: String
    public var file: String?
    public var degree: Int
    public var community: String

    private enum CodingKeys: String, CodingKey { case id, label, file, degree, community }
    private enum AdditionalKeys: String, CodingKey { case communityName = "community_name" }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        let additional = try decoder.container(keyedBy: AdditionalKeys.self)
        id = c.stringOrNumber(forKey: .id)
        label = c.value(String.self, forKey: .label, default: "")
        file = c.optional(String.self, forKey: .file)
        degree = c.value(Int.self, forKey: .degree, default: 0)
        let name = additional.stringOrNumber(forKey: .communityName)
        community = name.isEmpty ? c.stringOrNumber(forKey: .community) : name
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.container(keyedBy: CodingKeys.self)
        try c.encode(id, forKey: .id)
        try c.encode(label, forKey: .label)
        try c.encodeIfPresent(file, forKey: .file)
        try c.encode(degree, forKey: .degree)
        try c.encode(community, forKey: .community)
    }
}

public struct CloudGraphLink: Codable, Equatable, Sendable, Identifiable {
    public var id: String { "\(source)->\(target)" }
    public var source: String
    public var target: String

    private enum CodingKeys: String, CodingKey { case source, target }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        source = c.stringOrNumber(forKey: .source)
        target = c.stringOrNumber(forKey: .target)
    }
}

public struct CloudGraphResponse: Codable, Equatable, Sendable {
    public var nodes: [CloudGraphNode]
    public var links: [CloudGraphLink]
    public var totalNodes: Int
    public var totalLinks: Int
    public var trimmed: Bool

    private enum CodingKeys: String, CodingKey {
        case nodes, links, totalNodes = "total_nodes", totalLinks = "total_links", trimmed
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        nodes = c.value([CloudGraphNode].self, forKey: .nodes, default: [])
        links = c.value([CloudGraphLink].self, forKey: .links, default: [])
        totalNodes = c.value(Int.self, forKey: .totalNodes, default: nodes.count)
        totalLinks = c.value(Int.self, forKey: .totalLinks, default: links.count)
        trimmed = c.value(Bool.self, forKey: .trimmed, default: false)
    }
}

public struct CloudSessionAttachment: Codable, Equatable, Sendable, Identifiable {
    public var id: String
    public var name: String
    public var size: Int
    public var mimeType: String
    public var state: String

    private enum CodingKeys: String, CodingKey { case id, name, size, mimeType = "mime_type", state }

    public init(id: String, name: String, size: Int, mimeType: String, state: String = "pending") {
        self.id = id
        self.name = name
        self.size = size
        self.mimeType = mimeType
        self.state = state
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = c.value(String.self, forKey: .id, default: "")
        name = c.value(String.self, forKey: .name, default: "")
        size = c.value(Int.self, forKey: .size, default: 0)
        mimeType = c.value(String.self, forKey: .mimeType, default: "application/octet-stream")
        state = c.value(String.self, forKey: .state, default: "")
    }
}
