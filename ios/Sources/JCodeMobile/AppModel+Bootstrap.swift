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

        let savedID = parentSessionID.flatMap { $0.isEmpty ? nil : $0 }
        let savedValidationTask: Task<CloudSessionMessagesResponse?, Never>?
        if let savedID, let client = cloudClient {
            savedValidationTask = Task {
                try? await client.fetchSessionMessages(sessionID: savedID, limit: 1)
            }
        } else {
            savedValidationTask = nil
        }

        await refreshDashboard()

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
        let gatewaySessionID = gatewayToken?.sessionId.flatMap { $0.isEmpty ? nil : $0 }
        let targetSessionID = savedSummary?.id
            ?? backendSummary?.id
            ?? gatewaySessionID
            ?? cloudSessions.first?.id
        let targetSummary = savedSummary ?? backendSummary
            ?? targetSessionID.flatMap { id in cloudSessions.first(where: { $0.id == id }) }

        if let targetSessionID, !targetSessionID.isEmpty {
            let workingDir = targetSummary?.workingDir.isEmpty == false
                ? targetSummary?.workingDir ?? "/home/ubuntu"
                : "/home/ubuntu"
            let needsConnection: Bool
            switch session.phase {
            case .disconnected, .failed:
                needsConnection = true
            case .connected:
                needsConnection = session.sessionID != targetSessionID
            case .connecting, .reconnecting:
                needsConnection = false
            }
            rememberSession(targetSessionID)
            if needsConnection {
                open(server, sessionID: targetSessionID, workingDir: workingDir)
            }
            await hydrateSession(sessionID: targetSessionID, summary: targetSummary)
        }

        await refreshModels()
        await refreshBrainPages()
        await refreshGraph()
    }
}
