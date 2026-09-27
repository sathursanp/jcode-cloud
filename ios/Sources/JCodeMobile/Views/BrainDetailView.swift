import JCodeKit
import SwiftUI

struct BrainDetailView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let path: String
    @State private var isEditing = false
    @State private var draft = ""
    @State private var errorMessage: String?
    @State private var isSaving = false

    private var page: CloudBrainPage? { model.currentBrainPage }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    if let page {
                        Text(page.title)
                            .font(Theme.sans(24, weight: .bold))
                            .foregroundStyle(Theme.textPrimary)
                        Text(page.path)
                            .font(Theme.mono(10))
                            .foregroundStyle(Theme.textTertiary)
                        if isEditing {
                            TextEditor(text: $draft)
                                .font(Theme.mono(13))
                                .foregroundStyle(Theme.textPrimary)
                                .scrollContentBackground(.hidden)
                                .padding(8)
                                .frame(minHeight: 360)
                                .background(Theme.surface)
                                .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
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
                .padding(16)
            }
            .background(Theme.background)
            .navigationTitle("Brain page")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Done") { dismiss() } }
                ToolbarItem(placement: .primaryAction) {
                    Button(isEditing ? (isSaving ? "Saving..." : "Save") : "Edit") {
                        if isEditing { Task { await save() } }
                        else { draft = page?.content ?? ""; isEditing = true }
                    }
                    .disabled(isSaving || page == nil)
                    .foregroundStyle(Theme.accent)
                }
            }
        }
        .preferredColorScheme(.dark)
        .task { await model.openBrainPage(path: path) }
    }

    private var backlinks: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("BACKLINKS")
                .font(Theme.mono(10, weight: .semibold))
                .tracking(0.8)
                .foregroundStyle(Theme.textTertiary)
            if model.brainBacklinks.isEmpty {
                Text("No backlinks").font(.footnote).foregroundStyle(Theme.textTertiary)
            } else {
                ForEach(Array(model.brainBacklinks.enumerated()), id: \.offset) { _, link in
                    Button {
                        Task { await model.openBrainPage(path: link.path) }
                    } label: {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(link.path).font(.subheadline.weight(.medium)).foregroundStyle(Theme.accent)
                            Text(link.snippet).font(.caption).foregroundStyle(Theme.textSecondary).lineLimit(2)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(10)
                        .background(Theme.surface)
                        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small))
                    }
                    .buttonStyle(.plain)
                }
            }
        }
        .padding(.top, 8)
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
