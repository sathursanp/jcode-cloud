import Foundation
import JCodeKit

@MainActor
extension AppModel {
    var usage: CloudUsageResponse? { cloudState.usage }
    var tokens: CloudTokensResponse? { cloudState.tokens }
    var cloudSessions: [CloudSessionSummary] { cloudState.cloudSessions }
    var sessionTodos: [CloudTodoItem] { cloudState.sessionTodos }
    var swarmWorkers: [CloudSwarmWorker] { cloudState.swarmWorkers }
    var modelCatalog: CloudModelsResponse? { cloudState.modelCatalog }
    var brainPages: [CloudBrainPageSummary] { cloudState.brainPages }
    var currentBrainPage: CloudBrainPage? { cloudState.currentBrainPage }
    var brainBacklinks: [CloudBrainSearchResult] { cloudState.brainBacklinks }
    var brainSearchResults: [CloudBrainSearchResult] { cloudState.brainSearchResults }
    var currentGraph: CloudGraphResponse? { cloudState.currentGraph }
    var selectedGraphName: String {
        get { cloudState.selectedGraphName }
        set { cloudState.selectedGraphName = newValue }
    }
    var cloudError: String? { cloudState.errorMessage }

    var cloudClient: CloudAPIClient? {
        guard let activeServer else { return nil }
        return CloudAPIClient(gateway: activeServer.gateway)
    }

    func connectTailscaleAuto(
        host: String,
        cloudPort: UInt16 = Gateway.defaultCloudPort,
        gatewayPort: UInt16 = Gateway.defaultPort
    ) async throws {
        let cleanHost = host.trimmingCharacters(in: .whitespacesAndNewlines)
        try validateGatewayHost(cleanHost)
        guard gatewayPort > 0, cloudPort > 0 else { throw AppModelError.invalidPort }
        let gateway = Gateway(host: cleanHost, port: gatewayPort, cloudPort: cloudPort)
        let token = try await CloudAPIClient(gateway: gateway).fetchGatewayToken()
        guard !token.token.isEmpty else { throw AppModelError.invalidGatewayToken }
        let credential = ServerCredential(
            host: cleanHost,
            port: gatewayPort,
            cloudPort: cloudPort,
            token: token.token,
            serverName: "jcode-cloud",
            serverVersion: "Cloud"
        )
        store.save(credential)
        servers = store.loadAll()
        activeServer = credential
        parentSessionID = token.sessionId
        connect(to: credential, sessionID: token.sessionId)
        await bootstrapFromBackend()
    }

    func refreshDashboard(query: String? = nil) async {
        guard let client = cloudClient else { return }
        do {
            async let usage = client.fetchUsage(refresh: false)
            async let tokens = client.fetchTokens(refresh: false)
            async let sessions = client.fetchSessions(limit: 10, query: query)
            cloudState.usage = try await usage
            cloudState.tokens = try await tokens
            cloudState.cloudSessions = try await sessions.sessions
            cloudState.errorMessage = nil
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }

    func refreshSessionMeta(sessionID: String? = nil) async {
        guard let client = cloudClient,
            let id = sessionID ?? parentSessionID ?? session.sessionID
        else { return }
        do {
            let meta = try await client.fetchSessionMeta(sessionID: id)
            cloudState.sessionTodos = meta.todos
            cloudState.swarmWorkers = meta.swarmWorkers
            if session.sessionID == id {
                session.tokenInput = UInt64(max(0, meta.tokenTotals.input))
                session.tokenOutput = UInt64(max(0, meta.tokenTotals.output))
            }
            cloudState.errorMessage = nil
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }

    func refreshModels() async {
        guard let client = cloudClient else { return }
        do {
            cloudState.modelCatalog = try await client.fetchModels()
            cloudState.errorMessage = nil
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }

    func searchSessions(_ query: String) async {
        guard let client = cloudClient else { return }
        do {
            cloudState.cloudSessions = try await client.fetchSessions(
                limit: 10,
                query: query.isEmpty ? nil : query
            ).sessions
        } catch {
            cloudState.errorMessage = error.localizedDescription
        }
    }

    func openSession(_ summary: CloudSessionSummary) {
        guard let activeServer else { return }
        selectedTab = .chat
        rememberSession(summary.id)
        connect(to: activeServer, sessionID: summary.id, workingDir: summary.workingDir)
        Task { await hydrateSession(sessionID: summary.id, summary: summary) }
    }

}

enum AppModelError: LocalizedError {
    case invalidHost
    case invalidPort
    case invalidGatewayToken

    var errorDescription: String? {
        switch self {
        case .invalidHost: "Enter a valid Tailscale host name or IP address."
        case .invalidPort: "Ports must be between 1 and 65535."
        case .invalidGatewayToken: "The cloud server did not return a gateway token."
        }
    }
}
