import JCodeKit
import SwiftUI

struct GraphsView: View {
    @Environment(AppModel.self) private var model
    @State private var query = ""
    @State private var community = "All"
    @State private var selectedNode: CloudGraphNode?

    private var nodes: [CloudGraphNode] { model.currentGraph?.nodes ?? [] }
    private var communities: [String] {
        ["All"] + Array(Set(nodes.map(communityName).filter { !$0.isEmpty })).sorted()
    }
    private var filteredNodes: [CloudGraphNode] {
        nodes.filter { node in
            let matchesQuery = query.isEmpty || node.label.localizedCaseInsensitiveContains(query)
                || (node.file ?? "").localizedCaseInsensitiveContains(query)
            let matchesCommunity = community == "All" || communityName(node) == community
            return matchesQuery && matchesCommunity
        }
    }

    var body: some View {
        VStack(spacing: 12) {
            header
            filters
            GraphCanvasView(nodes: filteredNodes, links: model.currentGraph?.links ?? [], selectedNode: $selectedNode)
                .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.large))
                .overlay { RoundedRectangle(cornerRadius: Theme.Radius.large).stroke(Theme.border, lineWidth: 1) }
                .padding(.horizontal, 16)
            if let selectedNode {
                GraphNodeDetailCard(node: selectedNode) { self.selectedNode = nil }
                    .padding(.horizontal, 16)
            }
            if let graph = model.currentGraph {
                Text("\(graph.totalNodes) nodes · \(graph.totalLinks) links\(graph.trimmed ? " · preview" : "")")
                    .font(Theme.mono(10))
                    .foregroundStyle(Theme.textTertiary)
                    .padding(.bottom, 8)
            }
        }
        .background(Theme.background)
        .task { await model.refreshGraph() }
    }

    private var header: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text("WORKSPACE TOPOLOGY")
                    .font(.caption.weight(.semibold))
                    .tracking(0.9)
                    .foregroundStyle(Theme.textPrimary)
                Text("See the shape of your system.")
                    .font(.title2.weight(.medium))
                    .foregroundStyle(Theme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                Text("Explore code and project relationships")
                    .font(.subheadline)
                    .foregroundStyle(Theme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            Button { Task { await model.refreshGraph() } } label: {
                Image(systemName: "arrow.clockwise")
                    .font(.body.weight(.semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .frame(width: 44, height: 44)
                    .background(Theme.textPrimary.opacity(0.18), in: Circle())
            }
            .accessibilityLabel("Refresh graph")
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 14)
        .background(
            LinearGradient(
                colors: [Theme.graphViolet, Theme.graphMagenta],
                startPoint: .topLeading,
                endPoint: .bottomTrailing
            ),
            in: RoundedRectangle(cornerRadius: Theme.Radius.large)
        )
        .padding(.horizontal, 16)
        .padding(.top, 16)
    }

    private var filters: some View {
        VStack(spacing: 8) {
            HStack(spacing: 8) {
                Picker("Graph", selection: Binding(
                    get: { model.selectedGraphName },
                    set: { name in Task { await model.refreshGraph(name: name) } }
                )) {
                    ForEach(AppModel.graphNames, id: \.self) { Text($0).tag($0) }
                }
                .pickerStyle(.menu)
                .tint(Theme.accent)
                Menu {
                    ForEach(communities, id: \.self) { name in Button(name) { community = name } }
                } label: {
                    Label(community == "All" ? "Community" : community, systemImage: "circle.grid.2x2")
                        .font(.caption.weight(.medium))
                        .foregroundStyle(Theme.textSecondary)
                        .lineLimit(1)
                }
            }
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass").foregroundStyle(Theme.textTertiary)
                TextField("Find a node or file", text: $query)
                    .font(.subheadline).foregroundStyle(Theme.textPrimary).tint(Theme.accent)
                    .textInputAutocapitalization(.never).autocorrectionDisabled()
                Text("\(filteredNodes.count)").font(Theme.mono(10)).foregroundStyle(Theme.textTertiary)
            }
            .padding(10)
            .background(Theme.surface)
            .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small))
        }
        .padding(.horizontal, 16)
    }

    private func communityName(_ node: CloudGraphNode) -> String {
        node.community
    }
}

struct GraphNodeDetailCard: View {
    let node: CloudGraphNode
    let close: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text(node.label).font(.subheadline.weight(.semibold)).foregroundStyle(Theme.textPrimary)
                Text(node.file ?? "No file path").font(Theme.mono(10)).foregroundStyle(Theme.textTertiary).lineLimit(2)
                Text("Community \(node.community.isEmpty ? "unassigned" : node.community) · degree \(node.degree)")
                    .font(.caption).foregroundStyle(Theme.cyan)
            }
            Spacer()
            Button(action: close) {
                Image(systemName: "xmark.circle.fill").foregroundStyle(Theme.textTertiary).frame(width: 36, height: 36)
            }
            .accessibilityLabel("Close node details")
        }
        .padding(12)
        .background(Theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium))
        .overlay { RoundedRectangle(cornerRadius: Theme.Radius.medium).stroke(Theme.accent.opacity(0.35), lineWidth: 1) }
    }
}
