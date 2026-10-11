import Foundation

/// Stateless line classifiers shared by the block scanner.
enum MarkdownLine {
    static func heading(_ t: String) -> MarkdownBlock? {
        let hashes = t.prefix(while: { $0 == "#" }).count
        guard (1...6).contains(hashes) else { return nil }
        let rest = t.dropFirst(hashes)
        guard rest.isEmpty || rest.first == " " || rest.first == "\t" else { return nil }
        return .heading(level: min(hashes, 3), text: MarkdownLine.trim(String(rest)))
    }

    static func isRule(_ t: String) -> Bool {
        let chars = t.filter { !$0.isWhitespace }
        guard let first = chars.first, "-*_".contains(first), chars.count >= 3 else { return false }
        return chars.allSatisfy { $0 == first }
    }

    static func cells(_ row: String) -> [String] {
        var s = Substring(MarkdownLine.trim(row))
        if s.hasPrefix("|") { s = s.dropFirst() }
        if s.hasSuffix("|") && !s.hasSuffix("\\|") { s = s.dropLast() }
        return s.split(separator: "|", omittingEmptySubsequences: false).map { MarkdownLine.trim(String($0)) }
    }

    static func marker(_ line: String) -> ListMarker? {
        let t = Substring(MarkdownLine.trim(line))
        guard let first = t.first else { return nil }
        let indent = MarkdownLine.indentWidth(line)
        if "-*+".contains(first) {
            let rest = t.dropFirst()
            guard rest.isEmpty || rest.first == " " || rest.first == "\t" else { return nil }
            return ListMarker(indent: indent, number: nil, content: MarkdownLine.trim(String(rest)))
        }
        let digits = t.prefix(while: { $0 >= "0" && $0 <= "9" })
        guard (1...9).contains(digits.count) else { return nil }
        let rest = t.dropFirst(digits.count)
        guard let delimiter = rest.first, delimiter == "." || delimiter == ")" else { return nil }
        let after = rest.dropFirst()
        guard after.isEmpty || after.first == " " || after.first == "\t" else { return nil }
        return ListMarker(indent: indent, number: Int(digits), content: MarkdownLine.trim(String(after)))
    }

    static func trim(_ s: String) -> String {
        s.trimmingCharacters(in: .whitespaces)
    }

    static func indentWidth(_ line: String) -> Int {
        var width = 0
        for c in line {
            if c == " " { width += 1 } else if c == "\t" { width += 4 } else { break }
        }
        return width
    }

    static func stripIndent(_ line: String, width: Int) -> String {
        var dropped = 0
        var s = Substring(line)
        while dropped < width, let c = s.first, c == " " || c == "\t" {
            s = s.dropFirst()
            dropped += 1
        }
        return String(s)
    }
}
