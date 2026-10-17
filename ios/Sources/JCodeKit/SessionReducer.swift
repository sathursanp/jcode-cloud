import Foundation

/// One entry in the rendered transcript.
public struct TranscriptEntry: Equatable, Sendable, Identifiable {
    public enum Role: String, Sendable {
        case user
        case assistant
        case system
    }

    public struct ToolCall: Equatable, Sendable, Identifiable {
        public enum Status: Equatable, Sendable {
            case streamingInput
            case running
            case succeeded
            case failed(String)
        }

        public var id: String
        public var name: String
        public var input: String
        public var output: String
        public var status: Status
        public var intent: String
        /// Root-relative Cloud API paths of images the tool returned (e.g. screenshots).
        public var imagePaths: [String]

        public init(
            id: String, name: String, input: String = "", output: String = "",
            status: Status = .streamingInput, intent: String = "", imagePaths: [String] = []
        ) {
            self.id = id
            self.name = name
            self.input = input
            self.output = output
            self.status = status
            self.intent = intent
            self.imagePaths = imagePaths
        }
    }

    public var id: UUID
    public var role: Role
    public var text: String
    public var reasoning: String
    public var toolCalls: [ToolCall]
    /// True while this entry is still receiving streamed content.
    public var isStreaming: Bool
    /// True while this entry is a soft-interrupt waiting for the server to
    /// inject it at a safe point. Cleared by `soft_interrupt_injected`.
    public var isQueued: Bool
    /// Server timestamp for historical messages; live messages may omit it.
    public var timestamp: Date?
    /// Machine/context messages remain in the model and fold into turn activity.
    public var isMachine: Bool
    /// Root-relative Cloud API paths of images attached to this message (e.g. sent photos).
    public var imagePaths: [String]

    public init(
        id: UUID = UUID(),
        role: Role,
        text: String,
        reasoning: String = "",
        toolCalls: [ToolCall] = [],
        isStreaming: Bool = false,
        isQueued: Bool = false,
        timestamp: Date? = nil,
        isMachine: Bool = false,
        imagePaths: [String] = []
    ) {
        self.id = id
        self.role = role
        self.text = text
        self.reasoning = reasoning
        self.toolCalls = toolCalls
        self.isStreaming = isStreaming
        self.isQueued = isQueued
        self.timestamp = timestamp
        self.isMachine = isMachine
        self.imagePaths = imagePaths
    }
}

/// A transient, user-dismissible notice surfaced to the UI.
///
/// Covers out-of-band server signals that must never be silently dropped:
/// push notifications, interrupts, and context compaction events.
public struct Notice: Equatable, Sendable, Identifiable {
    public enum Kind: Equatable, Sendable {
        case info
        case notification
        case compaction
    }

    public var id: UUID
    public var kind: Kind
    public var message: String

    public init(id: UUID = UUID(), kind: Kind = .info, message: String) {
        self.id = id
        self.kind = kind
        self.message = message
    }
}

/// Full client-side session state derived from server events.
public struct SessionState: Equatable, Sendable {
    public var phase: ConnectionPhase
    public var transcript: [TranscriptEntry]
    public var sessionID: String?
    public var sessionTitle: String?
    public var allSessions: [String]
    /// Human titles for sessions in `allSessions`, keyed by session ID.
    /// Populated from `session_renamed` broadcasts and history payloads.
    public var sessionTitles: [String: String]
    public var isProcessing: Bool
    public var turnStartedAt: Date?
    public var lastTurnDurationSeconds: Int?
    public var isReasoning: Bool
    public var modelName: String?
    public var providerName: String?
    public var availableModels: [String]
    public var reasoningEffort: String?
    public var serverVersion: String?
    /// Cumulative session input tokens (server `token_totals`).
    public var tokenInput: UInt64
    /// Cumulative session output tokens (server `token_totals`).
    public var tokenOutput: UInt64
    /// Current context size: input tokens of the latest provider call. Nil
    /// until a live `tokens` event or a history window carries one.
    public var contextTokens: UInt64?
    public var statusDetail: String?
    /// Live turn-level provider phase (e.g. "authenticating", "waiting").
    public var serverPhase: String?
    /// What the running turn is doing: "thinking", "streaming", a tool name such as "bash",
    /// "sending context". Nil when no turn is running.
    public var turnPhase: String?
    public var errorBanner: String?
    public var notices: [Notice]
    /// Soft-interrupt messages queued mid-run, in send order, until the
    /// server confirms injection.
    public var pendingInterrupts: [String]

