import Foundation
#if canImport(Security)
import Security
#endif

/// A saved server sign-in: the API origin plus this device's bearer token.
public struct ServerCredential: Codable, Equatable, Sendable, Identifiable {
    public var id: String { "\(usesTLS ? "https" : "http")://\(host):\(cloudPort)" }

    public var host: String
    public var cloudPort: UInt16
    public var usesTLS: Bool
    /// This device's bearer token from `POST /api/v2/auth/login`.
    public var token: String
    public var serverName: String
    public var serverVersion: String
    public var pairedAt: Date

    public init(
        host: String,
        cloudPort: UInt16 = Gateway.defaultCloudPort,
        usesTLS: Bool = false,
        token: String,
        serverName: String,
        serverVersion: String,
        pairedAt: Date = Date()
    ) {
        self.host = host
        self.cloudPort = cloudPort
        self.usesTLS = usesTLS
        self.token = token
        self.serverName = serverName
        self.serverVersion = serverVersion
        self.pairedAt = pairedAt
    }

    private enum CodingKeys: String, CodingKey {
        case host, cloudPort, usesTLS, token, serverName, serverVersion, pairedAt
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        host = try container.decode(String.self, forKey: .host)
        cloudPort = try container.decodeIfPresent(UInt16.self, forKey: .cloudPort)
            ?? Gateway.defaultCloudPort
        usesTLS = try container.decodeIfPresent(Bool.self, forKey: .usesTLS) ?? false
        token = try container.decode(String.self, forKey: .token)
        serverName = try container.decode(String.self, forKey: .serverName)
        serverVersion = try container.decode(String.self, forKey: .serverVersion)
        pairedAt = try container.decodeIfPresent(Date.self, forKey: .pairedAt) ?? Date()
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(host, forKey: .host)
        try container.encode(cloudPort, forKey: .cloudPort)
        try container.encode(usesTLS, forKey: .usesTLS)
        try container.encode(token, forKey: .token)
        try container.encode(serverName, forKey: .serverName)
        try container.encode(serverVersion, forKey: .serverVersion)
        try container.encode(pairedAt, forKey: .pairedAt)
    }

    public var gateway: Gateway {
        Gateway(host: host, cloudPort: cloudPort, usesTLS: usesTLS)
    }
}

/// Storage for paired-server credentials.
public protocol CredentialStore: Sendable {
    func loadAll() -> [ServerCredential]
    func save(_ credential: ServerCredential)
    func remove(id: String)
}

/// Keychain-backed store used on device. All credentials live under one
/// keychain item as a JSON array; the auth token is the only secret and the
/// set is expected to stay tiny.
///
/// Falls back to a JSON file in Application Support when the keychain is
/// unavailable (e.g. unsigned simulator builds returning
/// `errSecMissingEntitlement`). Real signed builds use the keychain.
public struct KeychainCredentialStore: CredentialStore {
    private static let service = "com.jcode.mobile.servers"
    private static let account = "paired-servers"

    public init() {}

    public func loadAll() -> [ServerCredential] {
        #if canImport(Security)
        var query = baseQuery()
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        if status == errSecSuccess, let data = result as? Data {
            return (try? JSONDecoder().decode([ServerCredential].self, from: data)) ?? []
        }
        if status != errSecItemNotFound {
            NSLog("JCodeKit: keychain read failed (%d), trying file fallback", status)
        }
        if let data = try? Data(contentsOf: Self.fallbackURL) {
            return (try? JSONDecoder().decode([ServerCredential].self, from: data)) ?? []
        }
        return []
        #else
        guard let data = try? Data(contentsOf: Self.fallbackURL) else { return [] }
        return (try? JSONDecoder().decode([ServerCredential].self, from: data)) ?? []
        #endif
    }

    public func save(_ credential: ServerCredential) {
        var all = loadAll().filter { $0.id != credential.id }
        all.append(credential)
        persist(all)
    }

    public func remove(id: String) {
        persist(loadAll().filter { $0.id != id })
    }

    private func persist(_ credentials: [ServerCredential]) {
        guard let data = try? JSONEncoder().encode(credentials) else { return }
        #if canImport(Security)
        var query = baseQuery()
        let attributes: [String: Any] = [kSecValueData as String: data]
        var status = SecItemUpdate(query as CFDictionary, attributes as CFDictionary)
        if status == errSecItemNotFound {
            query[kSecValueData as String] = data
            query[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlock
            status = SecItemAdd(query as CFDictionary, nil)
        }
        if status != errSecSuccess {
            NSLog("JCodeKit: keychain write failed (%d), using file fallback", status)
            persistToFile(data)
        }
        #else
        persistToFile(data)
        #endif
    }

    private func persistToFile(_ data: Data) {
        let url = Self.fallbackURL
        do {
            try FileManager.default.createDirectory(
                at: url.deletingLastPathComponent(),
                withIntermediateDirectories: true
            )
            #if canImport(Security)
            try data.write(to: url, options: [.atomic, .completeFileProtection])
            #else
            try data.write(to: url, options: [.atomic])
            #endif
        } catch {
            NSLog("JCodeKit: file fallback write failed: %@", error.localizedDescription)
        }
    }

    private static var fallbackURL: URL {
        let base =
            FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)
            .first ?? FileManager.default.temporaryDirectory
        return base.appendingPathComponent("jcode-servers.json")
    }

    #if canImport(Security)
    private func baseQuery() -> [String: Any] {
        [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: Self.service,
            kSecAttrAccount as String: Self.account,
        ]
    }
    #endif
}

/// In-memory store for tests and previews.
public final class InMemoryCredentialStore: CredentialStore, @unchecked Sendable {
    private let lock = NSLock()
    private var credentials: [ServerCredential] = []

    public init() {}

    public func loadAll() -> [ServerCredential] {
        lock.withLock { credentials }
    }

    public func save(_ credential: ServerCredential) {
        lock.withLock {
            credentials.removeAll { $0.id == credential.id }
            credentials.append(credential)
        }
    }

    public func remove(id: String) {
        lock.withLock {
            credentials.removeAll { $0.id == id }
        }
    }
}
