import JCodeKit
import SwiftUI

/// Sign-in screen: server, username and password. The API issues this device its own token.
struct LoginView: View {
    @Environment(AppModel.self) private var model
    @State private var serverURL = "http://\(Gateway.defaultTailscaleHost):\(Gateway.defaultCloudPort)"
    @State private var username = ""
    @State private var password = ""
    @State private var isSigningIn = false
    @State private var errorMessage: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                header
                if let notice = model.signInNotice, errorMessage == nil {
                    ErrorBanner(message: notice) { model.signInNotice = nil }
                }
                if let errorMessage {
                    ErrorBanner(message: errorMessage) { self.errorMessage = nil }
                }
                signInCard
                Text("Each device signs in with its own token. Log out in Settings to revoke this device.")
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
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 10) {
            Eyebrow("Jcode Cloud")
            Text("Sign in")
                .modifier(Theme.heroDisplay)
                .foregroundStyle(Theme.textPrimary)
            Text("Chat, monitor usage, and explore your workspace from anywhere you can reach your server.")
                .font(.subheadline)
                .foregroundStyle(Theme.textSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var signInCard: some View {
        PanelCard {
            VStack(alignment: .leading, spacing: 14) {
                VStack(alignment: .leading, spacing: 6) {
                    Eyebrow("Server")
                    TextField("host:8080 or https://host", text: $serverURL)
                        .keyboardType(.URL)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .modifier(CloudTextFieldStyle())
                }
                HStack(spacing: 8) {
                    serverOption(Gateway.defaultTailscaleHost)
                    serverOption(Gateway.fallbackTailscaleIP)
                }
                VStack(alignment: .leading, spacing: 6) {
                    Eyebrow("Username")
                    TextField("Username", text: $username)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .textContentType(.username)
                        .modifier(CloudTextFieldStyle())
                }
                VStack(alignment: .leading, spacing: 6) {
                    Eyebrow("Password")
                    SecureField("Password", text: $password)
                        .textContentType(.password)
                        .modifier(CloudTextFieldStyle())
                }
                Button(action: signIn) {
                    HStack(spacing: 8) {
                        if isSigningIn {
                            ProgressView()
                                .tint(Theme.background)
                                .controlSize(.small)
                        }
                        Text(isSigningIn ? "Signing in..." : "Sign in")
                    }
                    .frame(maxWidth: .infinity)
                }
                .buttonStyle(.pill)
                .disabled(isSigningIn || serverURL.isEmpty || username.isEmpty || password.isEmpty)
                .accessibilityHint("Signs in to \(serverURL) and keeps this device's token in Keychain")
            }
        }
    }

    private func serverOption(_ option: String) -> some View {
        let value = "http://\(option):\(Gateway.defaultCloudPort)"
        return SelectableChip(option, isSelected: serverURL == value) { serverURL = value }
            .frame(maxWidth: .infinity)
    }

    private func signIn() {
        isSigningIn = true
        errorMessage = nil
        model.signInNotice = nil
        Task {
            defer { isSigningIn = false }
            do {
                try await model.signIn(serverURL: serverURL, username: username, password: password)
                password = ""
            } catch {
                errorMessage = error.localizedDescription
            }
        }
    }
}