    public var hasPendingInterrupts: Bool { !pendingInterrupts.isEmpty }

    /// Human title for a session in the list, falling back to nil when unknown.
    public func title(forSession sessionID: String) -> String? {
        sessionTitles[sessionID]
    }

    public init() {
        phase = .disconnected
        transcript = []
        sessionID = nil
        sessionTitle = nil
        allSessions = []
        sessionTitles = [:]
        isProcessing = false
        turnStartedAt = nil
        lastTurnDurationSeconds = nil
        isReasoning = false
        modelName = nil
        providerName = nil
        availableModels = []
        reasoningEffort = nil
        serverVersion = nil
        tokenInput = 0
        tokenOutput = 0
        contextTokens = nil
        statusDetail = nil
        serverPhase = nil
        turnPhase = nil
        errorBanner = nil
        notices = []
        pendingInterrupts = []
    }
}

/// Local intents that mutate state without a server round-trip.
public enum LocalIntent: Equatable, Sendable {
    /// User submitted a message; append it optimistically.
    case userSentMessage(String)
    /// User queued a soft-interrupt message mid-run.
    case userQueuedInterrupt(String)
    /// User cancelled all queued soft-interrupts before they injected; the
    /// optimistic bubbles are removed because they will never reach the agent.
    case cancelledQueuedInterrupts
    /// Dismiss the current error banner.
    case dismissError
    /// Dismiss a transient notice by id.
    case dismissNotice(UUID)
    /// User cleared the conversation; wipe the transcript optimistically while
    /// keeping the connection and session metadata.
    case clearedConversation
    /// Reset everything (switching servers/sessions).
    case reset
}

/// Pure state machine turning connection output into session state.
///
/// All streaming, tool lifecycle, and history-sync behavior lives here so it
/// can be exhaustively unit tested on macOS without UI or network.
public enum SessionReducer {
    /// Replaces the rendered transcript with a window from the Cloud REST API.
    /// Synthetic context and machine messages are intentionally omitted.
    public static func replaceTranscript(
        in state: SessionState,
        with messages: [CloudTranscriptMessage],
        session: CloudSessionSummary? = nil,
        tokenTotals: CloudSessionTokenTotals? = nil,
        socketOwnsTurn: Bool = false
    ) -> SessionState {
        var state = state
        let wasProcessing = state.isProcessing
        let sameProcessingSession = session.map { $0.id == state.sessionID && state.isProcessing } ?? true
        if !sameProcessingSession {
            state.turnStartedAt = nil
            state.lastTurnDurationSeconds = nil
        }
        state.transcript = messages.map { message in
            let content = message.content
            let isMachine = TranscriptMachineClassifier.isMachineMessage(
                role: message.role,
                content: content,
                displayRole: message.displayRole,
                explicitlyMachine: message.isMachine
            )
            let role: TranscriptEntry.Role
            switch message.role.lowercased() {
            case "user": role = .user
            case "assistant": role = .assistant
            default: role = .system
            }
            let toolCalls = message.toolCalls.map { call in
                let status: TranscriptEntry.ToolCall.Status
                if let error = call.error {
                    status = .failed(error)
                } else {
                    switch call.status.lowercased() {
                    case "running", "executing": status = .running
                    case "streaming", "streaming_input", "input": status = .streamingInput
                    case "failed", "error": status = .failed("Tool failed")
                    default: status = .succeeded
                    }
                }
                return TranscriptEntry.ToolCall(
                    id: call.id,
                    name: call.name,
                    input: call.input,
                    output: call.output,
                    status: status,
                    intent: call.intent,
                    imagePaths: call.images.map(\.url)
                )
            }
            return TranscriptEntry(
                id: UUID(uuidString: message.id) ?? stableUUID(for: message.id),
                role: role,
                text: content,
                reasoning: message.reasoning,
                toolCalls: toolCalls,
                timestamp: message.timestamp.map(timestampDate),
                isMachine: isMachine,
                imagePaths: message.images.map(\.url)
            )
        }
        if let session {
            state.sessionID = session.id
            state.sessionTitle = session.displayTitle
            state.sessionTitles[session.id] = session.displayTitle
            state.modelName = session.model.isEmpty ? nil : session.model
            state.providerName = session.provider.isEmpty ? nil : session.provider
            state.reasoningEffort = session.reasoningEffort.isEmpty ? nil : session.reasoningEffort
            let runningStatuses = ["running", "streaming", "thinking", "processing"]
            let serverBusy = runningStatuses.contains(session.status.lowercased())
            // The session file has no status for the gap between model calls (sending context), so it
            // reads as idle mid-turn. While the live socket owns this session it ends the turn itself
            // (done, interrupted, error), and a refresh may only raise the busy state.
            state.isProcessing = serverBusy || (socketOwnsTurn && sameProcessingSession && wasProcessing)
        }
        if state.transcript.contains(where: { entry in
            entry.toolCalls.contains(where: {
                switch $0.status {
                case .running, .streamingInput: true
                case .succeeded, .failed: false
                }
            })
        }) {
            state.isProcessing = true
        }
        if state.isProcessing {
            startTurnIfNeeded(&state)
        } else if wasProcessing {
            finishTurn(&state)
        }
        if let tokenTotals {
            state.tokenInput = UInt64(max(0, tokenTotals.input))
            state.tokenOutput = UInt64(max(0, tokenTotals.output))
        }
        if let latest = messages.last(where: {
            $0.role.lowercased() == "assistant" && ($0.inputTokens ?? -1) >= 0
        }), let context = latest.inputTokens {
            state.contextTokens = UInt64(context)
        }
        return state
    }

