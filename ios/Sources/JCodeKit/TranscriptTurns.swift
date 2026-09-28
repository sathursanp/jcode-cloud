import Foundation

public struct TranscriptTurn: Identifiable, Equatable, Sendable {
    public struct MachineItem: Identifiable, Equatable, Sendable {
        public var id: String
        public var label: String
        public var detail: String
        public var silentGate: Bool

        public init(id: String, label: String, detail: String, silentGate: Bool = false) {
            self.id = id
            self.label = label
            self.detail = detail
            self.silentGate = silentGate
        }
    }

    public struct AssistantItem: Identifiable, Equatable, Sendable {
        public var id: UUID { entry.id }
        public var entry: TranscriptEntry
        public var afterSilentGate: Bool

        public init(entry: TranscriptEntry, afterSilentGate: Bool) {
            self.entry = entry
            self.afterSilentGate = afterSilentGate
        }
    }

    public var id: UUID
    public var userEntry: TranscriptEntry?
    public var machineItems: [MachineItem]
    public var assistantEntries: [AssistantItem]
    public var startTimestamp: Date?

    public init(
        id: UUID,
        userEntry: TranscriptEntry? = nil,
        machineItems: [MachineItem] = [],
        assistantEntries: [AssistantItem] = [],
        startTimestamp: Date? = nil
    ) {
        self.id = id
        self.userEntry = userEntry
        self.machineItems = machineItems
        self.assistantEntries = assistantEntries
        self.startTimestamp = startTimestamp
    }

    public var timestampDurationSeconds: Int? {
        guard let startTimestamp,
            let endTimestamp = assistantEntries.compactMap({ $0.entry.timestamp }).last,
            endTimestamp >= startTimestamp
        else { return nil }
        return Int(endTimestamp.timeIntervalSince(startTimestamp).rounded(.down))
    }
}

public struct TranscriptMachineSummary: Equatable, Sendable {
    public var label: String
    public var preview: String
    public var silentGate: Bool

    public init(label: String, preview: String, silentGate: Bool) {
        self.label = label
        self.preview = preview
        self.silentGate = silentGate
    }
}

public enum TranscriptMachineClassifier {
    private static let machinePrefixes = [
        "[auto]", "[automated ", "[recovered", "[scheduled task]",
        "[attached image associated with the preceding tool result:",
        "🐝 **swarm await finished**", "**background task**", "**background task started**",
        "**background task progress**", "**background task stalled**", "⚠ file activity:",
        "dm from ", "broadcast from ", "task assigned to you by coordinator:", "plan updated",
        "plan approved by coordinator:", "plan attached to this session",
        "your alignment score is not high enough.", "understand the user's intent better.",
        "your understanding of the user's intent is not high enough.",
        "improve the goal's feedback loop.", "your feedback loop is not closed.",
        "your hill-climbability is not high enough.",
        "before you treat this turn as finished, double-check the weak points",
    ]

    public static func isMachineMessage(
        role: String,
        content: String,
        displayRole: String? = nil,
        explicitlyMachine: Bool = false
    ) -> Bool {
        if explicitlyMachine || ["system", "background_task"].contains(displayRole?.lowercased() ?? "") {
            return true
        }
        if role.lowercased() == "user" {
            return isMachineUserMessage(content)
        }
        let cleaned = clean(content).trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return machinePrefixes.contains(where: cleaned.hasPrefix)
            || content.trimmingCharacters(in: .whitespacesAndNewlines).lowercased().hasPrefix("<system-reminder>")
    }

    public static func isMachineUserMessage(_ content: String) -> Bool {
        let cleaned = clean(content).trimmingCharacters(in: .whitespacesAndNewlines)
        if cleaned.isEmpty { return true }
        let lower = cleaned.lowercased()
        if lower.hasPrefix("you have ") && lower.contains(" incomplete todo")
            && lower.hasSuffix("update the todo tool.")
        { return true }
        return machinePrefixes.contains(where: lower.hasPrefix)
    }

