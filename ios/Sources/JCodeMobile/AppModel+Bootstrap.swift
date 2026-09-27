import Foundation
import JCodeKit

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
                tokenTotals: page.tokenTotals
            )
            if inspectingWorker?.id == sessionID {
                workerTranscript = hydrated.transcript
            } else {
                session = hydrated
            }
            await refreshSessionMeta(sessionID: sessionID)
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }

    func bootstrapFromBackend() async {
        guard let originalServer = activeServer else { return }
        var server = originalServer
        var gatewayToken: CloudGatewayTokenResponse?
        do {
            let token = try await CloudAPIClient(gateway: originalServer.gateway).fetchGatewayToken()
            gatewayToken = token
            if !token.token.isEmpty, token.token != server.token {
                server.token = token.token
                store.save(server)
                servers = store.loadAll()
                activeServer = server
            }
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }

        await refreshDashboard()
        await refreshModels()
        await refreshBrainPages()
        await refreshGraph()

        guard let client = cloudClient else { return }
        var targetSessionID: String?
        var targetSummary: CloudSessionSummary?
        if let saved = parentSessionID, let listed = cloudSessions.first(where: { $0.id == saved }) {
            targetSessionID = saved
            targetSummary = listed
        } else if let saved = parentSessionID,
            let page = try? await client.fetchSessionMessages(sessionID: saved, limit: 1)
        {
            targetSessionID = saved
            targetSummary = page.session
        }
        if targetSessionID == nil {
            targetSessionID = gatewayToken?.sessionId.flatMap { $0.isEmpty ? nil : $0 }
                ?? cloudSessions.first?.id
        }
        guard let targetSessionID, !targetSessionID.isEmpty else { return }
        if targetSummary == nil {
            if let listed = cloudSessions.first(where: { $0.id == targetSessionID }) {
                targetSummary = listed
            } else if let page = try? await client.fetchSessionMessages(sessionID: targetSessionID, limit: 1) {
                targetSummary = page.session
            }
        }

        let wasConnectedToDifferentSession = session.phase == .connected
            && session.sessionID != targetSessionID
        rememberSession(targetSessionID)
        await hydrateSession(sessionID: targetSessionID, summary: targetSummary)

        let workingDir = targetSummary?.workingDir.isEmpty == false
            ? targetSummary?.workingDir ?? "/home/ubuntu"
            : "/home/ubuntu"
        switch session.phase {
        case .disconnected, .failed:
            open(server, sessionID: targetSessionID, workingDir: workingDir)
        case .connected where wasConnectedToDifferentSession:
            open(server, sessionID: targetSessionID, workingDir: workingDir)
        case .connecting, .connected, .reconnecting:
            break
        }
    }
}
