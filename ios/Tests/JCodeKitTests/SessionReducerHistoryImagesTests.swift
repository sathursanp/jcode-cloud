import Foundation
import Testing

@testable import JCodeKit

private func historyRun(_ events: [ConnectionOutput], from state: SessionState) -> SessionState {
    events.reduce(state) { SessionReducer.reduce($0, $1) }
}

private func historyEvent(_ line: String) -> ConnectionOutput {
    .event(try! ServerEvent.decode(line: line))
}

private func restState(sessionID: String, _ json: String) throws -> SessionState {
    let messages = try JSONDecoder().decode([CloudTranscriptMessage].self, from: Data(json.utf8))
    var state = SessionState()
    state.sessionID = sessionID
    return SessionReducer.replaceTranscript(in: state, with: messages)
}

@Test func historyKeepsRESTImagesAndTimestamps() throws {
    let state = try restState(
        sessionID: "sess_1",
        #"[{"id":"u1","role":"user","content":"look","timestamp":1700000000,"images":[{"url":"/api/v2/sessions/sess_1/images/0/0","media_type":"image/png"}]},{"id":"a1","role":"assistant","content":"Here it is","timestamp":1700000060,"tool_calls":[{"id":"t1","name":"screenshot","status":"succeeded","images":[{"url":"/api/v2/sessions/sess_1/images/1/0","media_type":"image/png"}]}]}]"#
    )
    // History has more messages than the REST window, so it rebuilds the transcript.
    let history = """
        {"type":"history","id":2,"session_id":"sess_1","messages":[\
        {"role":"user","content":"earlier"},\
        {"role":"user","content":"look"},\
        {"role":"assistant","content":"Here it is","tool_data":\
        {"id":"t1","name":"screenshot","input":"{}","output":"ok"}},\
        {"role":"user","content":"thanks"}\
        ]}
        """
    let result = historyRun([historyEvent(history)], from: state)

    #expect(result.transcript.count == 4)
    #expect(result.transcript[1].text == "look")
    #expect(result.transcript[1].imagePaths == ["/api/v2/sessions/sess_1/images/0/0"])
    #expect(result.transcript[1].timestamp == Date(timeIntervalSince1970: 1_700_000_000))
    #expect(result.transcript[2].text == "Here it is")
    #expect(result.transcript[2].timestamp == Date(timeIntervalSince1970: 1_700_000_060))
    #expect(result.transcript[2].toolCalls[0].id == "t1")
    #expect(result.transcript[2].toolCalls[0].imagePaths == ["/api/v2/sessions/sess_1/images/1/0"])
    #expect(result.transcript[2].toolCalls[0].status == .succeeded)
    // Messages with no REST counterpart stay bare.
    #expect(result.transcript[0].imagePaths.isEmpty)
    #expect(result.transcript[0].timestamp == nil)
    #expect(result.transcript[3].imagePaths.isEmpty)
}

@Test func historyMatchesDuplicateTextInOrder() throws {
    let state = try restState(
        sessionID: "sess_1",
        #"[{"id":"u1","role":"user","content":"ok","timestamp":1700000100,"images":[{"url":"/a/first","media_type":"image/png"}]},{"id":"u2","role":"user","content":"ok","timestamp":1700000200,"images":[{"url":"/a/second","media_type":"image/png"}]}]"#
    )
    let history = """
        {"type":"history","id":2,"session_id":"sess_1","messages":[\
        {"role":"user","content":"ok"},\
        {"role":"assistant","content":"fine"},\
        {"role":"user","content":"ok"},\
        {"role":"assistant","content":"newer"}\
        ]}
        """
    let result = historyRun([historyEvent(history)], from: state)

    #expect(result.transcript.count == 4)
    #expect(result.transcript[0].imagePaths == ["/a/first"])
    #expect(result.transcript[0].timestamp == Date(timeIntervalSince1970: 1_700_000_100))
    #expect(result.transcript[1].imagePaths.isEmpty)
    #expect(result.transcript[2].imagePaths == ["/a/second"])
    #expect(result.transcript[2].timestamp == Date(timeIntervalSince1970: 1_700_000_200))
}

