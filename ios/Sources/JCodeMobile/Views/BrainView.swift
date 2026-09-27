import SwiftUI

struct BrainView: View {
    @Environment(AppModel.self) private var model
    @State private var query = ""
    @State private var showDetail = false

    private var showingSearch: Bool { !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    var body: some View {
        VStack(spacing: 0) {
            header
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass").foregroundStyle(Theme.textTertiary)
                TextField("Search pages and notes", text: $query)
                    .font(.subheadline)
                    .foregroundStyle(Theme.textPrimary)
                    .tint(Theme.accent)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                if !query.isEmpty {
                    Button { query = "" } label: { Image(systemName: "xmark.circle.fill").foregroundStyle(Theme.textTertiary) }
                        .accessibilityLabel("Clear search")
                }
            }
            .padding(12)
            .background(Theme.surface)
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
            .padding(.horizontal, 16)
            List {
                if showingSearch {
                    ForEach(Array(model.brainSearchResults.enumerated()), id: \.offset) { _, result in
                        pageRow(path: result.path, title: result.path, detail: result.snippet, tags: [])
                    }
                } else {
                    ForEach(model.brainPages) { page in
                        pageRow(path: page.path, title: page.title, detail: page.path, tags: page.tags)
                    }
                }
            }
            .scrollContentBackground(.hidden)
            .listStyle(.plain)
            .background(Theme.background)
        }
        .background(Theme.background)
        .sheet(isPresented: $showDetail) { BrainDetailView(path: model.currentBrainPage?.path ?? "") }
        .task { await model.refreshBrainPages() }
        .task(id: query) {
            try? await Task.sleep(for: .milliseconds(300))
            guard !Task.isCancelled else { return }
            await model.searchBrain(query)
        }
    }

    private var header: some View {
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text("Brain").font(Theme.sans(26, weight: .bold)).foregroundStyle(Theme.textPrimary)
                Text("Versioned notes and project context").font(.subheadline).foregroundStyle(Theme.textSecondary)
            }
            Spacer()
            Button { Task { await model.refreshBrainPages() } } label: {
                Image(systemName: "arrow.clockwise")
                    .foregroundStyle(Theme.accent)
                    .frame(width: 44, height: 44)
                    .background(Theme.surface)
                    .clipShape(Circle())
            }
            .accessibilityLabel("Refresh Brain pages")
        }
        .padding(.horizontal, 16)
        .padding(.top, 16)
        .padding(.bottom, 12)
    }

    private func pageRow(path: String, title: String, detail: String, tags: [String]) -> some View {
        Button {
            Task {
                await model.openBrainPage(path: path)
                showDetail = model.currentBrainPage != nil
            }
        } label: {
            VStack(alignment: .leading, spacing: 6) {
                Text(title)
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                Text(detail)
                    .font(.caption)
                    .foregroundStyle(Theme.textTertiary)
                    .lineLimit(2)
                if !tags.isEmpty {
                    HStack(spacing: 5) {
                        ForEach(tags.prefix(4), id: \.self) { tag in
                            Text("#\(tag)")
                                .font(Theme.mono(9))
                                .foregroundStyle(Theme.cyan)
                                .padding(.horizontal, 8)
                                .padding(.vertical, 4)
                                .background(Theme.cyan.opacity(0.1))
                                .clipShape(Capsule())
                        }
                    }
                }
            }
            .padding(.vertical, 4)
            .contentShape(Rectangle())
        }
        .listRowBackground(Theme.surface)
        .buttonStyle(.plain)
    }
}
