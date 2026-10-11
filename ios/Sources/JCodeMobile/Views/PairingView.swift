import JCodeKit
import SwiftUI
import UIKit

struct PairingView: View {
    @Environment(AppModel.self) private var model
    @State private var host = Gateway.defaultTailscaleHost
    @State private var gatewayPort = String(Gateway.defaultPort)
    @State private var cloudPort = String(Gateway.defaultCloudPort)
    @State private var code = ""
    @State private var showScanner = false
    @State private var isConnecting = false
    @State private var errorMessage: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                header
                if let errorMessage {
                    ErrorBanner(message: errorMessage) { self.errorMessage = nil }
                }
                autoConnectCard
                manualCard
                Text("Your device connects over your Tailscale network. No account password is stored on this device.")
                    .font(.footnote)
                    .foregroundStyle(Theme.textTertiary)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: .infinity)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(.horizontal, 16)
            .padding(.top, 24)
            .padding(.bottom, 40)
        }
        .scrollDismissesKeyboard(.interactively)
        .sheet(isPresented: $showScanner) {
            QRScannerView { scanned in
                showScanner = false
                guard let payload = PairURI.parse(scanned) else {
                    errorMessage = "That QR code is not a Jcode pairing code."
                    return
                }
                Task {
                    do {
                        try await model.pair(gateway: payload.gateway, code: payload.code, deviceName: UIDevice.current.name)
                    } catch { errorMessage = error.localizedDescription }
                }
            }
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            Eyebrow("Tailnet / Pairing")
            Text("Jcode Cloud")
                .modifier(Theme.heroDisplay)
                .foregroundStyle(Theme.textPrimary)
            Text("Chat, monitor usage, and explore your workspace from your tailnet.")
                .font(.subheadline)
                .foregroundStyle(Theme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var autoConnectCard: some View {
        PanelCard {
            VStack(alignment: .leading, spacing: 14) {
                HStack(spacing: 10) {
                    LiveDot(active: true)
                    Text("One-Tap Tailscale Connect")
                        .modifier(Theme.cardTitle)
                        .foregroundStyle(Theme.textPrimary)
                }
                Text("Connect to the Jcode Cloud gateway and save its access token securely.")
                    .font(.subheadline)
                    .foregroundStyle(Theme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                NestedCard {
                    HStack(spacing: 8) {
                        Text("Tailnet host")
                            .font(.footnote)
                            .foregroundStyle(Theme.textSecondary)
                        Spacer(minLength: 8)
                        Text("\(host):\(gatewayPort)")
                            .font(Theme.mono(12))
                            .foregroundStyle(Theme.textPrimary)
                            .lineLimit(1)
                            .minimumScaleFactor(0.7)
                    }
                }
                HStack(spacing: 8) {
                    hostOption(Gateway.defaultTailscaleHost)
                    hostOption(Gateway.fallbackTailscaleIP)
                }
                HStack(spacing: 12) {
                    portField("Cloud", value: $cloudPort)
                    portField("Gateway", value: $gatewayPort)
                }
                Button(action: connectAutomatically) {
                    HStack(spacing: 8) {
                        if isConnecting {
                            ProgressView()
                                .tint(Theme.background)
                                .controlSize(.small)
                        }
                        Text(isConnecting ? "Connecting..." : "Connect to Jcode Cloud")
                    }
                    .frame(maxWidth: .infinity)
                }
                .buttonStyle(.pill)
                .disabled(isConnecting || UInt16(cloudPort) == nil || UInt16(gatewayPort) == nil)
                .accessibilityHint("Connects to \(host) and stores a gateway token in Keychain")
            }
        }
    }

    private var manualCard: some View {
        PanelCard {
            VStack(alignment: .leading, spacing: 14) {
                Text("Use a manual pairing code")
                    .modifier(Theme.cardTitle)
                    .foregroundStyle(Theme.textPrimary)
                Text(manualHint)
                    .font(.subheadline)
                    .foregroundStyle(Theme.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)
                VStack(alignment: .leading, spacing: 6) {
                    Eyebrow("Pairing code")
                    TextField("Six-digit code", text: $code)
                        .keyboardType(.numberPad)
                        .tracking(2)
                        .modifier(CloudTextFieldStyle())
                        .onChange(of: code) { _, value in code = String(value.filter(\.isNumber).prefix(6)) }
                }
                HStack(spacing: 10) {
                    Button(action: pairManually) {
                        Text("Pair")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.quiet)
                    Button { showScanner = true } label: {
                        Label("Scan QR", systemImage: "qrcode.viewfinder")
                            .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.quiet)
                }
            }
        }
    }

    /// Inline `jcode pair` in mono, the rest in the body style.
    private var manualHint: AttributedString {
        var text = AttributedString("Run jcode pair on your server, then enter the code or scan its QR.")
        if let range = text.range(of: "jcode pair") {
            text[range].font = Theme.mono(13)
            text[range].foregroundColor = Theme.textPrimary
        }
        return text
    }

    private func hostOption(_ option: String) -> some View {
        SelectableChip(option, isSelected: host == option) { host = option }
            .frame(maxWidth: .infinity)
    }

    private func portField(_ title: String, value: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Eyebrow(title)
            TextField("Port", text: value)
                .keyboardType(.numberPad)
                .font(Theme.mono(14))
                .foregroundStyle(Theme.textPrimary)
                .tint(Theme.accent)
                .padding(.horizontal, 12)
                .frame(minHeight: 44)
                .background(
                    Theme.surfaceElevated,
                    in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                )
                .overlay {
                    RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                        .stroke(Theme.border, lineWidth: 1)
                }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private func connectAutomatically() {
        guard let cloudValue = UInt16(cloudPort), let gatewayValue = UInt16(gatewayPort) else { return }
        isConnecting = true
        errorMessage = nil
        Task {
            defer { isConnecting = false }
            do {
                try await model.connectTailscaleAuto(host: host, cloudPort: cloudValue, gatewayPort: gatewayValue)
            } catch { errorMessage = error.localizedDescription }
        }
    }

    private func pairManually() {
        guard code.count == 6, let port = UInt16(gatewayPort), let cloud = UInt16(cloudPort) else {
            errorMessage = "Enter a six-digit code and valid ports."
            return
        }
        Task {
            do {
                try await model.pair(gateway: Gateway(host: host, port: port, cloudPort: cloud), code: code, deviceName: UIDevice.current.name)
            } catch { errorMessage = error.localizedDescription }
        }
    }
}
