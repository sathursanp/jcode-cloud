import Foundation

/// Describes a jcode server gateway endpoint.
///
/// The server exposes:
/// - `GET  http://host:port/health`  reachability + version probe
/// - `POST http://host:port/pair`    pairing-code -> auth-token exchange
/// - `ws://host:port/ws`             newline-delimited JSON protocol over WebSocket
public struct Gateway: Hashable, Sendable {
    public static let defaultPort: UInt16 = 7643
    public static let defaultCloudPort: UInt16 = 8080
    public static let defaultTailscaleHost = "jcode-cloud"
    public static let fallbackTailscaleIP = "100.69.126.47"

    public var host: String
    public var port: UInt16
    public var cloudPort: UInt16

    public init(
        host: String,
        port: UInt16 = Gateway.defaultPort,
        cloudPort: UInt16 = Gateway.defaultCloudPort
    ) {
        self.host = host
        self.port = port
        self.cloudPort = cloudPort
    }

    public var healthURL: URL {
        url(scheme: "http", port: port, path: "/health")
    }

    public var pairURL: URL {
        url(scheme: "http", port: port, path: "/pair")
    }

    public var webSocketURL: URL {
        url(scheme: "ws", port: port, path: "/ws")
    }

    public var cloudBaseURL: URL {
        url(scheme: "http", port: cloudPort, path: "")
    }

    private func url(scheme: String, port: UInt16, path: String) -> URL {
        var components = URLComponents()
        components.scheme = scheme
        components.host = host
        components.port = Int(port)
        components.path = path
        guard let url = components.url else {
            // Host strings from pairing are validated before reaching here;
            // a failure indicates programmer error.
            preconditionFailure("invalid gateway endpoint: \(scheme)://\(host):\(port)\(path)")
        }
        return url
    }
}

/// Parses `jcode://pair?host=H&port=P&cloud_port=C&code=X` URIs from QR codes.
public enum PairURI {
    public struct Payload: Equatable, Sendable {
        public var gateway: Gateway
        public var code: String

        public init(gateway: Gateway, code: String) {
            self.gateway = gateway
            self.code = code
        }
    }

    public static func parse(_ string: String) -> Payload? {
        guard let components = URLComponents(string: string),
            components.scheme == "jcode",
            components.host == "pair" || components.path == "pair"
                || components.host == nil && components.path == "/pair"
        else { return nil }
        let items = components.queryItems ?? []
        func value(_ name: String) -> String? {
            items.first(where: { $0.name == name })?.value
        }
        guard let host = value("host"), !host.isEmpty,
            let code = value("code"), !code.isEmpty
        else { return nil }
        let port = value("port").flatMap(UInt16.init) ?? Gateway.defaultPort
        let cloudPort = value("cloud_port").flatMap(UInt16.init) ?? Gateway.defaultCloudPort
        return Payload(gateway: Gateway(host: host, port: port, cloudPort: cloudPort), code: code)
    }
}

/// Parses `jcode://cloud?host=H&port=7643&cloud_port=8080` deep links.
public enum CloudURI {
    public static func parse(_ string: String) -> Gateway? {
        guard let components = URLComponents(string: string),
            components.scheme == "jcode",
            components.host == "cloud" || components.path == "cloud"
        else { return nil }
        let items = components.queryItems ?? []
        func value(_ name: String) -> String? {
            items.first(where: { $0.name == name })?.value
        }
        let host = value("host") ?? Gateway.defaultTailscaleHost
        guard !host.isEmpty else { return nil }
        let port = value("port").flatMap(UInt16.init) ?? Gateway.defaultPort
        let cloudPort = value("cloud_port").flatMap(UInt16.init) ?? Gateway.defaultCloudPort
        return Gateway(host: host, port: port, cloudPort: cloudPort)
    }
}
