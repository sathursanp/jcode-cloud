import JCodeKit
import SwiftUI
import UIKit

struct PairingView: View {
    @Environment(AppModel.self) private var model
    @State private var host = Gateway.defaultTailscaleHost
    @State private var gatewayPort = String(Gateway.defaultPort)
    @State private var cloudPort = String(Gateway.defaultCloudPort)
    @State private var code = ""
    @State private var showManual = false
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
                DisclosureGroup(isExpanded: $showManual) {
                    manualPairing.padding(.top, 12)
                } label: {
                    Label("Use a manual pairing code", systemImage: "qrcode.viewfinder")
                        .font(.subheadline.weight(.semibold))
                        .foregroundStyle(Theme.textPrimary)
                        .padding(.vertical, 8)
                }
                .tint(Theme.accent)
                .padding(16)
                .background(Theme.surface)
                .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous))
                .overlay { RoundedRectangle(cornerRadius: Theme.Radius.large).stroke(Theme.border, lineWidth: 1) }
                Text("Your device connects over your Tailscale network. No account password is stored on this device.")
                    .font(.footnote)
                    .foregroundStyle(Theme.textTertiary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(16)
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
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 10) {
                Image(systemName: "cloud.fill")
                    .font(Theme.icon(20, weight: .semibold))
                    .foregroundStyle(Theme.accent)
                    .frame(width: 42, height: 42)
                    .background(Theme.surfaceElevated)
                    .clipShape(RoundedRectangle(cornerRadius: 12))
                Text("Jcode Cloud")
                    .font(Theme.sans(30, weight: .bold))
                    .foregroundStyle(Theme.textPrimary)
            }
            Text("Chat, monitor usage, and explore your workspace from your tailnet.")
                .font(.subheadline)
                .foregroundStyle(Theme.textSecondary)
        }
        .padding(.top, 24)
    }

    private var autoConnectCard: some View {
        Card {
            VStack(alignment: .leading, spacing: 16) {
                Label("One-Tap Tailscale Connect", systemImage: "bolt.horizontal.circle.fill")
                    .font(.headline)
                    .foregroundStyle(Theme.textPrimary)
                Text("Connect to the Jcode Cloud gateway and save its access token securely.")
                    .font(.footnote)
                    .foregroundStyle(Theme.textSecondary)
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
                        if isConnecting { ProgressView().tint(Theme.background).controlSize(.small) }
                        Text(isConnecting ? "Connecting..." : "Connect to Jcode Cloud")
                            .font(.headline)
                        Spacer()
                        Image(systemName: "arrow.up.right")
                    }
                    .foregroundStyle(Theme.background)
                    .padding(14)
                    .background(Theme.mintGradient)
                    .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
                }
                .buttonStyle(PressableButtonStyle())
                .disabled(isConnecting || UInt16(cloudPort) == nil || UInt16(gatewayPort) == nil)
                .accessibilityHint("Connects to \(host) and stores a gateway token in Keychain")
            }
        }
    }

    private var manualPairing: some View {
        VStack(alignment: .leading, spacing: 12) {
            TextField("Tailscale host", text: $host)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .modifier(CloudTextFieldStyle())
            TextField("Six-digit code", text: $code)
                .keyboardType(.numberPad)
                .modifier(CloudTextFieldStyle())
                .onChange(of: code) { _, value in code = String(value.filter(\.isNumber).prefix(6)) }
            HStack(spacing: 10) {
                Button(action: pairManually) {
                    Label("Pair", systemImage: "link")
                        .font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity)
                        .padding(12)
                        .background(Theme.surfaceElevated)
                        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
                }
                Button { showScanner = true } label: {
                    Label("Scan QR", systemImage: "qrcode.viewfinder")
                        .font(.subheadline.weight(.semibold))
                        .frame(maxWidth: .infinity)
                        .padding(12)
                        .background(Theme.surfaceElevated)
                        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
                }
            }
            .foregroundStyle(Theme.accent)
            .buttonStyle(PressableButtonStyle())
            Text("Run `jcode pair` on your server, then enter the code or scan its QR.")
                .font(.caption)
                .foregroundStyle(Theme.textTertiary)
        }
    }

    private func hostOption(_ option: String) -> some View {
        Button { host = option } label: {
            Text(option)
                .font(Theme.mono(12, weight: .medium))
                .lineLimit(1)
                .minimumScaleFactor(0.8)
                .foregroundStyle(host == option ? Theme.accent : Theme.textSecondary)
                .padding(.horizontal, 12)
                .frame(height: 40)
                .frame(maxWidth: .infinity)
                .background(host == option ? Theme.mintTint : Theme.surfaceElevated)
                .clipShape(Capsule())
                .overlay { Capsule().stroke(host == option ? Theme.accent.opacity(0.5) : Theme.border, lineWidth: 1) }
        }
        .buttonStyle(.plain)
    }

    private func portField(_ title: String, value: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title).font(.caption).foregroundStyle(Theme.textTertiary)
            TextField("Port", text: value)
                .font(Theme.mono(14))
                .keyboardType(.numberPad)
                .padding(10)
                .background(Theme.surfaceElevated)
                .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small))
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
