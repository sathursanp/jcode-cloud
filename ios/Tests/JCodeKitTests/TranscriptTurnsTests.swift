import Foundation
import Testing

@testable import JCodeKit

private func transcriptEntry(
    _ role: TranscriptEntry.Role,
    _ text: String,
    id: UUID = UUID(),
    timestamp: Date? = nil,
    isMachine: Bool = false,
    isStreaming: Bool = false,
    toolCalls: [TranscriptEntry.ToolCall] = []
) -> TranscriptEntry {
    TranscriptEntry(
        id: id,
        role: role,
        text: text,
        toolCalls: toolCalls,
        isStreaming: isStreaming,
        timestamp: timestamp,
        isMachine: isMachine
    )
}

@Test func transcriptTurnsGroupUserAndAssistantEntries() {
    let userDate = Date(timeIntervalSince1970: 1_700_000_000)
    let user = transcriptEntry(.user, "question", timestamp: userDate)
    let answer = transcriptEntry(.assistant, "answer")

    let turns = TranscriptTurnGrouper.group([user, answer])

    #expect(turns.count == 1)
    #expect(turns[0].id == user.id)
    #expect(turns[0].userEntry?.text == "question")
    #expect(turns[0].assistantEntries.map(\.entry.text) == ["answer"])
    #expect(turns[0].startTimestamp == userDate)
}

@Test func transcriptTurnsFoldMachineAndSystemEntriesIntoCurrentTurn() {
    let realUser = transcriptEntry(.user, "please help")
    let auto = transcriptEntry(.user, "[auto] do not reply; checking context", isMachine: true)
    let systemReminder = transcriptEntry(.user, "<system-reminder>Use the todo tool.</system-reminder>", isMachine: true)
    let system = transcriptEntry(.system, "internal context", isMachine: true)
    let skippedSystem = transcriptEntry(.system, "ordinary system message")
    let answer = transcriptEntry(.assistant, "done")

    #expect(TranscriptMachineClassifier.isMachineMessage(role: "user", content: "[auto] check"))
    #expect(TranscriptMachineClassifier.isMachineMessage(role: "user", content: systemReminder.text))
    let turns = TranscriptTurnGrouper.group([realUser, auto, answer, systemReminder, system, skippedSystem])

    #expect(turns.count == 1)
    #expect(turns[0].machineItems.map(\.label) == ["context check", "context", "context"])
    #expect(turns[0].machineItems[0].silentGate)
    #expect(turns[0].machineItems[2].detail == "internal context")
    #expect(turns[0].assistantEntries.count == 1)
    #expect(turns[0].assistantEntries[0].afterSilentGate)
}

@Test func machineEntryBeforeAUserCreatesAnImplicitTurn() {
    let machine = transcriptEntry(.user, "[auto] work context", isMachine: true)
    let answer = transcriptEntry(.assistant, "response")

    let turns = TranscriptTurnGrouper.group([machine, answer])

    #expect(turns.count == 1)
    #expect(turns[0].userEntry == nil)
    #expect(turns[0].id == machine.id)
    #expect(turns[0].machineItems.count == 1)
}

@Test func transcriptTurnRelabelsPlanAndContinuePrompts() {
    let plan = transcriptEntry(
        .user,
        "You are entering planning mode.\n\nGoal: improve tests\n\nPresent a plan in ```plan."
    )
    let continuation = transcriptEntry(
        .user,
        "You are continuing this session.\n\nContinue where you left off.\n\nAdditional instructions: finish tests"
    )

    let turns = TranscriptTurnGrouper.group([plan, continuation])

    #expect(turns.map { $0.userEntry?.text } == ["/plan improve tests", "/continue finish tests"])
    #expect(turns[0].machineItems.first?.label == "context")
    #expect(turns[1].machineItems.first?.detail == continuation.text)
}

@Test func silentGateStateIsRecordedPerAssistantEntryAndResetByNewUserTurn() {
    let entries = [
        transcriptEntry(.user, "prompt"),
        transcriptEntry(.user, "[automated check] do not reply to this message", isMachine: true),
        transcriptEntry(.assistant, "intermediate"),
        transcriptEntry(.user, "follow-up"),
        transcriptEntry(.assistant, "final"),
    ]

    let turns = TranscriptTurnGrouper.group(entries)

    #expect(turns.count == 2)
    #expect(turns[0].assistantEntries[0].afterSilentGate)
    #expect(!turns[1].assistantEntries[0].afterSilentGate)
}