    public static func reduce(_ state: SessionState, _ output: ConnectionOutput) -> SessionState {
        switch output {
        case .phase(let phase):
            return reducePhase(state, phase)
        case .event(let event):
            return reduceEvent(state, event)
        }
    }

    public static func reduce(_ state: SessionState, intent: LocalIntent) -> SessionState {
        var state = state
        switch intent {
        case .userSentMessage(let text):
            state.transcript.append(TranscriptEntry(role: .user, text: text))
            state.isProcessing = true
            state.turnPhase = "sending message"
            state.turnStartedAt = Date()
            state.lastTurnDurationSeconds = nil
            state.errorBanner = nil
        case .userQueuedInterrupt(let text):
            state.transcript.append(TranscriptEntry(role: .user, text: text, isQueued: true))
            state.pendingInterrupts.append(text)
        case .cancelledQueuedInterrupts:
            state.transcript.removeAll { $0.isQueued }
            state.pendingInterrupts = []
        case .dismissError:
            state.errorBanner = nil
        case .dismissNotice(let id):
            state.notices.removeAll { $0.id == id }
        case .clearedConversation:
            state.transcript = []
            state.isProcessing = false
            state.isReasoning = false
            state.turnPhase = nil
            state.turnStartedAt = nil
            state.lastTurnDurationSeconds = nil
            state.errorBanner = nil
        case .reset:
            state = SessionState()
        }
        return state
    }

    // MARK: - Phase

    private static func reducePhase(_ state: SessionState, _ phase: ConnectionPhase)
        -> SessionState
    {
        var state = state
        state.phase = phase
        switch phase {
        case .connected:
            state.errorBanner = nil
        case .failed(let reason):
            state.errorBanner = reason
            finishTurn(&state)
            state.isReasoning = false
        case .unauthorized:
            state.errorBanner = "Your sign-in has expired. Sign in again to continue."
            finishTurn(&state)
            state.isReasoning = false
        case .disconnected, .reconnecting:
            finishTurn(&state)
            state.isReasoning = false
            state.serverPhase = nil
            finishStreaming(&state)
        case .elsewhere:
            // Paused, not failed: the transcript stays and no error banner shows.
            // The card above the transcript explains the state.
            state.errorBanner = nil
            finishTurn(&state)
            state.isReasoning = false
            state.serverPhase = nil
            finishStreaming(&state)
        case .connecting:
            break
        }
        return state
    }

