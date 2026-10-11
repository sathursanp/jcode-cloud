import JCodeKit
import SwiftUI

/// Renders an assistant message as Claude-style blocks: headings, lists, quotes, rules,
/// tables and fenced code. The block structure comes from `MarkdownBlocks.parse`; inline
/// emphasis, code spans and links are styled per text run. A fenced ```plan block renders as a plan card.
struct MarkdownText: View {
    let text: String

    init(_ text: String) {
        self.text = text
    }

    var body: some View {
        MarkdownBlockList(blocks: MarkdownBlocks.parse(text))
    }
}

/// Inline markdown (bold, italic, `code`, links) with whitespace and soft breaks preserved.
func markdownInline(_ string: String) -> AttributedString {
    var result = (try? AttributedString(
        markdown: string,
        options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace)
    )) ?? AttributedString(string)
    let codeRanges = result.runs.compactMap { run in
        run.inlinePresentationIntent?.contains(.code) == true ? run.range : nil
    }
    for range in codeRanges {
        result[range].font = Theme.mono(13)
        result[range].backgroundColor = Theme.surfaceElevated
    }
    return result
}

/// One inline-styled, selectable text run.
struct InlineText: View {
    let text: String
    var font: Font = .subheadline
    var color: Color = Theme.textPrimary

    init(_ text: String, font: Font = .subheadline, color: Color = Theme.textPrimary) {
        self.text = text
        self.font = font
        self.color = color
    }

    var body: some View {
        Text(markdownInline(text))
            .font(font)
            .foregroundStyle(color)
            .tint(Theme.accent)
            .fixedSize(horizontal: false, vertical: true)
            .textSelection(.enabled)
    }
}

/// Fenced code block: surfaceElevated card, 1px border, `Radius.medium`. Head row is 34pt with a
/// lowercase language label and a Copy action; body is mono 12 and scrolls horizontally.
struct CodeBlock: View {
    let code: String
    let language: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack(spacing: 8) {
                Text((language?.isEmpty == false ? language! : "code").lowercased())
                    .font(Theme.sans(10, weight: .medium))
                    .foregroundStyle(Theme.textSecondary)
                Spacer(minLength: 0)
                Button {
                    UIPasteboard.general.string = code
                } label: {
                    Text("copy")
                        .font(Theme.sans(10, weight: .medium))
                        .foregroundStyle(Theme.textSecondary)
                        .frame(width: 44, height: 34)
                        .contentShape(Rectangle())
                }
                .buttonStyle(PressableButtonStyle(scale: 0.9))
                .accessibilityLabel("Copy code")
            }
            .padding(.leading, 12)
            .padding(.trailing, 0)
            .frame(minHeight: 34)
            Hairline()
            ScrollView(.horizontal, showsIndicators: false) {
                Text(code)
                    .font(Theme.mono(12))
                    .foregroundStyle(Theme.textPrimary)
                    .padding(.vertical, 12)
                    .padding(.horizontal, 12)
                    .textSelection(.enabled)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surfaceElevated)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                .stroke(Theme.border, lineWidth: 1)
        )
    }
}

struct PlanCardView: View {
    let content: String

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 8) {
                Text("⛭")
                    .font(Theme.icon(17, weight: .semibold))
                    .foregroundStyle(Theme.accent)
                Eyebrow("Plan", color: Theme.accent)
                Text("PLAN-ONLY")
                    .font(Theme.mono(9, weight: .bold))
                    .foregroundStyle(Theme.accent)
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(Theme.accentTint)
                    .clipShape(Capsule())
                Spacer()
                Button {
                    UIPasteboard.general.string = content
                } label: {
                    Label("Copy", systemImage: "doc.on.doc")
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(Theme.textSecondary)
                }
                .buttonStyle(.plain)
                .accessibilityHint("Copies the full plan to the clipboard")
            }
            MarkdownBlockList(blocks: MarkdownBlocks.parse(content))
        }
        .padding(14)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                .stroke(Theme.accent.opacity(0.7), lineWidth: 1)
        }
    }
}
