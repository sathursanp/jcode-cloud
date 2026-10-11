import JCodeKit
import SwiftUI

/// Machine or assistant-note row in the turn drawer: activity pill with a mono preview.
struct ActivityDetailPill: View {
    let label: String
    let detail: String
    let preview: String
    @State private var expanded = false

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Button {
                withAnimation(.easeInOut(duration: 0.15)) { expanded.toggle() }
            } label: {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Image(systemName: "chevron.right")
                        .font(Theme.icon(8, weight: .semibold))
                        .foregroundStyle(Theme.textTertiary)
                        .rotationEffect(.degrees(expanded ? 90 : 0))
                    Text(label)
                        .font(Theme.sans(11))
                        .foregroundStyle(Theme.textPrimary)
                    Text(preview)
                        .font(Theme.mono(10))
                        .foregroundStyle(Theme.textSecondary)
                        .lineLimit(expanded ? nil : 1)
                        .multilineTextAlignment(.leading)
                    Spacer(minLength: 0)
                }
                .modifier(ActivityPillChrome())
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(label)
            .accessibilityValue(preview)
            .accessibilityHint(expanded ? "Collapses activity details" : "Expands activity details")
            if expanded {
                Text(detail)
                    .font(Theme.mono(10))
                    .foregroundStyle(Theme.textSecondary)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.leading, 14)
            }
        }
    }
}

/// Reasoning row in the turn drawer, styled as an activity pill.
struct ThoughtPill: View {
    let text: String
    let streaming: Bool
    @State private var expanded = false

    private var preview: String { text.split(whereSeparator: \.isWhitespace).prefix(12).joined(separator: " ") }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Button {
                withAnimation(.easeInOut(duration: 0.15)) { expanded.toggle() }
            } label: {
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Image(systemName: "chevron.right")
                        .font(Theme.icon(8, weight: .semibold))
                        .foregroundStyle(Theme.textTertiary)
                        .rotationEffect(.degrees(expanded ? 90 : 0))
                    Image(systemName: "brain")
                        .font(Theme.icon(10))
                        .foregroundStyle(Theme.textTertiary)
                    Text(streaming ? "Thinking…" : "Thought")
                        .font(Theme.sans(11))
                        .foregroundStyle(Theme.textPrimary)
                    Text(preview)
                        .font(Theme.mono(10))
                        .foregroundStyle(Theme.textSecondary)
                        .lineLimit(expanded ? nil : 1)
                    Spacer(minLength: 0)
                }
                .modifier(ActivityPillChrome())
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(streaming ? "Thinking" : "Thought")
            .accessibilityValue(preview)
            if expanded {
                Text(text)
                    .font(Theme.mono(10))
                    .italic()
                    .foregroundStyle(Theme.textSecondary)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.leading, 24)
            }
        }
    }
}

/// "Working · m:ss" with three pulsing dots while a turn runs. Accessibility label carries the elapsed time.
struct WorkingIndicator: View {
    let startedAt: Date?

    var body: some View {
        HStack(spacing: 6) {
            if let startedAt {
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    Text("Working · \(TranscriptTurnGrouper.formatElapsed(as: context.date.timeIntervalSince(startedAt)))")
                        .monospacedDigit()
                }
            } else {
                Text("Working")
            }
            WorkingBubbles()
        }
        .foregroundStyle(Theme.textSecondary)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(startedAt.map { "Working, \(TranscriptTurnGrouper.formatElapsed(as: Date().timeIntervalSince($0))) elapsed" } ?? "Working")
    }
}

/// Three 4pt accent dots, 1.6s cycle, staggered 0.2s. Static under Reduce Motion.
private struct WorkingBubbles: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var animating = false

    var body: some View {
        HStack(spacing: 3) {
            ForEach(0..<3, id: \.self) { index in
                Circle()
                    .fill(Theme.accent)
                    .frame(width: 4, height: 4)
                    .opacity(reduceMotion || animating ? 1 : 0.25)
                    .animation(
                        reduceMotion ? nil : .easeInOut(duration: 0.8).repeatForever(autoreverses: true).delay(Double(index) * 0.2),
                        value: animating
                    )
            }
        }
        .onAppear { animating = true }
        .accessibilityHidden(true)
    }
}

struct ScrollToBottomButton: View {
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: "arrow.down")
                .font(.subheadline.weight(.bold))
                .foregroundStyle(Theme.textPrimary)
                .frame(width: 38, height: 38)
                .background(Theme.surfaceElevated)
                .clipShape(Circle())
                .overlay(Circle().stroke(Theme.borderStrong, lineWidth: 1))
                .shadow(color: .black.opacity(0.35), radius: 8, y: 3)
                .frame(width: 44, height: 44)
                .contentShape(Circle())
        }
        .buttonStyle(PressableButtonStyle())
        .accessibilityLabel("Scroll to bottom")
        .accessibilityHint("Jumps to the latest message")
        .transition(.scale(scale: 0.8).combined(with: .opacity))
    }
}
