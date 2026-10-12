import JCodeKit
import SwiftUI

/// Slim one-line `/goal` status above the transcript: target, objective, pass count, pause or resume.
struct GoalPill: View {
    let goal: CloudGoal
    let onPause: () -> Void
    let onResume: () -> Void

    var body: some View {
        HStack(spacing: 6) {
            Image(systemName: goal.status == "met" ? "checkmark.circle" : "scope")
                .font(Theme.icon(12, weight: .semibold))
            Text(goal.objective)
                .font(Theme.sans(11, weight: .medium))
                .lineLimit(1)
                .truncationMode(.tail)
            Text("· \(goal.turns)/\(goal.maxTurns)")
                .font(Theme.mono(10.5))
                .fixedSize()
            if goal.judging {
                Circle().fill(tint).frame(width: 5, height: 5).accessibilityLabel("Judging")
            }
            if goal.isActive {
                Button(action: onPause) {
                    Image(systemName: "pause.fill").font(Theme.icon(10, weight: .bold))
                        .frame(width: 28, height: 28)
                }
                .accessibilityLabel("Pause goal")
            } else if ["paused", "stopped", "failed"].contains(goal.status) {
                Button(action: onResume) {
                    Image(systemName: "play.fill").font(Theme.icon(10, weight: .bold))
                        .frame(width: 28, height: 28)
                }
                .accessibilityLabel("Resume goal")
            }
        }
        .buttonStyle(.plain)
        .foregroundStyle(tint)
        .padding(.leading, 10)
        .padding(.trailing, goal.isActive || canResume ? 2 : 10)
        .frame(minHeight: 28)
        .background(Capsule().fill(isMuted ? Theme.surfaceElevated : tint.opacity(0.14)))
        .overlay(Capsule().strokeBorder(tint.opacity(0.3), lineWidth: 1))
        .frame(maxWidth: .infinity)
        .padding(.horizontal, 16)
        .padding(.vertical, 6)
        .accessibilityElement(children: .contain)
        .accessibilityLabel("\(statusLabel): \(goal.objective), pass \(goal.turns) of \(goal.maxTurns)")
        .accessibilityHint(goal.lastReason)
    }

    private var isMuted: Bool { goal.status == "paused" || goal.status == "stopped" }

    private var canResume: Bool { ["paused", "stopped", "failed"].contains(goal.status) }

    private var tint: Color {
        switch goal.status {
        case "met": Theme.success
        case "failed": Theme.error
        case "paused", "stopped": Theme.textSecondary
        default: Theme.accent
        }
    }

    private var statusLabel: String {
        switch goal.status {
        case "met": "Goal met"
        case "paused": "Goal paused"
        case "stopped": "Goal stopped"
        case "failed": "Goal failed"
        default: "Goal"
        }
    }
}
