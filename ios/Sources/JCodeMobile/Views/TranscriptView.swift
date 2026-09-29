import JCodeKit
import SwiftUI
import UIKit

/// Scrolling transcript with pinned-to-bottom auto-follow.
struct TranscriptView: View {
    let entries: [TranscriptEntry]
    let isReasoning: Bool
    var isProcessing = false
    var turnStartedAt: Date? = nil
    var lastTurnDurationSeconds: Int? = nil
    var keyboardVisible = false
    var onSuggestion: ((String) -> Void)? = nil

    @State private var isPinnedToBottom = true

    private static let pinThreshold: CGFloat = 56
    private var turns: [TranscriptTurn] { TranscriptTurnGrouper.group(entries) }

    private var lastAnswerText: String? {
        guard let turn = turns.last else { return nil }
        let nonEmpty = turn.assistantEntries.filter { !$0.entry.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
        return nonEmpty.reversed().first(where: { !$0.afterSilentGate })?.entry.text ?? nonEmpty.last?.entry.text
    }

    var body: some View {
        Group {
            if entries.isEmpty && !isReasoning {
                EmptyTranscript(onSuggestion: onSuggestion)
                    .background(Color.clear.contentShape(Rectangle()).onTapGesture(perform: dismissKeyboard))
            } else {
                GeometryReader { viewport in
                    scroller(viewportHeight: viewport.size.height)
                }
            }
        }
    }

    private func scroller(viewportHeight: CGFloat) -> some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 16) {
                    ForEach(Array(turns.enumerated()), id: \.element.id) { index, turn in
                        TranscriptTurnView(
                            turn: turn,
                            isLastTurn: index == turns.count - 1,
                            isProcessing: isProcessing,
                            turnStartedAt: turnStartedAt,
                            lastTurnDurationSeconds: lastTurnDurationSeconds
                        )
                        .id(turn.id)
                    }
                    if isReasoning && turns.isEmpty {
                        thinkingRow
                    }
                    Color.clear.frame(height: 1).id("bottom")
                }
                .frame(maxWidth: .infinity, alignment: .topLeading)
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .frame(minHeight: viewportHeight, alignment: .topLeading)
                .background {
                    Color.clear
                        .contentShape(Rectangle())
                        .onTapGesture(perform: dismissKeyboard)
                }
                .background(
                    GeometryReader { content in
                        Color.clear.preference(
                            key: BottomDistanceKey.self,
                            value: content.frame(in: .named("transcript")).maxY - viewportHeight
                        )
                    }
                )
            }
            .coordinateSpace(name: "transcript")
            .scrollDismissesKeyboard(.interactively)
            .accessibilityIdentifier("transcript_scroll")
            .onPreferenceChange(BottomDistanceKey.self) { distance in
                MainActor.assumeIsolated {
                    let pinned = distance < Self.pinThreshold
                    if pinned != isPinnedToBottom { isPinnedToBottom = pinned }
                }
            }
            .onChange(of: lastAnswerText) {
                guard isPinnedToBottom else { return }
                proxy.scrollTo("bottom", anchor: .bottom)
            }
            .onChange(of: turns.count) {
                let lastUserIsNewestEntry = turns.last?.userEntry?.id == entries.last?.id
                if isPinnedToBottom || lastUserIsNewestEntry {
                    proxy.scrollTo("bottom", anchor: .bottom)
                }
            }
            .onChange(of: keyboardVisible) {
                guard keyboardVisible else { return }
                proxy.scrollTo("bottom", anchor: .bottom)
            }
            .overlay(alignment: .bottomTrailing) {
                if !isPinnedToBottom {
                    ScrollToBottomButton {
                        withAnimation(.easeOut(duration: 0.15)) {
                            proxy.scrollTo("bottom", anchor: .bottom)
                        }
                    }
                    .padding(.trailing, 16)
                    .padding(.bottom, 8)
                }
            }
        }
    }

    private func dismissKeyboard() {
        guard keyboardVisible else { return }
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
    }

    private var thinkingRow: some View {
        HStack(spacing: 8) {
            ProgressView().controlSize(.small).tint(Theme.mint)
            Text("thinking").font(Theme.mono(12)).foregroundStyle(Theme.textSecondary)
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(Theme.surface)
        .clipShape(Capsule())
        .overlay(Capsule().stroke(Theme.border, lineWidth: 1))
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Thinking")
    }
}

private struct TranscriptTurnView: View {
    let turn: TranscriptTurn
    let isLastTurn: Bool
    let isProcessing: Bool
    let turnStartedAt: Date?
    let lastTurnDurationSeconds: Int?
    @State private var activityOpen = false

    private var isWorking: Bool {
        turn.assistantEntries.contains(where: { $0.entry.isStreaming })
            || (isProcessing && isLastTurn && turn.userEntry?.isQueued != true)
    }

    private var answerItem: TranscriptTurn.AssistantItem? {
        let nonEmpty = turn.assistantEntries.filter {
            !$0.entry.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        }
        return nonEmpty.reversed().first(where: { !$0.afterSilentGate }) ?? nonEmpty.last
    }

