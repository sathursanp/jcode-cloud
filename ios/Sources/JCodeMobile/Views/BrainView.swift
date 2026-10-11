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
        VStack(spacing: 16) {
            header
            searchField
            folderFilterBar
            ScrollView {
                pageList
                    .padding(.horizontal, 16)
                    .padding(.bottom, 16)
            }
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

    private var header: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 6) {
                Eyebrow("Knowledge")
                Text("Brain")
                    .modifier(Theme.pageTitle)
                    .foregroundStyle(Theme.textPrimary)
                    .accessibilityAddTraits(.isHeader)
                Text("Versioned notes and project context")
                    .font(Theme.sans(15))
                    .foregroundStyle(Theme.textSecondary)
            }
            Spacer(minLength: 12)
            Button { Task { await model.refreshBrainPages() } } label: {
                Image(systemName: "arrow.clockwise")
                    .font(Theme.icon(16, weight: .medium))
                    .foregroundStyle(Theme.textSecondary)
                    .frame(width: 44, height: 44)
                    .overlay { Circle().stroke(Theme.border, lineWidth: 1) }
                    .contentShape(Circle())
            }
            .buttonStyle(PressableButtonStyle())
            .accessibilityLabel("Refresh Brain pages")
        }
        .padding(.horizontal, 16)
        .padding(.top, 16)
    }

    private var searchField: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass")
                .font(Theme.icon(16))
                .foregroundStyle(Theme.textTertiary)
                .accessibilityHidden(true)
            TextField("Search \(pages.count) pages", text: $query)
                .font(Theme.sans(15))
                .foregroundStyle(Theme.textPrimary)
                .tint(Theme.accent)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
            if !query.isEmpty {
                Button { query = "" } label: {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundStyle(Theme.textTertiary)
                        .frame(width: 44, height: 44)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Clear search")
            }
        }
        .padding(.leading, 12)
        .frame(height: 44)
        .background(
            Theme.surfaceElevated,
            in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
        )
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                .stroke(Theme.border, lineWidth: 1)
        }
        .padding(.horizontal, 16)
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
    }

    private func folderChip(_ title: String, count: Int, folder: String?) -> some View {
        let isSelected = selectedFolder == folder
        return SelectableChip("\(title) \(count)", isSelected: isSelected) {
            selectedFolder = folder
        }
        .accessibilityLabel("\(title), \(count) pages")
        .accessibilityIdentifier("brain_folder_\(folder ?? "all")")
        .accessibilityValue(isSelected ? "Selected" : "")
    }

    @ViewBuilder
    private var pageList: some View {
        if showingSearch {
            pageContainer {
                ForEach(Array(model.brainSearchResults.enumerated()), id: \.offset) { _, result in
                    if !result.path.hasPrefix("__jcode_verification__/") {
                        pageRow(
                            path: result.path,
                            title: result.path,
                            detail: result.snippet,
                            tags: [],
                            mtime: pages.first { $0.path == result.path }?.mtime
                        )
                    }
                }
            }
        } else {
            pageContainer {
                ForEach(folderGroups.filter { selectedFolder == nil || $0.path == selectedFolder }) { folder in
                    DisclosureGroup(isExpanded: folderExpansion(folder.path)) {
                        ForEach(folder.pages) { page in
                            pageRow(path: page.path, title: page.title, detail: page.path, tags: page.tags, mtime: page.mtime)
                        }
                    } label: {
                        BrainFolderLabel(path: folder.path, count: folder.pages.count)
                    }
                    .accessibilityIdentifier("brain_folder_section_\(folder.path)")
                }
            }
        }
    }

    /// One shared container for the index: surface, 1px border, `Radius.large`.
    private func pageContainer<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous)
        return VStack(spacing: 0, content: content)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.surface, in: shape)
            .clipShape(shape)
            .overlay { shape.stroke(Theme.border, lineWidth: 1) }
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

    private func pageRow(path: String, title: String, detail: String, tags: [String], mtime: Int?) -> some View {
        BrainPageRow(title: title, detail: detail, tags: tags, mtime: mtime) {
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
