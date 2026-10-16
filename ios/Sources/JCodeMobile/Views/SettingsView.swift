import JCodeKit
import SwiftUI

/// Settings sheet: account (usage against caps, log out) and app/server info.
/// Native `List` restyled to tokens: `background` canvas, `surface` rows, `border` separators, eyebrow headers.
struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            List {
                SettingsAccountSection()
                SettingsInfoSection()
            }
            .task { await model.refreshAccount() }
            .scrollContentBackground(.hidden)
            .background(Theme.background)
            .listStyle(.insetGrouped)
            .listRowSeparatorTint(Theme.border)
            .dynamicTypeSize(.large ... .accessibility3)
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                        .font(Theme.sans(17, weight: .semibold))
                        .foregroundStyle(Theme.accent)
                }
            }
        }
        .preferredColorScheme(.dark)
        .onChange(of: model.activeServer == nil) { _, signedOut in
            // Logging out, or a rejected token, returns the app to the sign-in screen.
            if signedOut { dismiss() }
        }
    }
}