    // MARK: - Events

    private static func reduceEvent(_ state: SessionState, _ event: ServerEvent) -> SessionState {
        var state = state
        switch event {
        case .textDelta(let text):
            state.turnPhase = "streaming"
            withStreamingAssistant(&state) { $0.text += text }

        case .reasoningDelta(let text):
            state.isReasoning = true
            state.turnPhase = "thinking"
            withStreamingAssistant(&state) { $0.reasoning += text }

        case .reasoningDone:
            state.isReasoning = false

        case .textReplace(let text):
            withStreamingAssistant(&state) { $0.text = text }

        case .toolStart(let id, let name):
            state.turnPhase = name
            withStreamingAssistant(&state) { entry in
                entry.toolCalls.append(.init(id: id, name: name))
            }

        case .toolInput(let delta):
            withStreamingAssistant(&state) { entry in
                if !entry.toolCalls.isEmpty {
                    entry.toolCalls[entry.toolCalls.count - 1].input += delta
                }
            }

        case .toolExec(let id, let name):
            state.turnPhase = name
            withStreamingAssistant(&state) { entry in
                if let index = entry.toolCalls.firstIndex(where: { $0.id == id }) {
                    entry.toolCalls[index].status = .running
                } else {
                    entry.toolCalls.append(.init(id: id, name: name, status: .running))
                }
            }

        case .toolDone(let id, let name, let output, let error):
            state.turnPhase = "sending context"
            withStreamingAssistant(&state) { entry in
                if let index = entry.toolCalls.firstIndex(where: { $0.id == id }) {
                    entry.toolCalls[index].output = output
                    entry.toolCalls[index].status = error.map { .failed($0) } ?? .succeeded
                } else {
                    entry.toolCalls.append(
                        .init(
                            id: id, name: name, output: output,
                            status: error.map { .failed($0) } ?? .succeeded
                        ))
                }
            }

        case .messageEnd:
            if state.isProcessing { state.turnPhase = "sending context" }
            finishStreaming(&state)

        case .connectionPhase(let phase):
            state.serverPhase = phase.isEmpty ? nil : phase
            if !phase.isEmpty { state.turnPhase = phase }

        case .softInterruptInjected(let content, let displayRole, _, _):
            resolvePendingInterrupt(&state, content: content, displayRole: displayRole)

        case .retryRollback(let attempt, let max):
            // The provider is replaying the response from the top: discard all
            // partial output from the current attempt so it does not duplicate.
            if let last = state.transcript.indices.last, state.transcript[last].isStreaming {
                state.transcript.removeLast()
            }
            state.isReasoning = false
            state.statusDetail = "Retrying (\(attempt)/\(max))"
            state.turnPhase = "retrying (\(attempt)/\(max))"

        case .done:
            finishTurn(&state)
            state.isReasoning = false
            state.serverPhase = nil
            finishStreaming(&state)
            drainPendingInterrupts(&state)

        case .interrupted:
            finishTurn(&state)
            state.isReasoning = false
            state.serverPhase = nil
            finishStreaming(&state)
            drainPendingInterrupts(&state)
            state.notices.append(Notice(message: "Interrupted"))

        case .error(_, let message, let retryAfterSecs):
            finishTurn(&state)
            state.isReasoning = false
            state.serverPhase = nil
            finishStreaming(&state)
            if let retry = retryAfterSecs {
                state.errorBanner = "\(message) (retry in \(retry)s)"
            } else {
                state.errorBanner = message
            }

        case .tokenUsage(let input, _):
            // Live per-call usage: input is the current context size. It never
            // touches the cumulative totals, which come from token_totals.
            state.contextTokens = input

        case .statusDetail(let detail):
            state.statusDetail = detail
            if state.isProcessing, !detail.isEmpty { state.turnPhase = detail }

        case .state(_, let sessionID, _, let isProcessing):
            state.sessionID = sessionID
            if isProcessing {
                startTurnIfNeeded(&state)
            } else {
                finishTurn(&state)
            }

        case .sessionID(let sessionID):
            state.sessionID = sessionID

        case .sessionRenamed(let sessionID, let displayTitle):
            state.sessionTitles[sessionID] = displayTitle
            if state.sessionID == nil || state.sessionID == sessionID {
                state.sessionTitle = displayTitle
            }

        case .history(let payload):
            state = applyHistory(state, payload)

        case .modelChanged(_, let model, let error):
            if let error {
                state.errorBanner = error
            } else {
                state.modelName = model
            }

        case .reasoningEffortChanged(_, let effort, let error):
            if let error {
                state.errorBanner = error
            } else {
                state.reasoningEffort = effort
            }

        case .compactResult(_, let message, let success):
            if success {
                state.notices.append(Notice(kind: .compaction, message: message))
            } else {
                state.errorBanner = message
            }

        case .availableModelsUpdated(let models, let providerModel):
            state.availableModels = models
            if let providerModel {
                state.modelName = providerModel
            }

        case .compaction(let trigger, let tokensSaved):
            if let saved = tokensSaved, trigger != "background" {
                state.notices.append(
                    Notice(kind: .compaction, message: "Context compacted (\(saved) tokens saved)"))
            }

        case .notification(let fromName, let message):
            let prefix = fromName.map { "\($0): " } ?? ""
            state.notices.append(Notice(kind: .notification, message: prefix + message))

        case .reloading:
            state.notices.append(Notice(message: "Server is updating, reconnecting shortly"))

        case .sessionCloseRequested(let reason):
            finishTurn(&state)
            state.isReasoning = false
            finishStreaming(&state)
            state.errorBanner = reason.isEmpty ? "Server closed this session" : reason

        case .ack, .pong, .unknown:
            break
        }
        return state
    }