    public static func summarize(_ content: String) -> TranscriptMachineSummary {
        let trimmed = content.trimmingCharacters(in: .whitespacesAndNewlines)
        let firstLine = trimmed.split(separator: "\n", omittingEmptySubsequences: false)
            .first.map(String.init)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        let lower = trimmed.lowercased()

        if lower.hasPrefix("🐝 **swarm await finished**") {
            let preview = trimmed.split(separator: "\n").dropFirst().map(String.init)
                .first { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }?
                .trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            return .init(label: "swarm await", preview: preview, silentGate: false)
        }
        if lower.range(of: #"^you have \d+ incomplete todo"#, options: .regularExpression) != nil {
            return .init(label: "auto-poke", preview: trimmed, silentGate: false)
        }
        if lower.hasPrefix("[auto] quality checks passed") {
            return .init(label: "quality gate", preview: "Quality checks passed · final response", silentGate: false)
        }
        if lower.hasPrefix("you are continuing this session.") {
            return .init(label: "context", preview: "continuation instructions sent to server", silentGate: false)
        }
        if lower.range(of: #"^\[(?:auto|automated\b)[^\]]*\]"#, options: .regularExpression) != nil,
            lower.contains("do not reply")
        {
            let afterPrefix = trimmed.replacingOccurrences(
                of: #"^\[(?:auto|automated\b)[^\]]*\]\s*"#,
                with: "",
                options: [.regularExpression, .caseInsensitive]
            )
            let sentence = firstSentence(afterPrefix)
            return .init(label: "context check", preview: sentence, silentGate: true)
        }
        if lower.hasPrefix("**background task") {
            return .init(label: "background task", preview: firstLine.trimmingCharacters(in: CharacterSet(charactersIn: "*")), silentGate: false)
        }
        if lower.hasPrefix("dm from ") {
            return .init(label: "swarm dm", preview: firstLine, silentGate: false)
        }
        if lower.hasPrefix("⚠ file activity:") {
            return .init(label: "file activity", preview: firstLine, silentGate: false)
        }
        if lower.hasPrefix("you are entering planning mode.") {
            return .init(label: "context", preview: "planning mode instructions sent to server", silentGate: false)
        }
        let preview = String(firstLine.prefix(90))
        return .init(label: "context", preview: preview, silentGate: lower.range(of: #"\bdo not reply\b"#, options: .regularExpression) != nil)
    }

    private static func clean(_ content: String) -> String {
        content.replacingOccurrences(
            of: #"<system-reminder>[\s\S]*?</system-reminder>"#,
            with: "",
            options: .regularExpression,
            range: nil
        )
    }

    private static func firstSentence(_ text: String) -> String {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let match = trimmed.range(of: #"^[\s\S]*?[.!?](?:\s|$)"#, options: .regularExpression) else {
            return trimmed.split(separator: "\n", omittingEmptySubsequences: true).first.map(String.init)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        }
        return String(trimmed[match]).trimmingCharacters(in: .whitespacesAndNewlines)
    }
}

public enum TranscriptTurnGrouper {
    public static func group(_ entries: [TranscriptEntry]) -> [TranscriptTurn] {
        var turns: [TranscriptTurn] = []
        var currentIndex: Int?
        var afterSilentGate = false

        for entry in entries {
            if entry.role == .user {
                let machine = entry.isMachine || TranscriptMachineClassifier.isMachineUserMessage(entry.text)
                if !machine {
                    let command = parsePlanPrompt(entry.text) ?? parseContinuePrompt(entry.text)
                    var displayEntry = entry
                    if let command {
                        displayEntry.text = command.label
                    }
                    var turn = TranscriptTurn(
                        id: entry.id,
                        userEntry: displayEntry,
                        startTimestamp: entry.timestamp
                    )
                    if let command {
                        turn.machineItems.append(.init(
                            id: "\(entry.id.uuidString)-command-ctx",
                            label: "context",
                            detail: command.context
                        ))
                    }
                    turns.append(turn)
                    currentIndex = turns.count - 1
                    afterSilentGate = false
                    continue
                }
            } else if entry.role == .system, !entry.isMachine,
                !TranscriptMachineClassifier.isMachineMessage(role: "system", content: entry.text)
            {
                continue
            }

            if entry.role == .user || entry.role == .system {
                let summary = TranscriptMachineClassifier.summarize(entry.text)
                if currentIndex == nil {
                    turns.append(TranscriptTurn(id: entry.id))
                    currentIndex = turns.count - 1
                }
                turns[currentIndex!].machineItems.append(.init(
                    id: entry.id.uuidString,
                    label: summary.label,
                    detail: entry.text,
                    silentGate: summary.silentGate
                ))
                afterSilentGate = summary.silentGate
                continue
            }

            if currentIndex == nil {
                turns.append(TranscriptTurn(id: entry.id))
                currentIndex = turns.count - 1
            }
            turns[currentIndex!].assistantEntries.append(.init(entry: entry, afterSilentGate: afterSilentGate))
        }
        return turns
    }

    public static func formatDuration(seconds: Int) -> String {
        let total = max(0, seconds)
        if total < 60 { return "\(total)s" }
        if total < 3_600 { return "\(total / 60)m \(total % 60)s" }
        return "\(total / 3_600):\(String(format: "%02d", (total % 3_600) / 60)):\(String(format: "%02d", total % 60))"
    }

    public static func formatElapsed(as interval: TimeInterval) -> String {
        let total = interval.isFinite ? max(0, Int(interval.rounded(.down))) : 0
        let hours = total / 3_600
        let minutes = (total % 3_600) / 60
        let seconds = total % 60
        return hours > 0
            ? "\(hours):\(String(format: "%02d", minutes)):\(String(format: "%02d", seconds))"
            : "\(minutes):\(String(format: "%02d", seconds))"
    }

    private static func parsePlanPrompt(_ content: String) -> (label: String, context: String)? {
        guard content.trimmingCharacters(in: .whitespacesAndNewlines).hasPrefix("You are entering planning mode."),
            content.contains("```plan")
        else { return nil }
        let goal = content.split(separator: "\n").first(where: { $0.hasPrefix("Goal:") })
            .map { String($0.dropFirst("Goal:".count)).trimmingCharacters(in: .whitespacesAndNewlines) } ?? ""
        let label = goal.hasPrefix("produce a plan for the task or request currently in focus")
            ? "/plan"
            : goal.isEmpty ? "/plan" : "/plan \(goal.trimmingCharacters(in: .whitespacesAndNewlines))"
        return (label, content)
    }

    private static func parseContinuePrompt(_ content: String) -> (label: String, context: String)? {
        guard content.trimmingCharacters(in: .whitespacesAndNewlines).hasPrefix("You are continuing this session."),
            content.contains("Continue where you left off.")
        else { return nil }
        let extra = content.range(of: #"Additional instructions:\s*([\s\S]+)"#, options: [.regularExpression, .caseInsensitive])
            .map { String(content[$0]).replacingOccurrences(of: #"^Additional instructions:\s*"#, with: "", options: [.regularExpression, .caseInsensitive]).trimmingCharacters(in: .whitespacesAndNewlines) }
        return (extra.map { "/continue \($0)" } ?? "/continue", content)
    }
}