@Test func transcriptTurnFormattersMatchWebDurations() {
    #expect(TranscriptTurnGrouper.formatDuration(seconds: 59) == "59s")
    #expect(TranscriptTurnGrouper.formatDuration(seconds: 60) == "1m 0s")
    #expect(TranscriptTurnGrouper.formatDuration(seconds: 3_661) == "1:01:01")
    #expect(TranscriptTurnGrouper.formatElapsed(as: 59.9) == "0:59")
    #expect(TranscriptTurnGrouper.formatElapsed(as: 3_661.9) == "1:01:01")
}

@Test func cloudTranscriptTimestampAcceptsSecondsAndMilliseconds() throws {
    let seconds = try JSONDecoder().decode(
        CloudTranscriptMessage.self,
        from: Data(#"{"id":"seconds","role":"user","content":"one","timestamp":1700000000}"#.utf8)
    )
    let milliseconds = try JSONDecoder().decode(
        CloudTranscriptMessage.self,
        from: Data(#"{"id":"millis","role":"user","content":"two","timestamp":1700000000000}"#.utf8)
    )

    let state = SessionReducer.replaceTranscript(
        in: SessionState(),
        with: [seconds, milliseconds]
    )
    #expect(state.transcript[0].timestamp?.timeIntervalSince1970 == 1_700_000_000)
    #expect(state.transcript[1].timestamp?.timeIntervalSince1970 == 1_700_000_000)
}

@Test func cloudTranscriptMachineMessagesAreKeptAsMachineEntries() throws {
    let message = try JSONDecoder().decode(
        CloudTranscriptMessage.self,
        from: Data(#"{"id":"auto","role":"user","content":"[auto] do not reply","is_machine":true}"#.utf8)
    )
    let state = SessionReducer.replaceTranscript(in: SessionState(), with: [message])

    #expect(state.transcript.count == 1)
    #expect(state.transcript[0].isMachine)
    #expect(TranscriptTurnGrouper.group(state.transcript)[0].machineItems.count == 1)
}

@Test func toolCallStatusMappingFromCloudTranscriptRemainsUnchanged() throws {
    let message = try JSONDecoder().decode(
        CloudTranscriptMessage.self,
        from: Data(#"{"id":"tools","role":"assistant","content":"","tool_calls":[{"id":"run","name":"bash","status":"running"},{"id":"fail","name":"write","status":"failed","error":"exit 1"}]}"#.utf8)
    )
    let state = SessionReducer.replaceTranscript(in: SessionState(), with: [message])

    #expect(state.transcript[0].toolCalls.map(\.status) == [.running, .failed("exit 1")])
}

@Test func userSendStartsTimerAndDoneCapturesElapsedWholeSeconds() {
    var state = SessionReducer.reduce(SessionState(), intent: .userSentMessage("hello"))
    #expect(state.turnStartedAt != nil)
    #expect(state.lastTurnDurationSeconds == nil)

    state.turnStartedAt = Date(timeIntervalSinceNow: -12.9)
    state = SessionReducer.reduce(state, .event(.done(id: 2)))

    #expect(!state.isProcessing)
    #expect(state.lastTurnDurationSeconds == 12)
    #expect(state.turnStartedAt == nil)
}

@Test func processingStateTransitionStartsTimerAndSessionResetClearsTiming() {
    var state = SessionReducer.reduce(
        SessionState(),
        .event(.state(id: 1, sessionID: "s", messageCount: 0, isProcessing: true))
    )
    #expect(state.turnStartedAt != nil)

    state.lastTurnDurationSeconds = 9
    state = SessionReducer.reduce(state, intent: .reset)
    #expect(state.turnStartedAt == nil)
    #expect(state.lastTurnDurationSeconds == nil)
}

@Test func historyMachineMessagesFoldInsteadOfRenderingAsUserText() {
    let state = SessionReducer.reduce(
        SessionState(),
        .event(.history(.init(
            id: 1,
            sessionID: "s",
            messages: [
                HistoryMessage(role: "user", content: "question"),
                HistoryMessage(role: "user", content: "[auto] background update"),
                HistoryMessage(role: "assistant", content: "answer"),
            ]
        )))
    )
    let turns = TranscriptTurnGrouper.group(state.transcript)

    #expect(state.transcript.count == 3)
    #expect(turns.count == 1)
    #expect(turns[0].userEntry?.text == "question")
    #expect(turns[0].machineItems.count == 1)
    #expect(turns[0].assistantEntries.first?.entry.text == "answer")
}
