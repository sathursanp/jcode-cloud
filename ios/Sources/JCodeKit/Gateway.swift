import Foundation

/// Describes a jcode Cloud API endpoint.
///
/// The app talks only to the API, which is the sole front door. The gateway
/// behind it is never addressed directly.
/// - `POST {base}/api/v2/auth/login`   username + password -> per-device bearer token
/// - `WS  {base}/api/v2/gateway/ws`    newline-delimited JSON protocol, Bearer-authenticated
///
/// `{base}` is `http(s)://host:cloudPort`. `https` selects TLS for public hosting.
public struct Gateway: Hashable, Sendable {
    public static let defaultCloudPort: UInt16 = 8080
    public static let defaultTLSPort: UInt16 = 443
    public static let defaultTailscaleHost = "jcode-cloud"
    public static let fallbackTailscaleIP = "100.69.126.47"

    public var host: String
    public var cloudPort: UInt16
    public var usesTLS: Bool

    public init(
        host: String,
        cloudPort: UInt16 = Gateway.defaultCloudPort,
        usesTLS: Bool = false
    ) {
        self.host = host
        self.cloudPort = cloudPort
        self.usesTLS = usesTLS
    }

    public var cloudBaseURL: URL {
        url(scheme: usesTLS ? "https" : "http", path: "")
    }

    public var webSocketURL: URL {
        url(scheme: usesTLS ? "wss" : "ws", path: "/api/v2/gateway/ws")
    }

    /// Parses a server typed by hand: `host`, `host:port`, or `http(s)://host[:port]`.
    /// A bare host uses plain HTTP on the cloud port; `https` defaults to port 443.
    public static func parseServerURL(_ input: String) -> Gateway? {
        let trimmed = input.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        let withScheme = trimmed.contains("://") ? trimmed : "http://" + trimmed
        guard let components = URLComponents(string: withScheme),
            let scheme = components.scheme?.lowercased(),
            scheme == "http" || scheme == "https",
            let host = components.host, !host.isEmpty,
            components.path.isEmpty || components.path == "/",
            components.query == nil, components.fragment == nil,
            components.user == nil, components.password == nil
        else { return nil }
        let usesTLS = scheme == "https"
        var cloudPort = usesTLS ? defaultTLSPort : defaultCloudPort
        if let explicit = components.port {
            guard let port = UInt16(exactly: explicit), port > 0 else { return nil }
            cloudPort = port
        }
        return Gateway(host: host, cloudPort: cloudPort, usesTLS: usesTLS)
    }

    private func url(scheme: String, path: String) -> URL {
        var components = URLComponents()
        components.scheme = scheme
        components.host = host
        components.port = Int(cloudPort)
        components.path = path
        guard let url = components.url else {
            // Host strings are validated before reaching here;
            // a failure indicates programmer error.
            preconditionFailure("invalid gateway endpoint: \(scheme)://\(host):\(cloudPort)\(path)")
        }
        return url
    }
}