    private var answer: String { answerItem?.entry.text.trimmingCharacters(in: .whitespacesAndNewlines) ?? "" }

    private var hasAssistantActivity: Bool {
        turn.assistantEntries.contains {
            !$0.entry.text.isEmpty || !$0.entry.reasoning.isEmpty || !$0.entry.toolCalls.isEmpty
        }
    }

    private var hasActivity: Bool {
        turn.userEntry != nil || isWorking || hasAssistantActivity || !turn.machineItems.isEmpty
    }

    private var durationSeconds: Int? {
        guard !isWorking else { return nil }
        if isLastTurn, let lastTurnDurationSeconds { return lastTurnDurationSeconds }
        return turn.timestampDurationSeconds
    }

    var body: some View {
        if turn.userEntry == nil && !hasActivity {
            EmptyView()
        } else {
            VStack(alignment: .leading, spacing: 9) {
                if let userEntry = turn.userEntry {
                    userBubble(userEntry)
                }
                if hasActivity {
                    VStack(alignment: .leading, spacing: 8) {
                        activityToggle
                        if activityOpen && (hasAssistantActivity || !turn.machineItems.isEmpty) {
                            activityDrawer
                        }
                    }
                }
                if !isWorking && !answer.isEmpty {
                    MarkdownText(answer)
                        .copyContextMenu(answer)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private func userBubble(_ entry: TranscriptEntry) -> some View {
        HStack {
            Spacer(minLength: 40)
            VStack(alignment: .trailing, spacing: 5) {
                HStack(spacing: 5) {
                    Text("you")
                    if let timestamp = entry.timestamp {
                        Text("·")
                        Text(timestamp.formatted(
                            .dateTime
                                .hour(.twoDigits(amPM: .omitted))
                                .minute(.twoDigits)
                                .locale(Locale(identifier: "en_GB"))
                        ))
                    }
                    if entry.isQueued {
                        Label("queued", systemImage: "clock")
                            .accessibilityLabel("Queued interrupt")
                    }
                }
                .font(Theme.mono(10.5))
                .foregroundStyle(Theme.textTertiary)
                .padding(.trailing, 4)

                Text(entry.text)
                    .font(.body)
                    .foregroundStyle(Theme.textPrimary)
                    .multilineTextAlignment(.leading)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)
                    .background(Theme.userBubble)
                    .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.bubble, style: .continuous))
                    .overlay {
                        RoundedRectangle(cornerRadius: Theme.Radius.bubble, style: .continuous)
                            .stroke(Theme.mint.opacity(0.22), lineWidth: 1)
                    }
                    .textSelection(.enabled)
                    .copyContextMenu(entry.text)
            }
        }
    }

    private var activityToggle: some View {
        Button {
            withAnimation(.easeInOut(duration: 0.15)) { activityOpen.toggle() }
        } label: {
            HStack(spacing: 6) {
                Image(systemName: "chevron.right")
                    .font(.system(size: 9, weight: .semibold))
                    .foregroundStyle(Theme.textTertiary)
                    .rotationEffect(.degrees(activityOpen ? 90 : 0))
                if isWorking {
                    WorkingIndicator(startedAt: turnStartedAt)
                } else if let durationSeconds {
                    Text("Worked for \(TranscriptTurnGrouper.formatDuration(seconds: durationSeconds))")
                        .monospacedDigit()
                        .foregroundStyle(Theme.textSecondary)
                } else {
                    Text("Turn activity").foregroundStyle(Theme.textTertiary)
                }
            }
            .font(Theme.mono(11, weight: .medium))
            .padding(.horizontal, 9)
            .padding(.vertical, 6)
            .background(isWorking ? Theme.mint.opacity(0.06) : durationSeconds == nil ? .clear : Color.white.opacity(0.025))
            .clipShape(Capsule())
            .overlay {
                Capsule().stroke(
                    isWorking ? Theme.mint.opacity(0.25) : durationSeconds == nil ? Theme.border.opacity(0.5) : Color.white.opacity(0.08),
                    lineWidth: 1
                )
            }
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(isWorking ? "Working" : durationSeconds.map { "Worked for \(TranscriptTurnGrouper.formatDuration(seconds: $0))" } ?? "Turn activity")
        .accessibilityValue(activityOpen ? "Expanded" : "Collapsed")
        .accessibilityHint(activityOpen ? "Collapses turn activity" : "Expands turn activity")
    }

    private var activityDrawer: some View {
        VStack(alignment: .leading, spacing: 7) {
            ForEach(turn.machineItems) { item in
                ActivityDetailPill(
                    label: item.label,
                    detail: item.detail,
                    preview: TranscriptMachineClassifier.summarize(item.detail).preview
                )
            }
            ForEach(turn.assistantEntries.filter {
                !$0.entry.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && $0.id != answerItem?.id
            }) { item in
                ActivityDetailPill(label: "assistant note", detail: item.entry.text, preview: firstLine(item.entry.text))
            }
            ForEach(turn.assistantEntries) { item in
                if !item.entry.reasoning.isEmpty {
                    ThoughtPill(text: item.entry.reasoning, streaming: item.entry.isStreaming)
                }
                ForEach(item.entry.toolCalls) { call in
                    ToolCallCard(call: call, compact: true)
                }
            }
        }
        .padding(.leading, 15)
        .frame(maxWidth: .infinity, alignment: .leading)
        .transition(.opacity.combined(with: .move(edge: .top)))
    }

    private func firstLine(_ text: String) -> String {
        text.split(separator: "\n", omittingEmptySubsequences: true).first.map(String.init) ?? text
    }
}

private struct ActivityDetailPill: View {
    let label: String
    let detail: String
    let preview: String
    @State private var expanded = false

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            Button {
                withAnimation(.easeInOut(duration: 0.15)) { expanded.toggle() }
            } label: {
                HStack(alignment: .top, spacing: 6) {
                    Image(systemName: "chevron.right")
                        .font(.system(size: 8, weight: .semibold))
                        .foregroundStyle(Theme.textTertiary)
                        .padding(.top, 3)
                        .rotationEffect(.degrees(expanded ? 90 : 0))
                    Text(label)
                        .font(Theme.mono(10.5, weight: .medium))
                        .foregroundStyle(Theme.textSecondary)
                    Text(preview)
                        .font(Theme.mono(10.5))
                        .foregroundStyle(Theme.textTertiary)
                        .lineLimit(expanded ? nil : 1)
                        .multilineTextAlignment(.leading)
                    Spacer(minLength: 0)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(label)
            .accessibilityValue(preview)
            .accessibilityHint(expanded ? "Collapses activity details" : "Expands activity details")
            if expanded {
                Text(detail)
                    .font(Theme.mono(10.5))
                    .foregroundStyle(Theme.textSecondary)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.leading, 14)
            }
        }
        .padding(.vertical, 4)
    }
}

private struct ThoughtPill: View {
    let text: String
    let streaming: Bool
    @State private var expanded = false

