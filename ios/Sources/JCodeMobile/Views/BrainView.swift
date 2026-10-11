import JCodeKit
import SwiftUI

struct BrainView: View {
    @Environment(AppModel.self) private var model
    @State private var query = ""
    @State private var showDetail = false
    @State private var selectedFolder: String?
    @State private var expandedFolders: Set<String> = []
    @State private var initializedFolders = false

    private var showingSearch: Bool { !query.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    private var pages: [CloudBrainPageSummary] {
        model.brainPages.filter { !$0.path.hasPrefix("__jcode_verification__/") }
    }
    private var folderGroups: [BrainFolder] {
        let groups = Dictionary(grouping: pages) { page in
            let directory = page.path.split(separator: "/").dropLast().joined(separator: "/")
            return directory.isEmpty ? "Root" : directory
        }
        return groups.map { BrainFolder(path: $0.key, pages: $0.value.sorted { $0.path < $1.path }) }
            .sorted { lhs, rhs in
                if lhs.path == "Root" { return rhs.path != "Root" }
                if rhs.path == "Root" { return false }
                let lhsIsPrivate = lhs.path.hasPrefix("_")
                let rhsIsPrivate = rhs.path.hasPrefix("_")
                if lhsIsPrivate != rhsIsPrivate { return !lhsIsPrivate }
                return lhs.path.localizedCaseInsensitiveCompare(rhs.path) == .orderedAscending
            }
    }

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
            folderFilterBar
            List {
                if showingSearch {
                    ForEach(Array(model.brainSearchResults.enumerated()), id: \.offset) { _, result in
                        if !result.path.hasPrefix("__jcode_verification__/") {
                            pageRow(path: result.path, title: result.path, detail: result.snippet, tags: [])
                        }
                    }
                } else {
                    ForEach(folderGroups.filter { selectedFolder == nil || $0.path == selectedFolder }) { folder in
                        DisclosureGroup(isExpanded: folderExpansion(folder.path)) {
                            ForEach(folder.pages) { page in
                                pageRow(path: page.path, title: page.title, detail: page.path, tags: page.tags)
                            }
                        } label: {
                            HStack(spacing: 8) {
                                Image(systemName: "folder.fill").foregroundStyle(Theme.accent)
                                Text(folder.path).font(.subheadline.weight(.semibold)).foregroundStyle(Theme.textPrimary)
                                Spacer()
                                Text("\(folder.pages.count)")
                                    .font(Theme.mono(9, weight: .medium))
                                    .foregroundStyle(Theme.textSecondary)
                                    .padding(.horizontal, 8)
                                    .padding(.vertical, 4)
                                    .background(Theme.surfaceElevated)
                                    .clipShape(Capsule())
                            }
                        }
                        .listRowBackground(Theme.surface)
                        .accessibilityIdentifier("brain_folder_section_\(folder.path)")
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
        .onChange(of: folderGroups.map(\.path)) {
            guard !initializedFolders, !folderGroups.isEmpty else { return }
            expandedFolders = Set(folderGroups.map(\.path))
            initializedFolders = true
        }
        .onChange(of: selectedFolder) {
            if let selectedFolder { expandedFolders.insert(selectedFolder) }
        }
    }

    private var folderFilterBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                folderChip("All", count: pages.count, folder: nil)
                ForEach(folderGroups) { folder in
                    folderChip(folder.path, count: folder.pages.count, folder: folder.path)
                }
            }
            .padding(.horizontal, 16)
        }
        .padding(.bottom, 8)
    }

    private func folderChip(_ title: String, count: Int, folder: String?) -> some View {
        Button { selectedFolder = folder } label: {
            Text("\(title) (\(count))")
                .font(Theme.mono(9, weight: .medium))
                .foregroundStyle(selectedFolder == folder ? Theme.accent : Theme.textSecondary)
                .padding(.horizontal, 10)
                .padding(.vertical, 8)
                .background(selectedFolder == folder ? Theme.mintTint : Theme.surface)
                .clipShape(Capsule())
                .overlay(Capsule().stroke(selectedFolder == folder ? Theme.accent.opacity(0.4) : Theme.border, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .accessibilityLabel("\(title), \(count) pages")
        .accessibilityIdentifier("brain_folder_\(folder ?? "all")")
        .accessibilityValue(selectedFolder == folder ? "Selected" : "")
    }

    private func folderExpansion(_ folder: String) -> Binding<Bool> {
        Binding(
            get: { expandedFolders.contains(folder) },
            set: { isExpanded in
                if isExpanded { expandedFolders.insert(folder) }
                else { expandedFolders.remove(folder) }
            }
        )
    }

    private var header: some View {
        HStack {
            VStack(alignment: .leading, spacing: 4) {
                Text("KNOWLEDGE")
                    .font(.caption.weight(.semibold))
                    .tracking(0.9)
                    .foregroundStyle(Theme.accent)
                Text("Brain")
                    .font(.largeTitle.weight(.medium))
                    .foregroundStyle(Theme.textPrimary)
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
        BrainPageRow(title: title, detail: detail, tags: tags) {
            Task {
                await model.openBrainPage(path: path)
                showDetail = model.currentBrainPage != nil
            }
        }
    }
}

private struct BrainFolder: Identifiable {
    let path: String
    let pages: [CloudBrainPageSummary]
    var id: String { path }
}
