import Foundation
import JCodeKit

@MainActor
extension AppModel {
    func sendDraft() {
        if session.phase == .elsewhere {
            // Takeover first, then the same draft goes out on connect.
            guard activeServer != nil else { return }
            sendAfterTakeover = true
            retryConnection()
            return
        }
        if !draftAttachments.isEmpty {
            sendDraftWithAttachments()
            return
        }
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { return }
        draft = ""
        guard text.first == "/" else {
            sendMessage(text)
            return
        }
        Task { await executeSlashCommand(text) }
    }

    func interrupt() {
        if let targetSessionID = actionSessionID {
            Task { await performAndHydrateAction("cancel", sessionID: targetSessionID) }
        } else {
            send { .cancel(id: $0) }
        }
    }

    func switchSession(_ sessionID: String) {
        guard let activeServer else { return }
        let summary = cloudSessions.first(where: { $0.id == sessionID })
        selectedTab = .chat
        rememberSession(sessionID)
        connect(to: activeServer, sessionID: sessionID, workingDir: summary?.workingDir ?? "/home/ubuntu")
        Task { await hydrateSession(sessionID: sessionID, summary: summary) }
    }

    func setModel(_ model: String) {
        if let targetSessionID = actionSessionID {
            Task { await performAndHydrateAction("set_model", sessionID: targetSessionID, model: model) }
        }
        else { send { .setModel(id: $0, model: model) } }
    }

    func setReasoningEffort(_ effort: String) {
        if let targetSessionID = actionSessionID {
            Task { await performAndHydrateAction("set_reasoning_effort", sessionID: targetSessionID, effort: effort) }
        }
        else { send { .setReasoningEffort(id: $0, effort: effort) } }
    }

    func compactConversation() {
        if let targetSessionID = actionSessionID {
            Task { await performAndHydrateAction("compact", sessionID: targetSessionID) }
        }
        else { send { .compact(id: $0) } }
    }

    func renameSession(_ title: String) {
        let cleaned = title.trimmingCharacters(in: .whitespacesAndNewlines)
        if let targetSessionID = actionSessionID {
            Task {
                await performAndHydrateAction(
                    "rename", sessionID: targetSessionID, content: cleaned.isEmpty ? nil : cleaned
                )
            }
        } else {
            send { .renameSession(id: $0, title: cleaned.isEmpty ? nil : cleaned) }
        }
    }

    func clearConversation() {
        if inspectingWorker == nil {
            session = SessionReducer.reduce(session, intent: .clearedConversation)
        } else {
            workerTranscript = []
        }
        if let targetSessionID = actionSessionID {
            Task { await performAndHydrateAction("clear", sessionID: targetSessionID) }
        }
        else { send { .clear(id: $0) } }
    }

    /// Commands suggested while the first word of the draft is typed, e.g. "/" or "/pl".
    var slashSuggestions: [ComposerCommand] {
        guard draft.hasPrefix("/"), !draft.contains(where: \.isWhitespace) else { return [] }
        return ComposerCommand.all.filter { $0.name.hasPrefix(draft) }
    }

    var slashSuggestionsVisible: Bool { !slashSuggestions.isEmpty }

    func executeSlashCommand(_ input: String) async {
        let parts = input.split(maxSplits: 1, whereSeparator: \.isWhitespace).map(String.init)
        let command = parts.first ?? input
        let argument = parts.dropFirst().first ?? ""
        switch command {
        case "/plan": sendMessage(planPrompt(argument))
        case "/continue": sendMessage(continuePrompt(argument))
        case "/compact": compactConversation()
        case "/clear": clearConversation()
        case "/new": await createNewSession(title: argument.isEmpty ? nil : argument)
        case "/rename": renameSession(argument)
        case "/model":
            if argument.isEmpty { showModelPicker = true } else { setModel(argument) }
        case "/effort":
            if argument.isEmpty { showModelPicker = true } else { setReasoningEffort(argument) }
        case "/goal": await runGoalCommand(argument)
        case "/handoff": await handOffSession(label: argument, announce: true)
        default: sendMessage(input)
        }
    }

    /// Hands the lead session off to a Discord thread. `announce` posts the outcome in the chat,
    /// for `/handoff`; the details sheet shows it from `handoffs` instead.
    func handOffSession(label: String? = nil, announce: Bool = false) async {
        guard let client = cloudClient, let sessionID = parentSessionID ?? session.sessionID else { return }
        let cleaned = label?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        handoffs[sessionID] = .sending
        let failure: String
        do {
            let result = try await client.performSessionAction(
                sessionID: sessionID,
                action: "handoff",
                content: cleaned.isEmpty ? nil : cleaned,
                clientOpId: UUID().uuidString
            )
            if result.ok {
                let threadURL = result.detail.flatMap { URL(string: $0) }.flatMap { $0.scheme?.hasPrefix("http") == true ? $0 : nil }
                let thread = result.handoff
                let fallbackName = cleaned.isEmpty ? (session.sessionTitle ?? "Session") : cleaned
                let threadName = thread.map(\.threadName).flatMap { $0.isEmpty ? nil : $0 } ?? fallbackName
                let channel = thread.map(\.channelName).flatMap { $0.isEmpty ? nil : "#\($0)" }
                let guild = thread.map(\.guildName).flatMap { $0.isEmpty ? nil : $0 }
                let place = [guild, channel].compactMap { $0 }.joined(separator: " › ")
                handoffs[sessionID] = .handedOff(
                    threadURL: threadURL, threadName: threadName, place: place.isEmpty ? nil : place, at: Date()
                )
                if announce {
                    session.notices.append(Notice(message: threadURL.map { "Handed off to Discord: \($0.absoluteString)" } ?? "Handed off to Discord"))
                }
                return
            }
            failure = result.detail ?? "Handoff failed."
        } catch {
            failure = error.localizedDescription
        }
        handoffs[sessionID] = .failed(failure)
        if announce { session.errorBanner = "Handoff failed: \(failure)" }
    }

