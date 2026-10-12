import JCodeKit
import SwiftUI

/// One turn: user bubble, turn-activity toggle with its drawer, then the answer.
struct TranscriptTurnView: View {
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

    /// Images returned by this turn's tools, shown at the top of the opened activity drawer.
    private var toolImagePaths: [String] {
        turn.assistantEntries.flatMap { $0.entry.toolCalls.flatMap(\.imagePaths) }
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
            VStack(alignment: .leading, spacing: 10) {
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
            Spacer(minLength: 64)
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

                TranscriptImages(paths: entry.imagePaths, style: .thumbnail)
                if !entry.text.isEmpty || entry.imagePaths.isEmpty {
                    UserBubble(text: entry.text)
                        .copyContextMenu(entry.text)
                }
            }
        }
    }

    /// Transparent capsule when collapsed; surfaceElevated + borderSoft + textPrimary when expanded.
    /// Working shows "Working · m:ss" with three pulsing accent dots.
    private var activityToggle: some View {
        Button {
            withAnimation(.easeInOut(duration: 0.15)) { activityOpen.toggle() }
        } label: {
            HStack(spacing: 6) {
                Image(systemName: "chevron.right")
                    .font(Theme.icon(9, weight: .semibold))
                    .foregroundStyle(Theme.textTertiary)
                    .rotationEffect(.degrees(activityOpen ? 90 : 0))
                if isWorking {
                    WorkingIndicator(startedAt: turnStartedAt)
                } else if let durationSeconds {
                    Text("Worked for \(TranscriptTurnGrouper.formatDuration(seconds: durationSeconds))")
                        .monospacedDigit()
                } else {
                    Text("Turn activity").foregroundStyle(Theme.textTertiary)
                }
                if !toolImagePaths.isEmpty {
                    Text("· \(toolImagePaths.count) image\(toolImagePaths.count == 1 ? "" : "s")")
                        .foregroundStyle(Theme.accent)
                }
            }
            .font(Theme.sans(11))
            .foregroundStyle(activityOpen ? Theme.textPrimary : Theme.textSecondary)
            .padding(.horizontal, 12)
            .padding(.vertical, Theme.Metric.pillVertical)
            .frame(minHeight: 31)
            .background(activityOpen ? Theme.surfaceElevated : Color.clear, in: Capsule())
            .overlay { Capsule().stroke(activityOpen ? Theme.borderSoft : Color.clear, lineWidth: 1) }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(isWorking ? "Working" : durationSeconds.map { "Worked for \(TranscriptTurnGrouper.formatDuration(seconds: $0))" } ?? "Turn activity")
        .accessibilityValue(activityOpen ? "Expanded" : "Collapsed")
        .accessibilityHint(activityOpen ? "Collapses turn activity" : "Expands turn activity")
    }

    private var activityDrawer: some View {
        VStack(alignment: .leading, spacing: 8) {
            TranscriptImages(paths: toolImagePaths, style: .grid)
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
        .padding(.leading, 16)
        .frame(maxWidth: .infinity, alignment: .leading)
        .transition(.opacity.combined(with: .move(edge: .top)))
    }

    private func firstLine(_ text: String) -> String {
        text.split(separator: "\n", omittingEmptySubsequences: true).first.map(String.init) ?? text
    }
}