    private static func applyHistory(
        _ state: SessionState, _ payload: ServerEvent.HistoryPayload
    ) -> SessionState {
        var state = state
        let sameProcessingSession = state.sessionID == payload.sessionID && state.isProcessing
        if !sameProcessingSession {
            state.turnStartedAt = nil
            state.lastTurnDurationSeconds = nil
        }
        // REST folds tool results into assistant entries, while history sends each
        // tool result as its own message, so the counts differ even when both are
        // complete. Compare the last visible message instead of the count alone.
        let preserveRESTTranscript = state.sessionID == payload.sessionID
            && !state.transcript.isEmpty
            && (payload.messages.count <= state.transcript.count
                || historyIsCaughtUp(payload.messages, transcript: state.transcript))
        let previousTranscript = state.sessionID == payload.sessionID ? state.transcript : []
        state.sessionID = payload.sessionID
        state.providerName = payload.providerName ?? state.providerName
        state.modelName = payload.providerModel ?? state.modelName
        state.availableModels = payload.availableModels
        state.allSessions = payload.allSessions
        state.serverVersion = payload.serverVersion ?? state.serverVersion
        state.sessionTitle = payload.displayTitle ?? state.sessionTitle
        state.reasoningEffort = payload.reasoningEffort ?? state.reasoningEffort
        if let title = payload.displayTitle {
            state.sessionTitles[payload.sessionID] = title
        }
        // History replaces the transcript wholesale, so optimistic queued
        // bubbles are rebuilt from the server's authoritative view.
        state.pendingInterrupts = []
        if let totals = payload.totalTokens {
            state.tokenInput = totals.input
            state.tokenOutput = totals.output
        }
        if let latest = payload.messages.last(where: {
            $0.role.lowercased() == "assistant" && ($0.inputTokens ?? -1) >= 0
        }), let context = latest.inputTokens {
            state.contextTokens = UInt64(context)
        }

        // History replaces the transcript wholesale: it is the server's
        // authoritative view, used on connect and reconnect.
        if !preserveRESTTranscript {
            let rebuilt: [TranscriptEntry] = payload.messages.enumerated().compactMap { index, message in
                let isMachine = TranscriptMachineClassifier.isMachineMessage(
                    role: message.role,
                    content: message.content,
                    displayRole: message.displayRole,
                    explicitlyMachine: message.isMachine
                )
                let role: TranscriptEntry.Role
                switch message.role {
                case "user": role = .user
                case "assistant": role = .assistant
                case "system": role = .system
                default: return nil
                }
                var toolCalls: [TranscriptEntry.ToolCall] = []
                if let data = message.toolData {
                    toolCalls.append(
                        .init(
                            id: data.id,
                            name: data.name,
                            input: data.input,
                            output: data.output ?? "",
                            status: data.error.map { .failed($0) }
                                ?? (data.output != nil ? .succeeded : .running)
                        ))
                } else {
                    toolCalls = message.toolCalls.map { name in
                        .init(id: name, name: name, status: .succeeded)
                    }
                }
                if message.content.isEmpty && toolCalls.isEmpty && !isMachine { return nil }
                return TranscriptEntry(
                    id: stableUUID(for: "\(payload.sessionID):\(index):\(message.role):\(message.content)"),
                    role: role,
                    text: message.content,
                    toolCalls: toolCalls,
                    isMachine: isMachine
                )
            }
            // History carries no images or timestamps. Keep what the REST
            // transcript already showed, so they do not vanish when history lands.
            state.transcript = carryOverEnrichment(from: previousTranscript, to: rebuilt)
        }
        return state
    }

