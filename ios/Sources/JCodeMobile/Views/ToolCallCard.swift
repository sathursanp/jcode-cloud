import JCodeKit
import SwiftUI

/// Tool call as an activity pill row: status mark, name in `textPrimary`, mono argument summary.
/// Tap expands input and output below the row.
struct ToolCallCard: View {
    let call: TranscriptEntry.ToolCall
    var compact = false
    @State private var expanded = false
    @State private var pulse = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Button {
                withAnimation(.easeInOut(duration: 0.15)) {
                    expanded.toggle()
                }
            } label: {
                HStack(spacing: 8) {
                    statusIcon
                        .frame(width: 12, height: 12)
                    Text(call.name)
                        .font(Theme.sans(11))
                        .foregroundStyle(Theme.textPrimary)
                        .lineLimit(1)
                    if !expanded, let summary = inputSummary {
                        Text(summary)
                            .font(Theme.mono(10))
                            .foregroundStyle(Theme.textSecondary)
                            .lineLimit(1)
                    }
                    if compact, case .failed = call.status {
                        Text("failed")
                            .font(Theme.mono(10))
                            .foregroundStyle(Theme.error)
                    }
                    Spacer(minLength: 8)
                    Image(systemName: "chevron.down")
                        .font(Theme.icon(9, weight: .semibold))
                        .foregroundStyle(Theme.textTertiary)
                        .rotationEffect(.degrees(expanded ? 180 : 0))
                }
                .modifier(ActivityPillChrome(stroke: strokeColor))
                .frame(minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Tool \(call.name)")
            .accessibilityValue(statusLabel)
            .accessibilityHint(expanded ? "Collapses details" : "Expands input and output")
            if expanded {
                if compact {
                    compactDetails
                } else {
                    if !call.input.isEmpty { codeBlock(call.input) }
                    if !call.output.isEmpty { codeBlock(String(call.output.prefix(2000))) }
                    if case let .failed(message) = call.status {
                        Text(message).font(Theme.mono(12)).foregroundStyle(Theme.error)
                    }
                }
                TranscriptImages(paths: call.imagePaths)
            }
        }
    }

    /// Failed calls get an error-tinted stroke; everything else keeps the soft border.
    private var strokeColor: Color {
        if case .failed = call.status { return Theme.error.opacity(0.4) }
        return Theme.borderSoft
    }

    private var statusLabel: String {
        switch call.status {
        case .streamingInput: "Preparing"
        case .running: "Running"
        case .succeeded: "Succeeded"
        case .failed: "Failed"
        }
    }

    /// One-line human summary of the tool input for the collapsed header,
    /// so most calls never need expanding (cheaper than a tap + read).
    private var inputSummary: String? {
        if compact, !call.intent.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return call.intent.split(separator: "\n", omittingEmptySubsequences: true)
                .first.map(String.init)?.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        let input = call.input
        guard !input.isEmpty else { return nil }
        // Common shape: {"command": "..."} / {"file_path": "..."}; fall back
        // to the raw (single-line) input when it is not JSON.
        if let data = input.data(using: .utf8),
            let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
            for key in ["command", "file_path", "path", "query", "url"] {
                if let value = obj[key] as? String, !value.isEmpty {
                    return value
                }
            }
        }
        let flat = input.replacingOccurrences(of: "\n", with: " ")
        return flat.isEmpty ? nil : flat
    }

    @ViewBuilder
    private var statusIcon: some View {
        switch call.status {
        case .streamingInput, .running:
            Circle()
                .fill(Theme.accent)
                .frame(width: 6, height: 6)
                .opacity(reduceMotion ? 0.8 : pulse ? 1 : 0.45)
                .onAppear { pulse = true }
                .animation(reduceMotion ? nil : .easeInOut(duration: 0.65).repeatForever(autoreverses: true), value: pulse)
        case .succeeded:
            Image(systemName: "checkmark")
                .font(Theme.icon(9, weight: .bold))
                .foregroundStyle(Theme.textSecondary)
        case .failed:
            Image(systemName: "xmark")
                .font(Theme.icon(9, weight: .bold))
                .foregroundStyle(Theme.error)
        }
    }

    @ViewBuilder
    private var compactDetails: some View {
        if !call.input.isEmpty { detailBlock("Input", call.input) }
        if !call.output.isEmpty { detailBlock("Output", String(call.output.prefix(2_000))) }
        if case let .failed(message) = call.status {
            detailBlock("Error", message, tint: Theme.error)
        }
        if call.input.isEmpty && call.output.isEmpty {
            Text("No tool output yet.")
                .font(Theme.mono(10))
                .foregroundStyle(Theme.textTertiary)
        }
    }

    private func detailBlock(_ title: String, _ value: String, tint: Color = Theme.textSecondary) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title.uppercased())
                .font(Theme.mono(9, weight: .semibold))
                .foregroundStyle(Theme.textTertiary)
            codeBlock(value)
                .foregroundStyle(tint)
        }
    }

    /// Surface card with a 1px border and `Radius.medium`, mono 12 body.
    private func codeBlock(_ text: String) -> some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
        return ScrollView(.horizontal, showsIndicators: false) {
            Text(text)
                .font(Theme.mono(12))
                .foregroundStyle(Theme.textSecondary)
                .padding(12)
                .textSelection(.enabled)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surfaceElevated, in: shape)
        .overlay { shape.stroke(Theme.border, lineWidth: 1) }
    }
}
