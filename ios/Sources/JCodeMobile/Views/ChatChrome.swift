import JCodeKit
import SwiftUI
import UIKit

/// Chat header: back chevron (context menu: Dashboard, Brain, Graphs, Settings), eyebrow over the
/// session title (taps open the session details sheet), swarm count, and the context ring at the far right.
/// Style only; actions come from `ChatView`.
struct ChatHeader: View {
    let title: String
    let swarmAlive: Int
    let swarmEmpty: Bool
    let contextUsage: ContextUsage?
    let onBack: () -> Void
    let onNavigate: (AppTab) -> Void
    let onRename: () -> Void
    let onSwarm: () -> Void
    let onSettings: () -> Void
    let onUsage: () -> Void
    @Environment(\.compactEdgePads) private var edgePads

    var body: some View {
        HStack(spacing: 8) {
            Button(action: onBack) {
                Image(systemName: "chevron.left")
                    .font(Theme.icon(20, weight: .semibold))
                    .foregroundStyle(Theme.textSecondary)
                    .frame(width: 44, height: 44)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .padding(.leading, -10)
            .accessibilityIdentifier("chat_back_dashboard")
            .accessibilityLabel("Dashboard")
            .contextMenu {
                Button("Dashboard", systemImage: AppTab.dashboard.symbol) { onNavigate(.dashboard) }
                Button("Brain", systemImage: AppTab.brain.symbol) { onNavigate(.brain) }
                Button("Graphs", systemImage: AppTab.graphs.symbol) { onNavigate(.graphs) }
                Button("Settings", systemImage: "gearshape", action: onSettings)
            }
            Button(action: onRename) {
                VStack(alignment: .leading, spacing: 2) {
                    Eyebrow("Workspace / Live sessions")
                    Text(title)
                        .modifier(Theme.cardTitle)
                        .foregroundStyle(Theme.textPrimary)
                        .lineLimit(1)
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityHint("Shows session details")
            .accessibilityIdentifier("chat_title")
            Button(action: onSwarm) {
                HStack(spacing: 4) {
                    Image(systemName: "person.2")
                    Text("\(swarmAlive)")
                        .font(Theme.mono(11, weight: .medium))
                        .monospacedDigit()
                }
                .font(Theme.sans(13))
                .foregroundStyle(swarmEmpty ? Theme.textTertiary : Theme.accent)
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Swarm workers and todos")
            ContextRing(usage: contextUsage, action: onUsage)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 6)
        .padding(.top, edgePads.top)
        .background(alignment: .bottom) {
            ZStack(alignment: .bottom) {
                Theme.background
                Theme.chrome
                Rectangle().fill(Theme.borderSoft).frame(height: 1)
            }
            .ignoresSafeArea(edges: .top)
        }
    }
}

/// Model name without its provider prefix ("anthropic:haiku-5-5" -> "haiku-5-5").
func chatShortModelName(_ name: String) -> String {
    guard let separator = name.firstIndex(of: ":"), separator != name.startIndex else { return name }
    return String(name[name.index(after: separator)...])
}

/// User message: surfaceElevated, 1px border, radii 14/14/4/14 (tail bottom-right), 15pt text.
/// Callers add the copy menu and the width limit.
struct UserBubble: View {
    let text: String
    private static let tailRadius: CGFloat = 4

    var body: some View {
        let shape = UnevenRoundedRectangle(
            topLeadingRadius: Theme.Radius.bubble,
            bottomLeadingRadius: Theme.Radius.bubble,
            bottomTrailingRadius: Self.tailRadius,
            topTrailingRadius: Theme.Radius.bubble,
            style: .continuous
        )
        Text(text)
            .font(.subheadline)
            .foregroundStyle(Theme.textPrimary)
            .multilineTextAlignment(.leading)
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .background(Theme.surfaceElevated, in: shape)
            .overlay { shape.stroke(Theme.border, lineWidth: 1) }
            .textSelection(.enabled)
    }
}

/// Activity pill surface: surfaceElevated, 1px stroke, Radius.medium, min height 31, padding 5/9.
/// Callers that make it tappable add a 44pt hit area (`.frame(minHeight: 44).contentShape(Rectangle())`).
struct ActivityPillChrome: ViewModifier {
    var stroke: Color = Theme.borderSoft

    func body(content: Content) -> some View {
        content
            .padding(.vertical, Theme.Metric.pillVertical)
            .padding(.horizontal, Theme.Metric.pillHorizontal)
            .frame(minHeight: 31, alignment: .leading)
            .background(
                Theme.surfaceElevated,
                in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
            )
            .overlay {
                RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                    .stroke(stroke, lineWidth: 1)
            }
    }
}