    /// True when the newest visible history message is the newest visible transcript
    /// entry, by (role, text). Then the transcript is not behind the server.
    private static func historyIsCaughtUp(
        _ messages: [HistoryMessage], transcript: [TranscriptEntry]
    ) -> Bool {
        guard
            let lastMessage = messages.last(where: {
                ($0.role == "user" || $0.role == "assistant") && !$0.content.isEmpty
            }),
            let lastEntry = transcript.last(where: {
                ($0.role == .user || $0.role == .assistant) && !$0.text.isEmpty
            })
        else { return false }
        return lastMessage.role == lastEntry.role.rawValue && lastMessage.content == lastEntry.text
    }

    /// Copies images and timestamps from the previous transcript onto a rebuilt one.
    /// Tool images match by tool call id, then by name within a matched message.
    /// Messages match by (role, text), paired from the tail so that a shorter REST
    /// window lines up with the newest messages.
    private static func carryOverEnrichment(
        from previous: [TranscriptEntry], to rebuilt: [TranscriptEntry]
    ) -> [TranscriptEntry] {
        var toolImages: [String: [String]] = [:]
        var messagesByKey: [String: [TranscriptEntry]] = [:]
        for entry in previous {
            for call in entry.toolCalls where !call.imagePaths.isEmpty {
                toolImages[call.id] = call.imagePaths
            }
            if !entry.text.isEmpty {
                messagesByKey[messageKey(entry), default: []].append(entry)
            }
        }
        var result = rebuilt
        for index in result.indices.reversed() {
            for callIndex in result[index].toolCalls.indices
            where result[index].toolCalls[callIndex].imagePaths.isEmpty {
                if let paths = toolImages[result[index].toolCalls[callIndex].id] {
                    result[index].toolCalls[callIndex].imagePaths = paths
                }
            }
            guard !result[index].text.isEmpty,
                let old = messagesByKey[messageKey(result[index])]?.popLast()
            else { continue }
            if result[index].imagePaths.isEmpty { result[index].imagePaths = old.imagePaths }
            if result[index].timestamp == nil { result[index].timestamp = old.timestamp }
            // Names-only history calls have no real id, so pair them by name, in order.
            var unusedCalls = old.toolCalls.filter { !$0.imagePaths.isEmpty }
            for callIndex in result[index].toolCalls.indices
            where result[index].toolCalls[callIndex].imagePaths.isEmpty {
                let name = result[index].toolCalls[callIndex].name
                if let match = unusedCalls.firstIndex(where: { $0.name == name }) {
                    result[index].toolCalls[callIndex].imagePaths = unusedCalls[match].imagePaths
                    unusedCalls.remove(at: match)
                }
            }
        }
        return result
    }