    func createNewSession(title: String? = nil) async {
        guard let client = cloudClient else { return }
        do {
            let workingDir = cloudSessions.first(where: { $0.id == (parentSessionID ?? session.sessionID) })?.workingDir ?? "/home/ubuntu"
            let created = try await client.createSession(workingDir: workingDir, title: title)
            switchSession(created.sessionId)
            await refreshDashboard()
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }

    func sendMessage(_ text: String) {
        guard !text.isEmpty else { return }
        if let targetSessionID = actionSessionID {
            let action = session.isProcessing ? "soft_interrupt" : "message"
            if inspectingWorker == nil {
                let intent: LocalIntent = session.isProcessing
                    ? .userQueuedInterrupt(text)
                    : .userSentMessage(text)
                session = SessionReducer.reduce(session, intent: intent)
            } else {
                workerTranscript.append(TranscriptEntry(role: .user, text: text))
            }
            Task {
                await performAndHydrateAction(
                    action,
                    sessionID: targetSessionID,
                    content: text,
                    urgent: false
                )
            }
        } else if session.isProcessing {
            session = SessionReducer.reduce(session, intent: .userQueuedInterrupt(text))
            send { .softInterrupt(id: $0, content: text, urgent: false) }
        } else {
            session = SessionReducer.reduce(session, intent: .userSentMessage(text))
            send { .message(id: $0, content: text) }
        }
    }

    func performAction(
        _ action: String,
        sessionID: String,
        content: String? = nil,
        model: String? = nil,
        effort: String? = nil,
        urgent: Bool? = nil
    ) async {
        guard let client = cloudClient else { return }
        do {
            let result = try await client.performSessionAction(
                sessionID: sessionID,
                action: action,
                content: content,
                model: model,
                effort: effort,
                urgent: urgent,
                clientOpId: UUID().uuidString
            )
            if !result.ok { cloudState.errorMessage = result.detail ?? "Action failed." }
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }

    private var actionSessionID: String? {
        inspectingWorker?.id ?? parentSessionID ?? session.sessionID
    }

    private func performAndHydrateAction(
        _ action: String,
        sessionID: String,
        content: String? = nil,
        model: String? = nil,
        effort: String? = nil,
        urgent: Bool? = nil
    ) async {
        await performAction(
            action,
            sessionID: sessionID,
            content: content,
            model: model,
            effort: effort,
            urgent: urgent
        )
        await hydrateSession(sessionID: sessionID)
    }

    private func planPrompt(_ goal: String) -> String {
        let trimmed = goal.trimmingCharacters(in: .whitespacesAndNewlines)
        let goalLine = trimmed.isEmpty
            ? "Goal: produce a plan for the task or request currently in focus in this session. If the goal is ambiguous, infer the most useful interpretation from the recent conversation and repo state, and state your assumption.\n\n"
            : "Goal: \(trimmed)\n\n"
        return "You are entering planning mode.\n\n" + goalLine + "Your job is to produce a clear, concrete, actionable plan. Do NOT implement anything yet: do not edit files, write patches, or change git state. You may freely read, search, run read-only commands, and analyze the codebase so the plan is grounded in how things actually work.\n\nWhen the plan is ready, present it directly in your reply inside a fenced code block whose language is `plan` (```plan ... ```). Structure the plan inside the block with these sections: a top-level `# <short plan title>` heading, then Goal, Scope / affected areas, Approach (concrete ordered steps), Validation (how each part will be verified), and Open questions / decisions.\n\nKeep it tight and high-signal. Avoid speculative rewrites and busywork. After presenting the plan card, stop and wait for the user. Do not start implementing.\n\nOnly once the user approves, use the `todo` tool to turn the plan into an executable todo list and then begin the work."
    }

    private func continuePrompt(_ note: String) -> String {
        let extra = note.trimmingCharacters(in: .whitespacesAndNewlines)
        let instructions = extra.isEmpty ? "" : "\n\nAdditional instructions: \(extra)"
        return "You are continuing this session.\n\nContinue where you left off. Check any incomplete todos, interrupted work, or remaining steps in this session and proceed to completion.\(instructions)"
    }
}
