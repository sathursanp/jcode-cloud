import JCodeKit
import SwiftUI

/// Collapsible tool call card with live status.
struct ToolCallCard: View {
    let call: TranscriptEntry.ToolCall
    var compact = false
    @State private var expanded = false
    @State private var pulse = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Button {
                withAnimation(.easeInOut(duration: 0.15)) {
                    expanded.toggle()
                }
            } label: {
                HStack(spacing: 8) {
                    statusIcon
                        .frame(width: 16, height: 16)
                    Text(call.name)
                        .font(Theme.mono(13, weight: .medium))
                        .foregroundStyle(Theme.textPrimary)
                        .lineLimit(1)
                    if !expanded, let summary = inputSummary {
                        Text(summary)
                            .font(Theme.mono(11))
                            .foregroundStyle(Theme.textTertiary)
                            .lineLimit(1)
                    }
                    if compact, case .failed = call.status {
                        Text("failed")
                            .font(Theme.mono(10))
                            .foregroundStyle(Theme.error)
                    }
                    Spacer(minLength: 8)
                    Image(systemName: "chevron.down")
                        .font(.caption2.weight(.semibold))
                        .foregroundStyle(Theme.textTertiary)
                        .rotationEffect(.degrees(expanded ? 180 : 0))
                }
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
            }
        }
        .padding(.horizontal, compact ? 8 : 12)
        .padding(.vertical, compact ? 6 : 10)
        .background(compact ? Theme.surface.opacity(0.7) : Theme.surface)
        .clipShape(RoundedRectangle(cornerRadius: compact ? Theme.Radius.small : Theme.Radius.medium, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: compact ? Theme.Radius.small : Theme.Radius.medium, style: .continuous)
                .stroke(accent, lineWidth: 1)
        )
    }

    /// Border tint hints at status without shouting.
    private var accent: Color {
        switch call.status {
        case .streamingInput, .running: Theme.mint.opacity(0.3)
        case .failed: Theme.error.opacity(0.3)
        case .succeeded: Theme.border
        }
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
            if compact {
                Circle()
                    .fill(Theme.mint)
                    .frame(width: 6, height: 6)
                    .shadow(color: Theme.mint.opacity(0.55), radius: 4)
                    .opacity(reduceMotion ? 0.8 : pulse ? 1 : 0.45)
                    .onAppear { pulse = true }
                    .animation(reduceMotion ? nil : .easeInOut(duration: 0.65).repeatForever(autoreverses: true), value: pulse)
            } else {
                ProgressView().controlSize(.mini).tint(Theme.mint)
            }
        case .succeeded:
            if compact {
                Circle().fill(Theme.mint).frame(width: 6, height: 6)
            } else {
                Image(systemName: "checkmark.circle.fill").font(.caption).foregroundStyle(Theme.mint)
            }
        case .failed:
            if compact {
                Circle().fill(Theme.error).frame(width: 6, height: 6)
            } else {
                Image(systemName: "xmark.circle.fill").font(.caption).foregroundStyle(Theme.error)
            }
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

    private func codeBlock(_ text: String) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            Text(text)
                .font(Theme.mono(11))
                .foregroundStyle(Theme.textSecondary)
                .padding(10)
                .textSelection(.enabled)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.background)
        .clipShape(RoundedRectangle(cornerRadius: Theme.Radius.small, style: .continuous))
    }
}
