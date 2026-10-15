import Foundation
import JCodeKit

@MainActor
extension AppModel {
    func pair(gateway: Gateway, code: String, deviceName: String) async throws {
        let host = gateway.host.trimmingCharacters(in: .whitespacesAndNewlines)
        try validateGatewayHost(host)
        guard gateway.port > 0, gateway.cloudPort > 0 else { throw AppModelError.invalidPort }
        let validatedGateway = Gateway(host: host, port: gateway.port, cloudPort: gateway.cloudPort)
        let response = try await PairingClient().pair(
            gateway: validatedGateway,
            code: code,
            deviceID: deviceID(),
            deviceName: deviceName
        )
        let credential = ServerCredential(
            host: host,
            port: validatedGateway.port,
            cloudPort: validatedGateway.cloudPort,
            token: response.token,
            serverName: response.serverName,
            serverVersion: response.serverVersion
        )
        store.save(credential)
        servers = store.loadAll()
        activeServer = credential
        connect(to: credential)
        await bootstrapFromBackend()
    }

    func removeServer(_ credential: ServerCredential) {
        Task { await unregisterPush(from: credential) }
        store.remove(id: credential.id)
        servers = store.loadAll()
        if activeServer?.id == credential.id {
            disconnect()
            activeServer = servers.last
        }
    }

    /// User-initiated connect (open or select a session, pair, new session).
    /// It takes the session over from another device ("last device wins").
    func connect(
        to credential: ServerCredential,
        sessionID: String? = nil,
        workingDir: String = "/home/ubuntu"
    ) {
        session = SessionState()
        rememberSession(sessionID)
        inspectingWorker = nil
        workerTranscript = []
        open(credential, sessionID: sessionID, workingDir: workingDir, takeover: true)
    }

    /// Reconnect button, or the "Reconnect here" card. User-initiated, so it takes over.
    func retryConnection() {
        guard let activeServer else { return }
        let sessionID = parentSessionID ?? session.sessionID
        open(
            activeServer, sessionID: sessionID, workingDir: workingDirectory(for: sessionID),
            takeover: true)
    }

    /// Runs a send that was deferred behind a takeover, once the phase settles.
    func resolveDeferredSend() {
        switch session.phase {
        case .connected:
            guard sendAfterTakeover else { return }
            sendAfterTakeover = false
            sendDraft()
        case .elsewhere, .failed, .disconnected:
            sendAfterTakeover = false
        case .connecting, .reconnecting:
            break
        }
    }

    func handleForeground() {
        Task { await bootstrapFromBackend() }
    }

    func disconnect() {
        pumpTask?.cancel()
        pumpTask = nil
        let connection = connection
        self.connection = nil
        Task { await connection?.stop() }
        session = SessionReducer.reduce(session, .phase(.disconnected))
    }

    func dismissError() { session = SessionReducer.reduce(session, intent: .dismissError) }
    func dismissNotice(_ id: UUID) { session = SessionReducer.reduce(session, intent: .dismissNotice(id)) }
    func cancelQueuedInterrupts() {
        session = SessionReducer.reduce(session, intent: .cancelledQueuedInterrupts)
        send { .cancelSoftInterrupts(id: $0) }
    }

    /// Opens the socket. Automatic callers leave `takeover` false, so a
    /// superseded device gets `.elsewhere` instead of retrying against the owner.
    func open(
        _ credential: ServerCredential,
        sessionID: String?,
        workingDir: String = "/home/ubuntu",
        takeover: Bool = false
    ) {
        pumpTask?.cancel()
        pumpTask = nil
        let previousConnection = connection
        connection = nil
        Task { await previousConnection?.stop() }
        activeServer = credential
        if let sessionID { rememberSession(sessionID) }
        session = SessionReducer.reduce(session, .phase(.connecting))
        let socket = Connection(configuration: .init(gateway: credential.gateway, authToken: credential.token))
        connection = socket
        pumpTask = Task { [weak self] in
            let stream = await socket.start(
                resumeSessionID: sessionID, workingDir: workingDir, takeover: takeover)
            for await output in stream {
                guard let self else { return }
                let wasProcessing = self.session.isProcessing
                self.session = SessionReducer.reduce(self.session, output)
                self.resolveDeferredSend()
                // Turn ended: refresh cumulative token_totals from the server.
                if wasProcessing, !self.session.isProcessing, let finishedID = self.session.sessionID {
                    Task { await self.refreshSessionMeta(sessionID: finishedID) }
                }
                if self.parentSessionID == nil, let sessionID = self.session.sessionID {
                    self.rememberSession(sessionID)
                }
            }
        }
    }

    func rememberSession(_ sessionID: String?) {
        parentSessionID = sessionID
        if let sessionID, !sessionID.isEmpty {
            UserDefaults.standard.set(sessionID, forKey: AppModel.activeSessionDefaultsKey)
        } else {
            UserDefaults.standard.removeObject(forKey: AppModel.activeSessionDefaultsKey)
        }
    }

    func workingDirectory(for sessionID: String?) -> String {
        guard let sessionID,
            let workingDir = cloudSessions.first(where: { $0.id == sessionID })?.workingDir,
            !workingDir.isEmpty
        else { return "/home/ubuntu" }
        return workingDir
    }

    func send(_ build: @escaping @Sendable (UInt64) -> Request) {
        guard let connection else { return }
        Task {
            try? await connection.send(build)
        }
    }

    func deviceID() -> String {
        let key = "jcode.device.id"
        if let existing = UserDefaults.standard.string(forKey: key) { return existing }
        let fresh = UUID().uuidString
        UserDefaults.standard.set(fresh, forKey: key)
        return fresh
    }

    func validateGatewayHost(_ host: String) throws {
        let allowed = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.-")
        let labels = host.split(separator: ".", omittingEmptySubsequences: false)
        let validLabels = labels.allSatisfy { label in
            !label.isEmpty && label.count <= 63
                && label.first.map { $0.isLetter || $0.isNumber } == true
                && label.last.map { $0.isLetter || $0.isNumber } == true
        }
        guard !host.isEmpty, host.count <= 253,
            host.rangeOfCharacter(from: allowed.inverted) == nil,
            validLabels
        else { throw AppModelError.invalidHost }
    }
}
