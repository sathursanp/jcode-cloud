import Foundation

struct ListMarker {
    let indent: Int
    let number: Int?
    let content: String
}

struct BlockScanner {
    let lines: [String]
    var i = 0

    init(lines: [String]) {
        self.lines = lines
    }

    mutating func blocks() -> [MarkdownBlock] {
        var out: [MarkdownBlock] = []
        while i < lines.count {
            let line = lines[i]
            let t = MarkdownLine.trim(line)
            if t.isEmpty {
                i += 1
            } else if t.hasPrefix("```") {
                out.append(fence(indent: MarkdownLine.indentWidth(line), info: t))
            } else if let h = MarkdownLine.heading(t) {
                out.append(h)
                i += 1
            } else if MarkdownLine.isRule(t) {
                out.append(.rule)
                i += 1
            } else if t.hasPrefix(">") {
                out.append(.quote(quote()))
            } else if isTableStart(i) {
                out.append(table())
            } else if MarkdownLine.marker(line) != nil {
                out.append(list())
            } else {
                out.append(.paragraph(paragraph()))
            }
        }
        return out
    }

    // MARK: Fenced code

    private mutating func fence(indent: Int, info: String) -> MarkdownBlock {
        let language = MarkdownLine.trim(String(info.drop(while: { $0 == "`" })))
        i += 1
        var body: [String] = []
        while i < lines.count {
            let line = lines[i]
            i += 1
            let t = MarkdownLine.trim(line)
            if t.hasPrefix("```") && t.allSatisfy({ $0 == "`" }) { break }
            body.append(MarkdownLine.stripIndent(line, width: indent))
        }
        return .code(body.joined(separator: "\n"), language: language.isEmpty ? nil : language)
    }

    // MARK: Quotes, rules, headings

    private mutating func quote() -> String {
        var parts: [String] = []
        while i < lines.count {
            let t = MarkdownLine.trim(lines[i])
            guard t.hasPrefix(">") else { break }
            var body = t.dropFirst()
            if body.first == " " { body = body.dropFirst() }
            parts.append(String(body))
            i += 1
        }
        return MarkdownLine.trim(parts.joined(separator: "\n"))
    }

    // MARK: Tables

    private func isTableStart(_ index: Int) -> Bool {
        guard index + 1 < lines.count else { return false }
        let header = MarkdownLine.trim(lines[index])
        guard header.contains("|") else { return false }
        let separator = MarkdownLine.cells(lines[index + 1])
        guard separator.count == MarkdownLine.cells(header).count else { return false }
        return separator.allSatisfy { cell in
            cell.contains("-") && cell.allSatisfy { $0 == "-" || $0 == ":" }
        }
    }

    private mutating func table() -> MarkdownBlock {
        let header = MarkdownLine.cells(lines[i])
        i += 2
        var rows: [[String]] = []
        while i < lines.count {
            let t = MarkdownLine.trim(lines[i])
            guard !t.isEmpty, t.contains("|") else { break }
            let row = MarkdownLine.cells(t) + Array(repeating: "", count: header.count)
            rows.append(Array(row.prefix(header.count)))
            i += 1
        }
        return .table(header: header, rows: rows)
    }

    // MARK: Lists

    private mutating func list() -> MarkdownBlock {
        guard let first = MarkdownLine.marker(lines[i]) else { return .paragraph(paragraph()) }
        let items = listItems(indent: first.indent)
        return .list(ordered: first.number != nil, items: items)
    }

    /// Items at `indent`; deeper markers nest under the previous item, shallower ones end the list.
    private mutating func listItems(indent: Int) -> [MarkdownListItem] {
        var items: [MarkdownListItem] = []
        while i < lines.count, let m = MarkdownLine.marker(lines[i]), !MarkdownLine.isRule(MarkdownLine.trim(lines[i])) {
            if m.indent < indent { break }
            if m.indent > indent, !items.isEmpty {
                items[items.count - 1].children += listItems(indent: m.indent)
                continue
            }
            i += 1
            items.append(item(m))
        }
        return items
    }

    private mutating func item(_ m: ListMarker) -> MarkdownListItem {
        var text = m.content
        var checked: Bool?
        if text.hasPrefix("[ ]") || text.hasPrefix("[x]") || text.hasPrefix("[X]") {
            let after = text.dropFirst(3)
            if after.isEmpty || after.first == " " {
                checked = !text.hasPrefix("[ ]")
                text = MarkdownLine.trim(String(after))
            }
        }
        var parts = [text]
        while i < lines.count {
            let line = lines[i]
            let t = MarkdownLine.trim(line)
            if t.isEmpty {
                // A blank line only continues the item when indented text follows it.
                guard let next = nextNonBlank(i), MarkdownLine.indentWidth(lines[next]) > m.indent,
                      !startsBlock(lines[next]) else { break }
                parts.append(MarkdownLine.trim(lines[next]))
                i = next + 1
                continue
            }
            if startsBlock(line) { break }
            parts.append(t)
            i += 1
        }
        return MarkdownListItem(text: parts.joined(separator: "\n"), checked: checked, number: m.number)
    }

    // MARK: Paragraphs

    private func startsBlock(_ line: String) -> Bool {
        let t = MarkdownLine.trim(line)
        return t.hasPrefix("```") || t.hasPrefix(">") || MarkdownLine.heading(t) != nil || MarkdownLine.isRule(t) || MarkdownLine.marker(line) != nil
    }

    private mutating func paragraph() -> String {
        var parts: [String] = []
        while i < lines.count {
            let line = lines[i]
            let t = MarkdownLine.trim(line)
            if t.isEmpty || (!parts.isEmpty && (startsBlock(line) || isTableStart(i))) { break }
            parts.append(t)
            i += 1
        }
        return parts.joined(separator: "\n")
    }

    // MARK: Helpers

    private func nextNonBlank(_ from: Int) -> Int? {
        var j = from
        while j < lines.count {
            if !MarkdownLine.trim(lines[j]).isEmpty { return j }
            j += 1
        }
        return nil
    }

}