    private var preview: String { text.split(whereSeparator: \.isWhitespace).prefix(12).joined(separator: " ") }

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            Button {
                withAnimation(.easeInOut(duration: 0.15)) { expanded.toggle() }
            } label: {
                HStack(spacing: 6) {
                    Image(systemName: "chevron.right")
                        .font(.system(size: 8, weight: .semibold))
                        .foregroundStyle(Theme.textTertiary)
                        .rotationEffect(.degrees(expanded ? 90 : 0))
                    Image(systemName: "brain")
                        .font(.system(size: 10))
                        .foregroundStyle(Theme.textTertiary)
                    Text(streaming ? "Thinking…" : "Thought")
                        .font(Theme.mono(10.5, weight: .medium))
                        .foregroundStyle(Theme.textSecondary)
                    Text(preview)
                        .font(Theme.mono(10.5))
                        .foregroundStyle(Theme.textTertiary)
                        .lineLimit(expanded ? nil : 1)
                    Spacer(minLength: 0)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel(streaming ? "Thinking" : "Thought")
            .accessibilityValue(preview)
            if expanded {
                Text(text)
                    .font(Theme.mono(10.5))
                    .italic()
                    .foregroundStyle(Theme.textSecondary)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.leading, 28)
            }
        }
        .padding(.vertical, 4)
    }
}

private struct WorkingIndicator: View {
    let startedAt: Date?

    var body: some View {
        HStack(spacing: 6) {
            Text("Working").foregroundStyle(Theme.accent)
            if let startedAt {
                TimelineView(.periodic(from: .now, by: 1)) { context in
                    Text(TranscriptTurnGrouper.formatElapsed(as: context.date.timeIntervalSince(startedAt)))
                        .monospacedDigit()
                        .foregroundStyle(Theme.textTertiary)
                }
            }
            WorkingBubbles()
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(startedAt.map { "Working, \(TranscriptTurnGrouper.formatElapsed(as: Date().timeIntervalSince($0))) elapsed" } ?? "Working")
    }
}

private struct WorkingBubbles: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var animating = false

    var body: some View {
        HStack(spacing: 3) {
            ForEach(0..<3, id: \.self) { index in
                Circle()
                    .fill(Theme.mint)
                    .frame(width: 5, height: 5)
                    .shadow(color: Theme.mint.opacity(0.55), radius: 4)
                    .offset(y: !reduceMotion && animating ? -3 : 0)
                    .opacity(reduceMotion ? 0.8 : animating ? 1 : 0.55)
                    .animation(
                        reduceMotion ? nil : .easeInOut(duration: 0.525).repeatForever(autoreverses: true).delay(Double(index) * 0.14),
                        value: animating
                    )
            }
        }
        .onAppear { animating = true }
        .accessibilityHidden(true)
    }
}

private struct BottomDistanceKey: PreferenceKey {
    static let defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) { value = nextValue() }
}

private struct ScrollToBottomButton: View {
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
