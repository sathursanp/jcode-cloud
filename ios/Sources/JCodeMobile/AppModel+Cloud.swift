import Foundation
import JCodeKit
import UIKit

@MainActor
extension AppModel {
    var usage: CloudUsageResponse? { cloudState.usage }
    var account: CloudAuthMe? { cloudState.account }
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

    /// Every Cloud request, and the gateway socket, carry this device's bearer token.
    var cloudClient: CloudAPIClient? {
        guard let activeServer else { return nil }
        return CloudAPIClient(gateway: activeServer.gateway, bearerToken: activeServer.token)
    }

    /// Logs in with a username and password. The token the API issues to this device
    /// is the only credential kept, in the Keychain-backed store.
    func signIn(serverURL: String, username: String, password: String) async throws {
        guard let gateway = Gateway.parseServerURL(serverURL) else { throw AppModelError.invalidServerURL }
        try validateGatewayHost(gateway.host)
        let user = username.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !user.isEmpty, !password.isEmpty else { throw AppModelError.missingCredentials }
        let token = try await CloudAPIClient(gateway: gateway).login(
            username: user,
            password: password,
            deviceName: UIDevice.current.name
        )
        let credential = ServerCredential(
            host: gateway.host,
            cloudPort: gateway.cloudPort,
            usesTLS: gateway.usesTLS,
            token: token,
            serverName: "jcode-cloud",
            serverVersion: "Cloud"
        )
        // One sign-in per device: a new sign-in replaces any saved credential.
        for stored in servers { store.remove(id: stored.id) }
        store.save(credential)
        servers = store.loadAll()
        signInNotice = nil
        activeServer = credential
        // No socket here: bootstrap opens one only for a real target session.
        await bootstrapFromBackend()
    }

    /// Revokes this device's token on the server, then forgets it locally.
    func signOut() async {
        // Remove the APNs registration while the token still works; the server checks it.
        if let server = activeServer { await unregisterPush(from: server) }
        if let client = cloudClient { try? await client.logout() }
        signOutLocally()
    }

    /// Forgets the saved credential and returns to the sign-in screen.
    func signOutLocally(notice: String? = nil) {
        for stored in servers { store.remove(id: stored.id) }
        servers = store.loadAll()
        disconnect()
        activeServer = nil
        cloudState.account = nil
        cloudState.errorMessage = nil
        rememberSession(nil)
        signInNotice = notice
    }

    /// Shows a Cloud error, or signs the device out when the API rejected its token.
    func reportCloudError(_ error: Error) {
        if signOutIfUnauthorized(error) { return }
        cloudState.errorMessage = error.localizedDescription
    }

    /// Signs the device out when the API rejected its bearer token. Returns true when it did.
    @discardableResult
    func signOutIfUnauthorized(_ error: Error) -> Bool {
        guard (error as? CloudAPIError) == .unauthorized, activeServer != nil else { return false }
        signOutLocally(notice: CloudAPIError.unauthorized.localizedDescription)
        return true
    }

    /// Loads the signed-in user's usage against caps for Settings.
    func refreshAccount() async {
        guard let client = cloudClient else { return }
        do {
            cloudState.account = try await client.me()
        } catch {
            reportCloudError(error)
        }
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
            reportCloudError(error)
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
            reportCloudError(error)
        }
    }

    func refreshModels() async {
        guard let client = cloudClient else { return }
        do {
            cloudState.modelCatalog = try await client.fetchModels()
            cloudState.errorMessage = nil
        } catch {
            reportCloudError(error)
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
            reportCloudError(error)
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
    case invalidServerURL
    case missingCredentials

    var errorDescription: String? {
        switch self {
        case .invalidHost: "Enter a valid host name or IP address."
        case .invalidServerURL: "Enter a server such as jcode-cloud:8080 or https://cloud.example.com."
        case .missingCredentials: "Enter your username and password."
        }
    }
}
