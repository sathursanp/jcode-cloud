import Foundation
import JCodeKit
import UIKit

struct DraftAttachment: Identifiable, Equatable {
    enum State: Equatable { case uploading, ready, failed }

    let id: UUID
    var filename: String
    var mimeType: String
    var byteCount: Int
    var thumbnail: UIImage?
    var state: State
    var uploadedID: String?
    var error: String?

    var isImage: Bool { mimeType.lowercased().hasPrefix("image/") }
}

/// Bytes kept until an upload succeeds so a failed upload can be retried.
struct DraftAttachmentPayload {
    let data: Data
    let filename: String
    let mimeType: String
}

@MainActor
extension AppModel {
    var canSendDraft: Bool {
        guard isConnected || session.phase == .elsewhere else { return false }
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty || !draftAttachments.isEmpty else { return false }
        return draftAttachments.allSatisfy { $0.state == .ready }
    }

    func addAttachment(data: Data, filename: String, mimeType: String) {
        let type = mimeType.isEmpty ? "application/octet-stream" : mimeType
        let name = Self.displayName(filename)
        var payload = DraftAttachmentPayload(data: data, filename: name, mimeType: type)
        var thumbnail: UIImage?

        if type.lowercased().hasPrefix("image/") {
            switch AttachmentImagePreparer.prepare(data) {
            case .ready(let jpeg, let preview):
                let jpegName = URL(fileURLWithPath: name).deletingPathExtension().lastPathComponent + ".jpg"
                payload = DraftAttachmentPayload(data: jpeg, filename: jpegName, mimeType: "image/jpeg")
                thumbnail = preview
            case .tooLarge:
                cloudState.errorMessage = "Each image must be at most 4 MiB."
                return
            case .unreadable:
                cloudState.errorMessage = "That image could not be read."
                return
            }
        }

        let candidate = (size: payload.data.count, mimeType: payload.mimeType)
        let existing = draftAttachments.map { (size: $0.byteCount, mimeType: $0.mimeType) }
        if let message = AttachmentLimits.error(for: existing + [candidate]) {
            cloudState.errorMessage = message
            return
        }

        let id = UUID()
        attachmentPayloads[id] = payload
        draftAttachments.append(DraftAttachment(
            id: id,
            filename: payload.filename,
            mimeType: payload.mimeType,
            byteCount: payload.data.count,
            thumbnail: thumbnail,
            state: .uploading,
            uploadedID: nil,
            error: nil
        ))
        startAttachmentUpload(id)
    }

    func removeAttachment(_ id: UUID) {
        draftAttachments.removeAll { $0.id == id }
        attachmentPayloads[id] = nil
    }

    func retryAttachment(_ id: UUID) {
        guard let attachment = draftAttachments.first(where: { $0.id == id }), attachment.state == .failed else { return }
        startAttachmentUpload(id)
    }

    /// Non-nil when the draft cannot be sent with its attachments yet. The draft stays intact.
    func attachmentSendProblem() -> String? {
        if draftAttachments.contains(where: { $0.state != .ready || $0.uploadedID == nil }) {
            return AttachmentLimits.heldSendMessage
        }
        if inspectingWorker != nil { return "Attachments can only be sent to the main session." }
        if session.sessionID == nil { return "Open a session before attaching files." }
        return AttachmentLimits.error(for: draftAttachments.map { (size: $0.byteCount, mimeType: $0.mimeType) })
    }

    private func startAttachmentUpload(_ id: UUID) {
        guard let payload = attachmentPayloads[id] else { return }
        guard let sessionID = session.sessionID else {
            markAttachmentFailed(id, "Open a session before attaching files.")
            return
        }
        guard let client = cloudClient else {
            markAttachmentFailed(id, "Not connected to a server.")
            return
        }
        updateAttachment(id) { $0.state = .uploading; $0.error = nil }
        Task {
            do {
                let uploaded = try await client.uploadAttachment(
                    sessionID: sessionID,
                    data: payload.data,
                    filename: payload.filename,
                    mimeType: payload.mimeType
                )
                attachmentPayloads[id] = nil
                updateAttachment(id) {
                    $0.state = .ready
                    $0.uploadedID = uploaded.id
                    $0.error = nil
                }
            } catch {
                signOutIfUnauthorized(error)
                markAttachmentFailed(id, error.localizedDescription)
            }
        }
    }

    private func markAttachmentFailed(_ id: UUID, _ message: String) {
        updateAttachment(id) {
            $0.state = .failed
            $0.error = message
        }
    }

    private func updateAttachment(_ id: UUID, _ change: (inout DraftAttachment) -> Void) {
        guard let index = draftAttachments.firstIndex(where: { $0.id == id }) else { return }
        change(&draftAttachments[index])
    }

    private static func displayName(_ filename: String) -> String {
        let last = URL(fileURLWithPath: filename).lastPathComponent
        return last.isEmpty || last == "/" ? "attachment" : last
    }

    /// Sends through the REST action path so attachment IDs can be attached. Keeps the draft on any failure.
    func sendDraftWithAttachments() {
        guard isConnected else {
            cloudState.errorMessage = "Not connected. Your draft and attachments are preserved."
            return
        }
        if let problem = attachmentSendProblem() {
            cloudState.errorMessage = problem
            return
        }
        guard let sessionID = session.sessionID else { return }
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        let ids = draftAttachments.compactMap(\.uploadedID)
        let action = session.isProcessing ? "soft_interrupt" : "message"
        if !text.isEmpty {
            let intent: LocalIntent = session.isProcessing
                ? .userQueuedInterrupt(text)
                : .userSentMessage(text)
            session = SessionReducer.reduce(session, intent: intent)
        }
        Task {
            let sent = await sendAttachedMessage(
                action: action, sessionID: sessionID, text: text, attachmentIDs: ids
            )
            guard sent else { return }
            if draft.trimmingCharacters(in: .whitespacesAndNewlines) == text { draft = "" }
            let sentIDs = Set(ids)
            draftAttachments.removeAll { attachment in attachment.uploadedID.map(sentIDs.contains) ?? false }
        }
    }

    func sendAttachedMessage(
        action: String,
        sessionID: String,
        text: String,
        attachmentIDs: [String]
    ) async -> Bool {
        guard let client = cloudClient else {
            cloudState.errorMessage = "Not connected. Your draft and attachments are preserved."
            return false
        }
        var succeeded = false
        do {
            let result = try await client.performSessionAction(
                sessionID: sessionID,
                action: action,
                content: text,
                urgent: false,
                clientOpId: UUID().uuidString,
                attachmentIDs: attachmentIDs
            )
            if result.ok {
                succeeded = true
            } else {
                cloudState.errorMessage = result.detail ?? "Action failed."
            }
        } catch {
            reportCloudError(error)
        }
        await hydrateSession(sessionID: sessionID)
        return succeeded
    }
}
