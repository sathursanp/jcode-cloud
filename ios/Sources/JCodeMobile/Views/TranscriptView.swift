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
                    // Bottom sentinel: appear/disappear tracks whether the bottom of the transcript is on screen.
                    Color.clear
                        .frame(height: Self.pinThreshold)
                        .id("bottom")
                        .onAppear {
                            if !isPinnedToBottom { isPinnedToBottom = true }
                        }
                        .onDisappear {
                            if isPinnedToBottom { isPinnedToBottom = false }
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
            .defaultScrollAnchor(.bottom)
            .accessibilityIdentifier("transcript_scroll")
            .onAppear { jumpToBottom(proxy) }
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
                jumpToBottom(proxy)
            }
            .onChange(of: entries.first?.id) {
                jumpToBottom(proxy)
            }
            .overlay(alignment: .bottom) {
                if !isPinnedToBottom && !keyboardVisible && !hidesScrollToBottom {
                    ScrollToBottomButton {
                        jumpToBottom(proxy)
                    }
                    .padding(.bottom, 8)
                }
            }
        }
    }

    /// Unanimated jump: the first call stops momentum and lays out the lazy rows, the second lands on the real bottom once heights are known.
    private func jumpToBottom(_ proxy: ScrollViewProxy) {
        proxy.scrollTo("bottom", anchor: .bottom)
        Task { @MainActor in proxy.scrollTo("bottom", anchor: .bottom) }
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