    private static func messageKey(_ entry: TranscriptEntry) -> String {
        "\(entry.role.rawValue)\n\(entry.text)"
    }

    private static func stableUUID(for value: String) -> UUID {
        var first: UInt64 = 14_695_981_039_346_656_037
        var second: UInt64 = 1_099_511_628_211
        for byte in value.utf8 {
            first = (first ^ UInt64(byte)) &* 1_099_511_628_211
            second = (second ^ UInt64(byte &+ 1)) &* 14_695_981_039_346_656_037
        }
        var bytes = withUnsafeBytes(of: first.bigEndian) { Array($0) }
        bytes += withUnsafeBytes(of: second.bigEndian) { Array($0) }
        bytes[6] = (bytes[6] & 0x0F) | 0x50
        bytes[8] = (bytes[8] & 0x3F) | 0x80
        return UUID(uuid: (
            bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], bytes[5], bytes[6], bytes[7],
            bytes[8], bytes[9], bytes[10], bytes[11], bytes[12], bytes[13], bytes[14], bytes[15]
        ))
    }

    private static func timestampDate(_ timestamp: Int) -> Date {
        Date(timeIntervalSince1970: Double(timestamp) / (timestamp < 1_000_000_000_000 ? 1 : 1_000))
    }

    private static func startTurnIfNeeded(_ state: inout SessionState) {
        if state.turnStartedAt == nil {
            state.turnStartedAt = Date()
            state.lastTurnDurationSeconds = nil
        }
        state.isProcessing = true
    }

    private static func finishTurn(_ state: inout SessionState) {
        if let startedAt = state.turnStartedAt {
            state.lastTurnDurationSeconds = Int(Date().timeIntervalSince(startedAt).rounded(.down))
        }
        state.turnStartedAt = nil
        state.isProcessing = false
        state.turnPhase = nil
    }

    // MARK: - Helpers

    /// Marks the matching queued soft-interrupt as delivered. If the injection
    /// came from another client (no optimistic bubble), appends the content so
    /// the transcript still reflects what the agent saw.
    private static func resolvePendingInterrupt(
        _ state: inout SessionState, content: String, displayRole: String?
    ) {
        if let index = state.pendingInterrupts.firstIndex(of: content) {
            state.pendingInterrupts.remove(at: index)
        }
        if let index = state.transcript.firstIndex(where: { $0.isQueued && $0.text == content })
            ?? state.transcript.firstIndex(where: { $0.isQueued })
        {
            state.transcript[index].isQueued = false
        } else {
            let role: TranscriptEntry.Role = displayRole == "system" ? .system : .user
            state.transcript.append(TranscriptEntry(role: role, text: content))
        }
    }

    /// The turn is over: anything still marked queued has either been consumed
    /// server-side or is moot, so stop showing it as pending.
    private static func drainPendingInterrupts(_ state: inout SessionState) {
        state.pendingInterrupts = []
        for index in state.transcript.indices where state.transcript[index].isQueued {
            state.transcript[index].isQueued = false
        }
    }

    /// Mutates the trailing streaming assistant entry, creating it if needed.
    private static func withStreamingAssistant(
        _ state: inout SessionState, _ mutate: (inout TranscriptEntry) -> Void
    ) {
        if let last = state.transcript.indices.last,
            state.transcript[last].role == .assistant,
            state.transcript[last].isStreaming
        {
            mutate(&state.transcript[last])
        } else {
            var entry = TranscriptEntry(role: .assistant, text: "", isStreaming: true)
            mutate(&entry)
            state.transcript.append(entry)
        }
    }

    private static func finishStreaming(_ state: inout SessionState) {
        if let last = state.transcript.indices.last, state.transcript[last].isStreaming {
            state.transcript[last].isStreaming = false
            // Drop fully-empty assistant stubs (e.g. tool-only turns that
            // were replaced or cancelled before any text arrived).
            if state.transcript[last].text.isEmpty
                && state.transcript[last].toolCalls.isEmpty
                && state.transcript[last].reasoning.isEmpty
            {
                state.transcript.removeLast()
            }
        }
    }
}
