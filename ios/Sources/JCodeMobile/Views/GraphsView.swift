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
        VStack(spacing: 16) {
            header
            controls
            GraphCanvasView(nodes: filteredNodes, links: model.currentGraph?.links ?? [], selectedNode: $selectedNode)
            if let selectedNode {
                GraphNodeDetailCard(node: selectedNode) { self.selectedNode = nil }
            }
            if let graph = model.currentGraph {
                Text("\(graph.totalNodes) nodes · \(graph.totalLinks) links\(graph.trimmed ? " · preview" : "")")
                    .font(Theme.mono(10))
                    .monospacedDigit()
                    .foregroundStyle(Theme.textTertiary)
            }
        }
        .padding(.horizontal, 16)
        .padding(.top, 16)
        .padding(.bottom, 8)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .background(Theme.background)
        .task { await model.refreshGraph() }
    }

    private var header: some View {
        GradientTile(tone: .violet) {
            VStack(alignment: .leading, spacing: 8) {
                HStack(alignment: .top, spacing: 12) {
                    Eyebrow("Workspace topology", color: Theme.textPrimary)
                    Spacer(minLength: 0)
                    Button { Task { await model.refreshGraph() } } label: {
                        Image(systemName: "arrow.clockwise")
                            .font(Theme.icon(16, weight: .semibold))
                            .foregroundStyle(Theme.textPrimary)
                            .frame(width: 44, height: 44)
                            .background(Theme.textPrimary.opacity(0.18), in: Circle())
                            .contentShape(Circle())
                    }
                    .buttonStyle(PressableButtonStyle())
                    .accessibilityLabel("Refresh graph")
                }
                Text("See the shape of your system.")
                    .modifier(Theme.tileTitle)
                    .foregroundStyle(Theme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
                    .accessibilityAddTraits(.isHeader)
                Text("Explore code and project relationships")
                    .font(Theme.sans(15))
                    .foregroundStyle(Theme.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var controls: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous)
        return VStack(spacing: 12) {
            projectPicker
            HStack(spacing: 8) {
                searchField
                communityMenu
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity)
        .background(Theme.surface, in: shape)
        .overlay { shape.stroke(Theme.border, lineWidth: 1) }
    }

    /// Segmented project track: `surfaceElevated` well, selected segment filled with `border` and white text.
    private var projectPicker: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 3) {
                ForEach(AppModel.graphNames, id: \.self) { name in
                    let isSelected = model.selectedGraphName == name
                    Button { Task { await model.refreshGraph(name: name) } } label: {
                        Text(name)
                            .font(Theme.sans(13, weight: isSelected ? .medium : .regular))
                            .foregroundStyle(isSelected ? Theme.textPrimary : Theme.textSecondary)
                            .lineLimit(1)
                            .padding(.horizontal, 12)
                            .frame(minHeight: 32)
                            .background(
                                isSelected ? Theme.border : Color.clear,
                                in: RoundedRectangle(cornerRadius: Theme.Radius.small, style: .continuous)
                            )
                            .frame(minHeight: 44)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityAddTraits(isSelected ? .isSelected : [])
                }
            }
            .padding(4)
            .background(
                Theme.surfaceElevated,
                in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
            )
        }
    }

    private var searchField: some View {
        HStack(spacing: 8) {
            Image(systemName: "magnifyingglass")
                .font(Theme.icon(14))
                .foregroundStyle(Theme.textTertiary)
                .accessibilityHidden(true)
            TextField("Find a node or file", text: $query)
                .font(Theme.sans(15))
                .foregroundStyle(Theme.textPrimary)
                .tint(Theme.accent)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
            Text("\(filteredNodes.count)")
                .font(Theme.mono(11))
                .monospacedDigit()
                .foregroundStyle(Theme.textTertiary)
        }
        .padding(.horizontal, 10)
        .frame(height: 40)
        .frame(maxWidth: .infinity)
        .background(
            Theme.surfaceElevated,
            in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
        )
    }

    /// Quiet menu button: transparent capsule with a 1px `border` stroke.
    private var communityMenu: some View {
        Menu {
            ForEach(communities, id: \.self) { name in Button(name) { community = name } }
        } label: {
            HStack(spacing: 6) {
                Text(community == "All" ? "All communities" : community)
                    .lineLimit(1)
                Image(systemName: "chevron.down")
                    .font(Theme.icon(10, weight: .semibold))
                    .accessibilityHidden(true)
            }
            .font(Theme.sans(13))
            .foregroundStyle(Theme.textSecondary)
            .padding(.horizontal, 12)
            .frame(height: 40)
            .overlay { Capsule().stroke(Theme.border, lineWidth: 1) }
            .contentShape(Capsule())
        }
        .accessibilityLabel("Community filter")
        .accessibilityValue(community)
    }

    private func communityName(_ node: CloudGraphNode) -> String {
        node.community
    }
}

/// Selected-node card: `surface`, 1px accent border, `Radius.medium`, card title plus a 13pt muted meta line.
struct GraphNodeDetailCard: View {
    let node: CloudGraphNode
    let close: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 6) {
                Text(node.label)
                    .modifier(Theme.cardTitle)
                    .foregroundStyle(Theme.textPrimary)
                    .lineLimit(1)
                Text("Community \(node.community.isEmpty ? "unassigned" : node.community) · \(node.degree) links · \(node.file ?? "No file path")")
                    .font(Theme.sans(13))
                    .foregroundStyle(Theme.textSecondary)
                    .lineLimit(2)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            DismissButton(label: "Close node details", hint: "Hides the selected node details", action: close)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            Theme.surface,
            in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
        )
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                .stroke(Theme.accent, lineWidth: 1)
        }
    }
}
