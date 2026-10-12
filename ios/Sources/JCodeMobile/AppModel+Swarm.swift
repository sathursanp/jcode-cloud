import Foundation
import JCodeKit

@MainActor
extension AppModel {
    func inspectWorker(_ worker: CloudSwarmWorker) {
        parentSessionID = session.sessionID ?? parentSessionID
        inspectingWorker = worker
        cloudState.workerEntryIDs = [:]
        workerTranscript = []
        workerPollTask?.cancel()
        Task { await refreshSessionMeta(sessionID: parentSessionID) }
        workerPollTask = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                await self.refreshWorkerTranscript(sessionID: worker.id)
                try? await Task.sleep(for: .milliseconds(1500))
            }
        }
    }

    func returnToLead() {
        workerPollTask?.cancel()
        workerPollTask = nil
        inspectingWorker = nil
        workerTranscript = []
        cloudState.workerEntryIDs = [:]
        Task { await refreshSessionMeta() }
    }

    private func refreshWorkerTranscript(sessionID: String) async {
        guard let client = cloudClient else { return }
        do {
            let page = try await client.fetchSessionMessages(
                sessionID: sessionID,
                limit: 100,
                before: nil,
                after: nil
            )
            workerTranscript = page.messages.filter { !$0.isMachine }.map { message in
                let id = cloudState.workerEntryIDs[message.id] ?? UUID()
                cloudState.workerEntryIDs[message.id] = id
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
                        imagePaths: call.images.map(\.url)
                    )
                }
                return TranscriptEntry(
                    id: id,
                    role: role,
                    text: message.content,
                    reasoning: message.reasoning,
                    toolCalls: toolCalls,
                    imagePaths: message.images.map(\.url)
                )
            }
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }
}
