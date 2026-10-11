import JCodeKit
import SwiftUI

/// Settings sheet: servers, model + reasoning effort, session, info.
/// Native `List` restyled to tokens: `background` canvas, `surface` rows, `border` separators, eyebrow headers.
struct SettingsView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State var renameDraft = ""
    @State var showRename = false
    @State var showPairNew = false
    @State private var showModelPicker = false

    var body: some View {
        NavigationStack {
            List {
                SettingsServersSection(showPairNew: $showPairNew)
                modelSection
                SettingsSessionsSection(renameDraft: $renameDraft, showRename: $showRename)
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
        .preferredColorScheme(.dark)
        .alert("Rename session", isPresented: $showRename) {
            TextField("Title", text: $renameDraft)
            Button("Rename") {
                model.renameSession(renameDraft)
            }
            Button("Cancel", role: .cancel) {}
        }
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
            .preferredColorScheme(.dark)
        }
        .sheet(isPresented: $showModelPicker) {
            ModelEffortPickerSheet()
                .presentationDetents([.medium, .large])
                .presentationBackground(Theme.surface)
                .preferredColorScheme(.dark)
        }
        .onChange(of: model.activeServer?.id) {
            showPairNew = false
        }
    }

    /// Model and reasoning effort rows. Each shows its current value with a chevron and opens the picker.
    private var modelSection: some View {
        Section {
            settingsRow(
                title: "Model",
                value: modelRowValue,
                hint: "Opens model and reasoning effort options"
            )
            if let effort = model.session.reasoningEffort {
                settingsRow(
                    title: "Reasoning effort",
                    value: effort,
                    hint: "Opens model and reasoning effort options"
                )
            }
        } header: {
            Eyebrow("Model")
        }
    }

    private var modelRowValue: String {
        guard let id = model.modelCatalog?.selectedModel ?? model.session.modelName else { return "Not set" }
        return ModelDisplayName.short(id)
    }

    private func settingsRow(title: String, value: String, hint: String) -> some View {
        Button {
            showModelPicker = true
        } label: {
            HStack(spacing: 8) {
                Text(title)
                    .font(.subheadline)
                    .foregroundStyle(Theme.textPrimary)
                Spacer(minLength: 8)
                Text(value)
                    .font(Theme.mono(12))
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(1)
                    .truncationMode(.middle)
                Image(systemName: "chevron.right")
                    .font(Theme.icon(12, weight: .semibold))
                    .foregroundStyle(Theme.textTertiary)
                    .accessibilityHidden(true)
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .listRowBackground(Theme.surface)
        .accessibilityLabel(title)
        .accessibilityValue(value)
        .accessibilityHint(hint)
    }
}