@Test func historyForOtherSessionCarriesNothingOver() throws {
    let state = try restState(
        sessionID: "sess_1",
        #"[{"id":"u1","role":"user","content":"look","timestamp":1700000000,"images":[{"url":"/a/photo","media_type":"image/png"}]},{"id":"a1","role":"assistant","content":"Here it is","timestamp":1700000060,"tool_calls":[{"id":"t1","name":"screenshot","status":"succeeded","images":[{"url":"/a/shot","media_type":"image/png"}]}]}]"#
    )
    let history = """
        {"type":"history","id":2,"session_id":"sess_2","messages":[\
        {"role":"user","content":"look"},\
        {"role":"assistant","content":"Here it is","tool_data":\
        {"id":"t1","name":"screenshot","input":"{}","output":"ok"}},\
        {"role":"user","content":"thanks"}\
        ]}
        """
    let result = historyRun([historyEvent(history)], from: state)

    #expect(result.sessionID == "sess_2")
    #expect(result.transcript.count == 3)
    #expect(result.transcript.allSatisfy { $0.imagePaths.isEmpty && $0.timestamp == nil })
    #expect(result.transcript[1].toolCalls[0].imagePaths.isEmpty)
}

@Test func historyPairsNamesOnlyToolCallsByName() throws {
    let state = try restState(
        sessionID: "sess_1",
        #"[{"id":"a1","role":"assistant","content":"Let me read","tool_calls":[{"id":"toolu_A","name":"session_search","status":"succeeded","images":[{"url":"/a/p1","media_type":"image/png"}]},{"id":"toolu_B","name":"bash","status":"succeeded","images":[{"url":"/a/p2","media_type":"image/png"}]}]}]"#
    )
    // Names-only history calls: no tool_data, so the id is the name.
    let history = """
        {"type":"history","id":2,"session_id":"sess_1","messages":[\
        {"role":"assistant","content":"Let me read","tool_calls":["session_search","bash"]},\
        {"role":"user","content":"thanks"}\
        ]}
        """
    let result = historyRun([historyEvent(history)], from: state)

    let calls = result.transcript[0].toolCalls
    #expect(calls.map(\.name) == ["session_search", "bash"])
    #expect(calls[0].imagePaths == ["/a/p1"])
    #expect(calls[1].imagePaths == ["/a/p2"])
    #expect(calls[0].status == .succeeded)
}

@Test func caughtUpHistoryKeepsRESTTranscriptWithToolImages() throws {
    // REST folds tool results into the assistant entry, so the transcript has
    // fewer entries than history, which sends each tool result as its own message.
    let state = try restState(
        sessionID: "sess_1",
        #"[{"id":"u1","role":"user","content":"hi"},{"id":"a1","role":"assistant","content":"","tool_calls":[{"id":"toolu_X","name":"read","status":"succeeded","images":[{"url":"/a/p","media_type":"image/png"}]}]},{"id":"a2","role":"assistant","content":"done"}]"#
    )
    let history = """
        {"type":"history","id":2,"session_id":"sess_1","messages":[\
        {"role":"tool","content":"","tool_data":{"id":"toolu_Z","name":"bash","input":"{}","output":"ok"}},\
        {"role":"user","content":"hi"},\
        {"role":"tool","content":"","tool_data":{"id":"toolu_X","name":"read","input":"{}","output":"img"}},\
        {"role":"assistant","content":"done"}\
        ]}
        """
    let result = historyRun([historyEvent(history)], from: state)

    #expect(result.transcript.count == 3)
    #expect(result.transcript[1].toolCalls[0].id == "toolu_X")
    #expect(result.transcript[1].toolCalls[0].imagePaths == ["/a/p"])
    #expect(result.transcript[2].text == "done")
}

@Test func historyNewerThanRESTIsRebuiltAndKeepsCarryover() throws {
    let state = try restState(
        sessionID: "sess_1",
        #"[{"id":"u1","role":"user","content":"hi","images":[{"url":"/a/photo","media_type":"image/png"}]},{"id":"a1","role":"assistant","content":"done"}]"#
    )
    let history = """
        {"type":"history","id":2,"session_id":"sess_1","messages":[\
        {"role":"user","content":"hi"},\
        {"role":"assistant","content":"done"},\
        {"role":"assistant","content":"newer answer"}\
        ]}
        """
    let result = historyRun([historyEvent(history)], from: state)

    #expect(result.transcript.map(\.text) == ["hi", "done", "newer answer"])
    #expect(result.transcript[0].imagePaths == ["/a/photo"])
}
