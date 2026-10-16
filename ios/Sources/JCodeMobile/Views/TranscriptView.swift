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
    var bottomInset: CGFloat = 0
    /// Set while the composer shows slash suggestions, so the scroll-to-bottom button steps aside.
    var hidesScrollToBottom = false

    @State private var isPinnedToBottom = true
    @State private var position = ScrollPosition(edge: .bottom)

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
                EmptyTranscript(onSuggestion: onSuggestion, bottomInset: bottomInset)
                    .background(Color.clear.contentShape(Rectangle()).onTapGesture(perform: dismissKeyboard))
            } else {
                GeometryReader { viewport in
                    scroller(viewportHeight: viewport.size.height)
                }
            }
        }
    }

    private func scroller(viewportHeight: CGFloat) -> some View {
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
        }
        .scrollDismissesKeyboard(.interactively)
        .scrollPosition($position)
        .accessibilityIdentifier("transcript_scroll")
        .onScrollGeometryChange(for: Bool.self) { geometry in
            geometry.visibleRect.maxY >= geometry.contentSize.height - Self.pinThreshold
        } action: { _, pinned in
            if pinned != isPinnedToBottom { isPinnedToBottom = pinned }
        }
        .onAppear { jumpToBottom() }
        .onChange(of: lastAnswerText) {
            guard isPinnedToBottom else { return }
            jumpToBottom()
        }
        .onChange(of: turns.count) {
            let lastUserIsNewestEntry = turns.last?.userEntry?.id == entries.last?.id
            if isPinnedToBottom || lastUserIsNewestEntry {
                jumpToBottom()
            }
        }
        .onChange(of: keyboardVisible) {
            guard keyboardVisible else { return }
            jumpToBottom()
        }
        .onChange(of: entries.first?.id) {
            jumpToBottom()
        }
        .overlay(alignment: .bottom) {
            if !isPinnedToBottom && !keyboardVisible && !hidesScrollToBottom {
                ScrollToBottomButton {
                    jumpToBottom(animated: true)
                }
                .padding(.bottom, 8)
            }
        }
    }

    /// Scrolls to the content's bottom edge. Edge scrolling uses the real content size, so unlike scrolling to a
    /// lazy row it cannot land past the end; a new call during momentum or a running jump takes over.
    private func jumpToBottom(animated: Bool = false) {
        if animated {
            withAnimation(.easeOut(duration: 0.2)) { position.scrollTo(edge: .bottom) }
        } else {
            position.scrollTo(edge: .bottom)
        }
    }

    private func dismissKeyboard() {
        guard keyboardVisible else { return }
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
    }

    private var thinkingRow: some View {
        HStack(spacing: 8) {
            ProgressView().controlSize(.small).tint(Theme.accent)
            Text("thinking").font(Theme.sans(11)).foregroundStyle(Theme.textSecondary)
        }
        .modifier(ActivityPillChrome())
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Thinking")
    }
}
