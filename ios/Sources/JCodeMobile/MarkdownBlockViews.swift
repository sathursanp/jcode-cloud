import JCodeKit
import SwiftUI

/// A stack of markdown blocks with 12pt between them.
struct MarkdownBlockList: View {
    let blocks: [MarkdownBlock]

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            ForEach(Array(blocks.enumerated()), id: \.offset) { _, block in
                MarkdownBlockView(block: block)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct MarkdownBlockView: View {
    let block: MarkdownBlock

    var body: some View {
        switch block {
        case .heading(let level, let text):
            InlineText(text, font: headingFont(level))
                .padding(.top, 4)
        case .paragraph(let text):
            InlineText(text)
        case .list(_, let items):
            MarkdownListView(items: items)
        case .quote(let text):
            MarkdownQuoteView(text: text)
        case .rule:
            Hairline()
        case .table(let header, let rows):
            MarkdownTableView(header: header, rows: rows)
        case .code(let code, let language):
            if language?.lowercased() == "plan" {
                PlanCardView(content: code)
            } else {
                CodeBlock(code: code, language: language)
            }
        }
    }

    private func headingFont(_ level: Int) -> Font {
        switch level {
        case 1: Theme.sans(20, weight: .semibold)
        case 2: Theme.sans(17, weight: .semibold)
        default: Theme.sans(15, weight: .semibold)
        }
    }
}

/// Hanging-indent list. Markers sit in an 18pt column; nested levels indent 18pt.
struct MarkdownListView: View {
    static let markerColumn: CGFloat = 18
    let items: [MarkdownListItem]

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                MarkdownListRow(item: item)
            }
        }
    }
}

struct MarkdownListRow: View {
    let item: MarkdownListItem

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline, spacing: 0) {
                marker
                    .frame(minWidth: MarkdownListView.markerColumn, alignment: .leading)
                    .fixedSize()
                InlineText(item.text)
            }
            if !item.children.isEmpty {
                MarkdownListView(items: item.children)
                    .padding(.leading, MarkdownListView.markerColumn)
            }
        }
    }

    @ViewBuilder
    private var marker: some View {
        if let checked = item.checked {
            Image(systemName: checked ? "checkmark.square.fill" : "square")
                .font(Theme.icon(15))
                .foregroundStyle(Theme.accent)
        } else if let number = item.number {
            Text("\(number).")
                .font(Theme.mono(15))
                .foregroundStyle(Theme.textSecondary)
        } else {
            Text("•")
                .font(.subheadline)
                .foregroundStyle(Theme.textSecondary)
        }
    }
}

/// Blockquote: 2pt border bar, 10pt gap, secondary text.
struct MarkdownQuoteView: View {
    let text: String

    var body: some View {
        HStack(alignment: .top, spacing: 10) {
            Rectangle()
                .fill(Theme.border)
                .frame(width: 2)
                .frame(maxHeight: .infinity)
            InlineText(text, color: Theme.textSecondary)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// GitHub-style table: horizontal scroll, 1px Theme.border grid, header on surfaceElevated.
struct MarkdownTableView: View {
    let header: [String]
    let rows: [[String]]

    var body: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            Grid(alignment: .topLeading, horizontalSpacing: 0, verticalSpacing: 0) {
                GridRow {
                    ForEach(Array(header.enumerated()), id: \.offset) { _, text in
                        cell(text, isHeader: true)
                    }
                }
                ForEach(Array(rows.enumerated()), id: \.offset) { _, row in
                    GridRow {
                        ForEach(Array(row.enumerated()), id: \.offset) { _, text in
                            cell(text, isHeader: false)
                        }
                    }
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                .stroke(Theme.border, lineWidth: 1)
        }
    }

    private func cell(_ text: String, isHeader: Bool) -> some View {
        InlineText(text, font: Theme.sans(13, weight: isHeader ? .semibold : .regular))
            .padding(.vertical, 8)
            .padding(.horizontal, 10)
            .frame(maxWidth: 240, alignment: .leading)
            .frame(maxHeight: .infinity, alignment: .topLeading)
            .background(isHeader ? Theme.surfaceElevated : Color.clear)
            .overlay(alignment: .bottom) { Rectangle().fill(Theme.border).frame(height: 1) }
            .overlay(alignment: .trailing) { Rectangle().fill(Theme.border).frame(width: 1) }
    }
}

private let previewReply = """
# Release notes
Summary with **bold**, *italic* and `inline code`.
A second line that stays in the same paragraph.

## Changes
- Faster sync
  - Nested detail
- [x] Shipped task
- [ ] Open task

1. First step
2. Second step

> Quoted remark
> across two lines

---

| Area | Status |
| --- | --- |
| Chat | done |
| Brain | in progress |

```swift
let answer = 42
```

```plan
1. Read the brief
2. [ ] Write tests
```
"""

#Preview("Markdown blocks") {
    ScrollView {
        MarkdownText(previewReply)
            .padding(16)
    }
    .background(Theme.background)
}
