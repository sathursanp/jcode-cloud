import JCodeKit
import SwiftUI
import UIKit

/// Empty session: magenta GradientTile with eyebrow, title and one muted line; then quiet starter chips.
/// Chips stay as one-tap prompts that fill the composer. The whole area (outside the chips) dismisses the
/// keyboard, and the content scrolls above the lifted composer via `bottomInset`.
struct EmptyTranscript: View {
    var onSuggestion: ((String) -> Void)? = nil
    /// Composer overlap while the keyboard is up; the scroll content keeps clear of it.
    var bottomInset: CGFloat = 0

    private static let suggestions = [
        "What's the state of this repo?",
        "Run the tests",
        "Summarize recent changes",
    ]

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                GradientTile(tone: .magenta) {
                    VStack(alignment: .leading, spacing: 12) {
                        Eyebrow("Jcode / Workspace", color: Theme.textPrimary)
                        Text("Start a new thread.")
                            .modifier(Theme.tileTitle)
                            .foregroundStyle(Theme.textPrimary)
                        Text("Ready when you are")
                            .font(.subheadline)
                            .foregroundStyle(Theme.textPrimary.opacity(0.8))
                    }
                }
                if let onSuggestion {
                    VStack(alignment: .leading, spacing: 8) {
                        Eyebrow("Try")
                        ForEach(Self.suggestions, id: \.self) { suggestion in
                            Button(suggestion) {
                                onSuggestion(suggestion)
                            }
                            .buttonStyle(.quiet)
                            .accessibilityHint("Fills the composer with this prompt")
                        }
                    }
                }
            }
            .padding(.horizontal, 16)
            .padding(.top, 20)
            .frame(maxWidth: .infinity, alignment: .topLeading)
            .contentShape(Rectangle())
            .onTapGesture(perform: dismissKeyboard)
        }
        .contentMargins(.bottom, bottomInset + 24, for: .scrollContent)
        .scrollDismissesKeyboard(.interactively)
    }

    private func dismissKeyboard() {
        UIApplication.shared.sendAction(#selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil)
    }
}

/// One transcript entry: user bubble, assistant markdown, or system note.
struct EntryView: View {
    let entry: TranscriptEntry

    var body: some View {
        switch entry.role {
        case .user:
            HStack {
                Spacer(minLength: 64)
                VStack(alignment: .trailing, spacing: 5) {
                    UserBubble(text: entry.text)
                        .copyContextMenu(entry.text)
                    if entry.isQueued {
                        Label("queued", systemImage: "clock")
                            .font(Theme.mono(10.5))
                            .foregroundStyle(Theme.textTertiary)
                            .padding(.trailing, 4)
                            .accessibilityLabel("Queued")
                            .accessibilityHint("Delivers after the current response")
                    }
                }
            }
        case .assistant:
            VStack(alignment: .leading, spacing: 10) {
                if !entry.reasoning.isEmpty {
                    ReasoningDisclosure(text: entry.reasoning)
                }
                ForEach(entry.toolCalls) { call in
                    ToolCallCard(call: call)
                }
                if !entry.text.isEmpty {
                    MarkdownText(entry.text)
                        .copyContextMenu(entry.text)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        case .system:
            Text(entry.text)
                .font(Theme.mono(11))
                .foregroundStyle(Theme.textTertiary)
                .multilineTextAlignment(.center)
                .padding(.horizontal, 12)
                .padding(.vertical, 6)
                .background(Theme.surface.opacity(0.6))
                .clipShape(Capsule())
                .frame(maxWidth: .infinity, alignment: .center)
                .copyContextMenu(entry.text)
        }
    }
}

extension View {
    /// Long-press context menu offering to copy the given text.
    func copyContextMenu(_ text: String) -> some View {
        contextMenu {
            Button {
                UIPasteboard.general.string = text
            } label: {
                Label("Copy", systemImage: "doc.on.doc")
            }
        }
    }
}

/// Reasoning stream shown as a one-line summary that expands on tap.
///
/// Reasoning is ambient context, not primary content; a fixed 4-line block
/// of italic text taxed every assistant turn. Collapsed it costs one line.
struct ReasoningDisclosure: View {
    let text: String
    @State private var expanded = false

    var body: some View {
        Button {
            withAnimation(.easeInOut(duration: 0.15)) {
                expanded.toggle()
            }
        } label: {
            HStack(alignment: .top, spacing: 4) {
                Image(systemName: "brain")
                    .font(.caption2)
                    .foregroundStyle(Theme.textTertiary)
                    .padding(.top, 4)
                    .accessibilityHidden(true)
                Text(expanded ? text : firstLine)
                    .font(Theme.mono(12))
                    .italic()
                    .foregroundStyle(Theme.textTertiary)
                    .lineLimit(expanded ? nil : 1)
                    .multilineTextAlignment(.leading)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .copyContextMenu(text)
        .accessibilityLabel("Reasoning")
        .accessibilityValue(firstLine)
        .accessibilityHint(expanded ? "Collapses the reasoning" : "Expands the full reasoning")
    }

    private var firstLine: String {
        text.split(separator: "\n", omittingEmptySubsequences: true)
            .first.map(String.init) ?? text
    }
}
