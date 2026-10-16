import JCodeKit
import SwiftUI

struct BrainDetailView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @AppStorage(AppAppearance.storageKey) private var appearance: AppAppearance = .system
    let path: String
    @State private var isEditing = false
    @State private var draft = ""
    @State private var errorMessage: String?
    @State private var isSaving = false

    private var page: CloudBrainPage? { model.currentBrainPage }

    var body: some View {
        NavigationStack {
            VStack(spacing: 0) {
                topBar
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        if let page {
                            VStack(alignment: .leading, spacing: 6) {
                                Text(page.title)
                                    .modifier(Theme.pageTitle)
                                    .foregroundStyle(Theme.textPrimary)
                                    .accessibilityAddTraits(.isHeader)
                                Text(metaLine(for: page))
                                    .font(Theme.mono(11))
                                    .monospacedDigit()
                                    .foregroundStyle(Theme.textTertiary)
                            }
                            if isEditing {
                                TextEditor(text: $draft)
                                    .font(Theme.mono(13))
                                    .foregroundStyle(Theme.textPrimary)
                                    .scrollContentBackground(.hidden)
                                    .padding(8)
                                    .frame(minHeight: 360)
                                    .background(
                                        Theme.surfaceElevated,
                                        in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                                    )
                                    .overlay {
                                        RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                                            .stroke(Theme.border, lineWidth: 1)
                                    }
                            } else {
                                MarkdownText(page.content)
                            }
                            backlinks
                        } else {
                            ProgressView().tint(Theme.accent).frame(maxWidth: .infinity)
                        }
                        if let errorMessage {
                            Text(errorMessage).font(.footnote).foregroundStyle(Theme.error)
                        }
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 20)
                }
            }
            .background(Theme.background)
            .toolbar(.hidden, for: .navigationBar)
        }
        .preferredColorScheme(appearance.colorScheme)
        .task { await model.openBrainPage(path: path) }
    }

    private var topBar: some View {
        HStack {
            Button("Done") { dismiss() }
                .font(Theme.sans(17, weight: .semibold))
                .foregroundStyle(Theme.accent)
                .frame(minHeight: 44, alignment: .leading)
                .contentShape(Rectangle())
            Spacer(minLength: 12)
            Button(editLabel) {
                if isEditing { Task { await save() } }
                else { draft = page?.content ?? ""; isEditing = true }
            }
            .buttonStyle(.quiet)
            .disabled(isSaving || page == nil)
        }
        .padding(.horizontal, 16)
        .padding(.top, 12)
        .padding(.bottom, 8)
        .overlay(alignment: .bottom) {
            Rectangle().fill(Theme.borderSoft).frame(height: 1).accessibilityHidden(true)
        }
    }

    private var editLabel: String {
        guard isEditing else { return "Edit" }
        return isSaving ? "Saving..." : "Save"
    }

    private func metaLine(for page: CloudBrainPage) -> String {
        var line = "brain/\(page.path)"
        if let stamp = BrainTime.editedStamp(page.mtime) {
            line += " · edited \(stamp)"
        }
        return line
    }

    private var backlinks: some View {
        PanelCard {
            VStack(alignment: .leading, spacing: 10) {
                Eyebrow("Backlinks")
                if model.brainBacklinks.isEmpty {
                    Text("No backlinks")
                        .font(Theme.sans(13))
                        .foregroundStyle(Theme.textTertiary)
                } else {
                    ForEach(Array(model.brainBacklinks.enumerated()), id: \.offset) { _, link in
                        Button {
                            Task { await model.openBrainPage(path: link.path) }
                        } label: {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(link.path)
                                    .font(Theme.sans(15))
                                    .foregroundStyle(Theme.accent)
                                Text(link.snippet)
                                    .font(Theme.sans(13))
                                    .foregroundStyle(Theme.textSecondary)
                                    .lineLimit(2)
                            }
                            .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
        }
    }

    private func save() async {
        guard let page else { return }
        isSaving = true
        errorMessage = nil
        do {
            try await model.saveBrainPage(path: page.path, content: draft)
            isEditing = false
        } catch {
            errorMessage = error.localizedDescription
        }
        isSaving = false
    }
}
