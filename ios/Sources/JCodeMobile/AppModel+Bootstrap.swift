import Foundation
import JCodeKit

private extension ConnectionPhase {
    var isDisconnectedOrFailed: Bool {
        switch self {
        case .disconnected, .failed, .unauthorized: true
        case .connecting, .connected, .reconnecting, .elsewhere: false
        }
    }
}

@MainActor
extension AppModel {
    func hydrateSession(sessionID: String, summary: CloudSessionSummary? = nil) async {
        guard let client = cloudClient else { return }
        do {
            let page = try await client.fetchSessionMessages(sessionID: sessionID, limit: 100)
            var messages = page.messages
            var cursor = page.page.nextOlder
            var olderPages = 0
            while messages.filter({ $0.role.lowercased() == "user" && !$0.isMachine }).count < 3,
                let next = cursor, olderPages < 2
            {
                guard let older = try? await client.fetchSessionMessages(
                    sessionID: sessionID, limit: 100, before: next
                ) else { break }
                messages = older.messages + messages
                cursor = older.page.nextOlder
                olderPages += 1
            }

            guard parentSessionID == sessionID || inspectingWorker?.id == sessionID else { return }
            var hydratedSession = page.session
            if hydratedSession.workingDir.isEmpty, let summary {
                hydratedSession.workingDir = summary.workingDir
            }
            let hydrated = SessionReducer.replaceTranscript(
                in: session,
                with: messages,
                session: hydratedSession,
                tokenTotals: page.tokenTotals,
                socketOwnsTurn: session.phase == .connected && inspectingWorker?.id != sessionID
            )
            if inspectingWorker?.id == sessionID {
                workerTranscript = hydrated.transcript
            } else {
                session = hydrated
            }
            await refreshSessionMeta(sessionID: sessionID)
            if inspectingWorker == nil { await refreshGoal() }
        } catch {
            reportCloudError(error)
        }
    }

    /// The server's focused session, used as a resume target only. Nil on failure.
    func fetchFocusedSessionID() async -> String? {
        guard let client = cloudClient else { return nil }
        do {
            return try await client.focusedSessionID()
        } catch {
            reportCloudError(error)
            return nil
        }
    }

    func bootstrapFromBackend() async {
        guard let server = activeServer else { return }
        if connection == nil, session.phase == .disconnected {
            session = SessionReducer.reduce(session, .phase(.connecting))
        }

        let savedID = parentSessionID.flatMap { $0.isEmpty ? nil : $0 }
        let focusedID = await fetchFocusedSessionID()
        // A rejected token signs the device out; stop before reopening anything.
        guard activeServer != nil else { return }
        // Connect the gateway before the dashboard loads, so the System tile
        // does not read "Offline" while the cloud calls are in flight.
        var earlyOpenedID: String?
        if let earlyID = savedID ?? focusedID, connection == nil || session.phase.isDisconnectedOrFailed {
            open(server, sessionID: earlyID, workingDir: workingDirectory(for: earlyID))
            earlyOpenedID = earlyID
        }
        let savedValidationTask: Task<CloudSessionMessagesResponse?, Never>?
        if let savedID, let client = cloudClient {
            savedValidationTask = Task {
                try? await client.fetchSessionMessages(sessionID: savedID, limit: 1)
            }
        } else {
            savedValidationTask = nil
        }

        await refreshDashboard()
        // A rejected token signs the device out; stop before reopening anything.
        guard activeServer != nil else { return }

        let savedSummary = savedID.flatMap { id in
            cloudSessions.first(where: { $0.id == id })
        }
        let backendSummary: CloudSessionSummary?
        if savedSummary == nil, let savedID, let page = await savedValidationTask?.value,
            page.session.id == savedID
        {
            backendSummary = page.session
        } else {
            savedValidationTask?.cancel()
            backendSummary = nil
        }
        let targetSessionID = savedSummary?.id
            ?? backendSummary?.id
            ?? focusedID
            ?? cloudSessions.first?.id
        let targetSummary = savedSummary ?? backendSummary
            ?? targetSessionID.flatMap { id in cloudSessions.first(where: { $0.id == id }) }

        if let targetSessionID, !targetSessionID.isEmpty {
            let workingDir = targetSummary?.workingDir.isEmpty == false
                ? targetSummary?.workingDir ?? "/home/ubuntu"
                : "/home/ubuntu"
            let needsConnection: Bool
            switch session.phase {
            case .disconnected, .failed, .unauthorized:
                needsConnection = true
            case .connected:
                needsConnection = session.sessionID != targetSessionID
            case .connecting, .reconnecting, .elsewhere:
                // Automatic path: never take the session back from another device.
                needsConnection = false
            }
            rememberSession(targetSessionID)
            if let earlyOpenedID {
                if targetSessionID != earlyOpenedID {
                    open(server, sessionID: targetSessionID, workingDir: workingDir)
                }
            } else if needsConnection {
                open(server, sessionID: targetSessionID, workingDir: workingDir)
            }
            await hydrateSession(sessionID: targetSessionID, summary: targetSummary)
        }
        // Never leave "Connecting" behind when nothing was opened.
        if connection == nil, session.phase == .connecting {
            session = SessionReducer.reduce(session, .phase(.disconnected))
        }

        await refreshModels()
        await refreshBrainPages()
        await refreshGraph()
        await syncPushRegistration()
    }

    /// Polls the API's health check until it first answers, so the launch screen can go.
    /// Retries back off from 1 s to 5 s; later outages are left to the connection banner.
    func waitForAPI() async {
        var delay: UInt64 = 1
        while !apiReady, !Task.isCancelled {
            if let client = cloudClient, (try? await client.health()) != nil {
                apiReady = true
                return
            }
            try? await Task.sleep(nanoseconds: delay * 1_000_000_000)
            delay = min(delay * 2, 5)
        }
    }
}
