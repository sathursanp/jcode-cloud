import SwiftUI

/// Lightweight markdown renderer for assistant messages.
///
/// Handles fenced code blocks as monospaced cards and renders everything else
/// through SwiftUI's native AttributedString markdown (bold, italics, inline
/// code, links). Deliberately not a full CommonMark implementation.
struct MarkdownText: View {
    let text: String

    init(_ text: String) {
        self.text = text
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(Array(segments.enumerated()), id: \.offset) { _, segment in
                switch segment {
                case .prose(let prose):
                    Text(attributed(prose))
                        .font(.subheadline)
                        .foregroundStyle(Theme.textPrimary)
                        .tint(Theme.accent)
                        .fixedSize(horizontal: false, vertical: true)
                        .textSelection(.enabled)
                case .code(let code, let language):
                    CodeBlock(code: code, language: language)
                case .plan(let content):
                    PlanCardView(content: content)
                }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private enum Segment {
        case prose(String)
        case code(String, language: String?)
        case plan(String)
    }

    private var segments: [Segment] {
        var result: [Segment] = []
        var prose: [String] = []
        var code: [String] = []
        var language: String?
        var inCode = false

        for line in text.split(separator: "\n", omittingEmptySubsequences: false) {
            if line.hasPrefix("```") {
                if inCode {
                    let contents = code.joined(separator: "\n")
                    if language?.lowercased() == "plan" {
                        result.append(.plan(contents))
                    } else {
                        result.append(.code(contents, language: language))
                    }
                    code = []
                    inCode = false
                } else {
                    let joined = prose.joined(separator: "\n")
                        .trimmingCharacters(in: .whitespacesAndNewlines)
                    if !joined.isEmpty {
                        result.append(.prose(joined))
                    }
                    prose = []
                    let name = String(line.dropFirst(3)).trimmingCharacters(in: .whitespaces)
                    language = name.isEmpty ? nil : name
                    inCode = true
                }
            } else if inCode {
                code.append(String(line))
            } else {
                prose.append(String(line))
            }
        }
        if inCode {
            let contents = code.joined(separator: "\n")
            if language?.lowercased() == "plan" {
                result.append(.plan(contents))
            } else {
                result.append(.code(contents, language: language))
            }
        } else {
            let joined = prose.joined(separator: "\n")
                .trimmingCharacters(in: .whitespacesAndNewlines)
            if !joined.isEmpty {
                result.append(.prose(joined))
            }
        }
        return result
    }

    private func attributed(_ string: String) -> AttributedString {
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
}

/// Fenced code block: surfaceElevated card, 1px border, `Radius.medium`. Head row is 34pt with a
/// lowercase language label and a Copy action; body is mono 12 and scrolls horizontally.
private struct CodeBlock: View {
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
                    .padding(.horizontal, 13)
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
                Text("Plan")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Theme.textPrimary)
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
            Text((try? AttributedString(markdown: content)) ?? AttributedString(content))
                .font(.subheadline)
                .foregroundStyle(Theme.textPrimary)
                .tint(Theme.accent)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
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
