import Foundation

/// One block-level element of an assistant reply. Inline syntax stays in the text.
public enum MarkdownBlock: Equatable {
    case heading(level: Int, text: String)
    case paragraph(String)
    case list(ordered: Bool, items: [MarkdownListItem])
    case quote(String)
    case rule
    case table(header: [String], rows: [[String]])
    case code(String, language: String?)
}

public struct MarkdownListItem: Equatable {
    public var text: String
    public var checked: Bool?
    public var children: [MarkdownListItem]
    public var number: Int?

    public init(text: String, checked: Bool? = nil, children: [MarkdownListItem] = [], number: Int? = nil) {
        self.text = text
        self.checked = checked
        self.children = children
        self.number = number
    }
}

/// Dependency-free block parser for markdown produced by the assistant.
public enum MarkdownBlocks {
    public static func parse(_ markdown: String) -> [MarkdownBlock] {
        let normalized = markdown.replacingOccurrences(of: "\r\n", with: "\n")
        var scanner = BlockScanner(lines: normalized.components(separatedBy: "\n"))
        return scanner.blocks()
    }
}
