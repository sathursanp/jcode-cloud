import Foundation
import JCodeKit
import Observation

@MainActor
@Observable
final class AppModel {
    static let activeSessionDefaultsKey = "jcode.active.session.id"

    var selectedTab: AppTab = .dashboard
    var session = SessionState()
    var servers: [ServerCredential]
    /// The signed-in server, or nil when the device must sign in.
    var activeServer: ServerCredential?
    /// Why the sign-in screen is showing, when the app signed the device out itself.
    var signInNotice: String?
    var draft = ""
    /// Model and reasoning effort sheet; opened by the model pill and by `/model` or `/effort` with no argument.
    var showModelPicker = false
    var inspectingWorker: CloudSwarmWorker?
    var parentSessionID: String?
    var workerTranscript: [TranscriptEntry] = []
    var draftAttachments: [DraftAttachment] = []
    var attachmentPayloads: [UUID: DraftAttachmentPayload] = [:]
    let dictation = DictationController()

    let store: any CredentialStore
    let cloudState = CloudState()
    var connection: Connection?
    var pumpTask: Task<Void, Never>?
    var workerPollTask: Task<Void, Never>?
    /// The lead session's `/goal`, refreshed on hydrate and polled while active.
    var goal: CloudGoal?
    var goalPollTask: Task<Void, Never>?
    /// A send tapped while `.elsewhere`: it goes out once the takeover connects.
    var sendAfterTakeover = false
    /// Discord handoff per lead session ID, shown in the session details sheet.
    var handoffs: [String: HandoffState] = [:]
    /// False until the API first answers after launch; the launch screen covers the app until then.
    var apiReady: Bool
    /// Whether the active server has an APNs key; nil until known.
    var pushConfigured: Bool?

    init(store: any CredentialStore = KeychainCredentialStore()) {
        self.store = store
        let saved = store.loadAll()
        servers = saved
        activeServer = saved.last
        // With no paired server the pairing screen shows straight away.
        apiReady = saved.last == nil
        parentSessionID = UserDefaults.standard.string(forKey: Self.activeSessionDefaultsKey)
    }

    var isConnected: Bool { session.phase == .connected }
}

enum HandoffState: Equatable {
    case sending
    /// `place` is "Server › #channel" when the API could look the names up.
    case handedOff(threadURL: URL?, threadName: String, place: String?, at: Date)
    case failed(String)
}

enum AppTab: String, CaseIterable, Identifiable {
    case dashboard
    case chat
    case brain
    case graphs

    var id: String { rawValue }
    var title: String { rawValue.capitalized }
    var symbol: String {
        switch self {
        case .chat: "bubble.left.and.bubble.right.fill"
        case .dashboard: "chart.bar.fill"
        case .brain: "brain.head.profile"
        case .graphs: "point.3.connected.trianglepath.dotted"
        }
    }
}

@MainActor
@Observable
final class CloudState {
    var usage: CloudUsageResponse?
    var tokens: CloudTokensResponse?
    var cloudSessions: [CloudSessionSummary] = []
    var sessionTodos: [CloudTodoItem] = []
    var swarmWorkers: [CloudSwarmWorker] = []
    var modelCatalog: CloudModelsResponse?
    var brainPages: [CloudBrainPageSummary] = []
    var currentBrainPage: CloudBrainPage?
    var brainBacklinks: [CloudBrainSearchResult] = []
    var brainSearchResults: [CloudBrainSearchResult] = []
    var currentGraph: CloudGraphResponse?
    var selectedGraphName = "jcode-cloud"
    /// The signed-in user's usage against caps, from `GET /api/v2/auth/me`.
    var account: CloudAuthMe?
    var errorMessage: String?
    var workerEntryIDs: [String: UUID] = [:]
}
