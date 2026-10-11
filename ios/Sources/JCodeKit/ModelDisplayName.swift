import Foundation

/// Human-readable model names for the app's model pill, pickers and inspectors.
/// Pure string logic: the server's model ids are the input, nothing is looked up.
public enum ModelDisplayName {
    /// Reasoning tiers that trail Gemini and gpt-oss ids. Claude's "thinking" is part of the name instead.
    private static let tiers: Set<String> = ["high", "medium", "low", "tiered"]

    /// Ids whose name does not follow the family rules.
    private static let exact: [String: String] = [
        "codex-auto-review": "Codex Review",
    ]

    /// Single words that do not title-case cleanly.
    private static let wordOverrides: [String: String] = [
        "flashx": "FlashX",
    ]

    /// Display name and optional tier ("High", "Medium", "Tiered"...) for a model id.
    public static func parts(_ id: String) -> (name: String, tier: String?) {
        var body = stripProvider(id.trimmingCharacters(in: .whitespacesAndNewlines))
        var suffix = ""
        if body.hasSuffix("]"), let open = body.firstIndex(of: "[") {
            let inner = String(body[body.index(after: open)..<body.index(before: body.endIndex)])
                .lowercased()
            body = String(body[..<open])
            suffix = inner == "1m" ? " 1M" : " " + words(inner)
        }
        let lower = body.lowercased()

        if let name = exact[lower] {
            return (name + suffix, nil)
        }
        if lower.hasPrefix("claude-") {
            return (claude(String(lower.dropFirst("claude-".count))) + suffix, nil)
        }
        if lower.hasPrefix("gpt-oss-") {
            var tokens = segments(String(lower.dropFirst("gpt-oss-".count)))
            let tier = takeTier(&tokens)
            let size = tokens.map { $0.contains(where: \.isNumber) ? $0.uppercased() : word($0) }
            return ((["OSS"] + size).joined(separator: " ") + suffix, tier)
        }
        if lower.hasPrefix("gpt-") {
            return (versioned(prefix: nil, String(lower.dropFirst("gpt-".count))) + suffix, nil)
        }
        if lower.hasPrefix("gemini-") {
            var tokens = segments(String(lower.dropFirst("gemini-".count)))
            let tier = takeTier(&tokens)
            return (versioned(prefix: "Gemini", tokens) + suffix, tier)
        }
        if lower.hasPrefix("glm-") {
            return (versioned(prefix: "GLM", String(lower.dropFirst("glm-".count))) + suffix, nil)
        }
        if lower.hasPrefix("deepseek-") {
            return (versioned(prefix: "DeepSeek", String(lower.dropFirst("deepseek-".count))) + suffix, nil)
        }

        let fallback = words(body) + suffix
        return (String(fallback.prefix(16)).trimmingCharacters(in: .whitespaces), nil)
    }

    /// Name only, without tier.
    public static func short(_ id: String) -> String {
        parts(id).name
    }

    // MARK: - Families

    /// `claude-<family>-<maj>[-<min>][-<date>][-thinking]` after the "claude-" prefix.
    private static func claude(_ rest: String) -> String {
        let tokens = segments(rest)
        guard let family = tokens.first else { return "Claude" }
        var index = 1
        var version: [String] = []
        while index < tokens.count, isVersionToken(tokens[index]) {
            version.append(tokens[index])
            index += 1
        }
        if index < tokens.count, tokens[index].count == 8, tokens[index].allSatisfy(\.isNumber) {
            index += 1
        }
        var name = word(family)
        if !version.isEmpty {
            name += " " + version.joined(separator: ".")
        }
        if tokens[index...].contains("thinking") {
            name += " Think"
        }
        return name
    }

    /// "<prefix> <version> <words>". The first token is the version when it starts with a digit.
    private static func versioned(prefix: String?, _ rest: String) -> String {
        versioned(prefix: prefix, segments(rest))
    }

    private static func versioned(prefix: String?, _ tokens: [String]) -> String {
        var parts: [String] = []
        if let prefix { parts.append(prefix) }
        var remaining = tokens[...]
        if let first = remaining.first, first.first?.isNumber == true {
            parts.append(first)
            remaining = remaining.dropFirst()
        }
        parts += remaining.map(word)
        return parts.joined(separator: " ")
    }

    // MARK: - Helpers

    /// Removes a "provider:" prefix, e.g. "claude-oauth:claude-haiku-5-5" -> "claude-haiku-5-5".
    private static func stripProvider(_ id: String) -> String {
        guard let separator = id.firstIndex(of: ":"), separator != id.startIndex else { return id }
        return String(id[id.index(after: separator)...])
    }

    private static func segments(_ text: String) -> [String] {
        text.split(separator: "-").map(String.init)
    }

    /// Removes and returns a trailing reasoning tier when the id ends with one.
    private static func takeTier(_ tokens: inout [String]) -> String? {
        guard tokens.count > 1, let last = tokens.last, tiers.contains(last) else { return nil }
        tokens.removeLast()
        return word(last)
    }

    private static func isVersionToken(_ token: String) -> Bool {
        !token.isEmpty && token.count <= 2 && token.allSatisfy(\.isNumber)
    }

    private static func word(_ token: String) -> String {
        if let override = wordOverrides[token] { return override }
        return token.prefix(1).uppercased() + token.dropFirst()
    }

    /// Dashes become spaces and every word is title-cased.
    private static func words(_ text: String) -> String {
        segments(text).map(word).joined(separator: " ")
    }
}
