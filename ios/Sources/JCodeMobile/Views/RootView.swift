import JCodeKit
import SwiftUI
import UIKit

struct RootView: View {
    @Environment(AppModel.self) private var model
    @State private var deepLinkError: String?

    var body: some View {
        GeometryReader { proxy in
            ZStack {
                Theme.background.ignoresSafeArea()
                if model.activeServer == nil {
                    PairingView()
                } else {
                    appShell(topInset: proxy.safeAreaInsets.top)
                }
                if model.activeServer != nil, !model.apiReady {
                    LaunchView()
                        .transition(.opacity)
                        .zIndex(1)
                }
            }
            .animation(.easeOut(duration: 0.3), value: model.apiReady)
            .environment(\.compactEdgePads, CompactEdgePads(safeArea: proxy.safeAreaInsets))
            .task {
                await model.bootstrapFromBackend()
            }
            .task {
                await model.waitForAPI()
            }
            .onChange(of: model.activeServer?.id) {
                Task { await model.syncPushRegistration() }
            }
            .onOpenURL { url in
                if let cloudGateway = cloudGateway(from: url) {
                    Task {
                        do {
                            try await model.connectTailscaleAuto(
                                host: cloudGateway.host,
                                cloudPort: cloudGateway.cloudPort,
                                gatewayPort: cloudGateway.port
                            )
                        } catch { deepLinkError = error.localizedDescription }
                    }
                    return
                }
                guard let payload = PairURI.parse(url.absoluteString) else { return }
                Task {
                    do {
                        try await model.pair(gateway: payload.gateway, code: payload.code, deviceName: UIDevice.current.name)
                    } catch { deepLinkError = "Pairing failed: \(error.localizedDescription)" }
                }
            }
            .alert("Connection", isPresented: .init(
                get: { deepLinkError != nil },
                set: { if !$0 { deepLinkError = nil } }
            )) {
                Button("OK", role: .cancel) {}
            } message: {
                Text(deepLinkError ?? "")
            }
        }
    }

    /// Tab screens scroll under the status bar. An opaque `background` strip covers the top
    /// safe-area inset so content never shows through the clock. Chat has its own header.
    private func appShell(topInset: CGFloat) -> some View {
        Group {
            switch model.selectedTab {
            case .dashboard: DashboardView()
            case .chat: ChatView()
            case .brain: BrainView()
            case .graphs: GraphsView()
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .overlay(alignment: .top) {
            if model.selectedTab != .chat {
                Theme.background
                    .frame(height: topInset)
                    .ignoresSafeArea(edges: .top)
                    .allowsHitTesting(false)
                    .accessibilityHidden(true)
            }
        }
        .safeAreaInset(edge: .bottom, spacing: 0) {
            if model.selectedTab != .chat {
                AppTabBar(selection: Binding(
                    get: { model.selectedTab },
                    set: { model.selectedTab = $0 }
                ))
            }
        }
    }

    private func cloudGateway(from url: URL) -> Gateway? {
        if let gateway = CloudURI.parse(url.absoluteString) { return gateway }
        guard url.scheme == "jcode-cloud",
            let components = URLComponents(url: url, resolvingAgainstBaseURL: false)
        else { return nil }
        let items = components.queryItems ?? []
        let value = { (name: String) -> String? in items.first(where: { $0.name == name })?.value }
        let uriHost = components.host.flatMap { ["cloud", "connect"].contains($0) ? nil : $0 }
        let host = value("host") ?? uriHost ?? Gateway.defaultTailscaleHost
        let gatewayPort = value("port").flatMap(UInt16.init) ?? Gateway.defaultPort
        let cloudPort = value("cloud_port").flatMap(UInt16.init) ?? Gateway.defaultCloudPort
        return Gateway(host: host, port: gatewayPort, cloudPort: cloudPort)
    }
}
