import JCodeKit
import SwiftUI

/// Settings sheet: paired servers, appearance, notifications and app/server info.
/// Native `List` restyled to tokens: `background` canvas, `surface` rows, `border` separators, eyebrow headers.
struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State var showPairNew = false
    @AppStorage(AppAppearance.storageKey) private var appearance: AppAppearance = .system

    var body: some View {
        NavigationStack {
            List {
                SettingsServersSection(showPairNew: $showPairNew)
                SettingsAppearanceSection()
                SettingsNotificationsSection()
                SettingsInfoSection()
            }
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
        .preferredColorScheme(appearance.colorScheme)
        .sheet(isPresented: $showPairNew) {
            NavigationStack {
                PairingView()
                    .background(Theme.background)
                    .toolbar {
                        ToolbarItem(placement: .cancellationAction) {
                            Button("Cancel") { showPairNew = false }
                                .foregroundStyle(Theme.accent)
                        }
                    }
            }
            .preferredColorScheme(appearance.colorScheme)
        }
        .onChange(of: model.activeServer?.id) {
            showPairNew = false
        }
    }
}
