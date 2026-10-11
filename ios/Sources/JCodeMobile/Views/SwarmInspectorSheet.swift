import JCodeKit
import SwiftUI

/// Swarm sheet: live workers (bordered rows with live dot) and session todos (16pt status circles).
struct SwarmInspectorSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var showEnded = false

    private var liveWorkers: [CloudSwarmWorker] { model.swarmWorkers.filter(\.alive) }
    private var endedWorkers: [CloudSwarmWorker] { model.swarmWorkers.filter { !$0.alive } }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                header
                VStack(alignment: .leading, spacing: 8) {
                    if liveWorkers.isEmpty {
                        Text("No live workers for this session.")
                            .font(.subheadline)
                            .foregroundStyle(Theme.textSecondary)
                    } else {
                        ForEach(liveWorkers) { worker in workerRow(worker) }
                    }
                    if !endedWorkers.isEmpty {
                        endedToggle
                        if showEnded {
                            ForEach(endedWorkers) { worker in workerRow(worker) }
                        }
                    }
                }
                todosSection
            }
            .padding(.horizontal, 16)
            .padding(.top, 24)
            .padding(.bottom, 32)
        }
        .background(Theme.surface)
        .task { await model.refreshSessionMeta() }
    }

    private var header: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 4) {
                Eyebrow("Swarm · Lead \(model.session.sessionTitle ?? "session")")
                Text("Live workers")
                    .modifier(Theme.sectionHeading)
                    .foregroundStyle(Theme.textPrimary)
            }
            Spacer()
            Button("Done") { dismiss() }
                .font(Theme.sans(17, weight: .semibold))
                .foregroundStyle(Theme.accent)
                .frame(minHeight: 44)
        }
    }

    private var endedToggle: some View {
        Button {
            showEnded.toggle()
        } label: {
            HStack {
                Text("Ended (\(endedWorkers.count))")
                    .font(.subheadline)
                    .foregroundStyle(Theme.textSecondary)
                Spacer()
                Image(systemName: showEnded ? "chevron.up" : "chevron.down")
                    .font(Theme.icon(11, weight: .bold))
                    .foregroundStyle(Theme.textTertiary)
            }
            .frame(minHeight: 44)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityValue(showEnded ? "Expanded" : "Collapsed")
    }

    private func workerRow(_ worker: CloudSwarmWorker) -> some View {
        Button {
            model.inspectWorker(worker)
            dismiss()
        } label: {
            HStack(alignment: .top, spacing: 12) {
                LiveDot(active: worker.alive)
                    .padding(.top, 6)
                VStack(alignment: .leading, spacing: 4) {
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text(worker.label.isEmpty ? worker.shortName : worker.label)
                            .font(.subheadline)
                            .foregroundStyle(Theme.textPrimary)
                            .lineLimit(1)
                        Spacer(minLength: 8)
                        Text(worker.status)
                            .font(Theme.sans(11))
                            .monospacedDigit()
                            .foregroundStyle(Theme.textSecondary)
                    }
                    Text("\(worker.todosCompleted)/\(worker.todosTotal) todos")
                        .font(.footnote)
                        .foregroundStyle(Theme.textSecondary)
                        .lineLimit(1)
                    Text("\(ModelDisplayName.short(worker.model)) · \(worker.provider)")
                        .font(Theme.mono(10))
                        .foregroundStyle(Theme.textTertiary)
                        .lineLimit(1)
                }
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                Theme.surfaceElevated,
                in: RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
            )
            .overlay {
                RoundedRectangle(cornerRadius: Theme.Radius.medium, style: .continuous)
                    .stroke(Theme.border, lineWidth: 1)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityHint("Inspects this worker's live transcript")
    }

    private var todosSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            Eyebrow("Session todos")
            VStack(spacing: 0) {
                if model.sessionTodos.isEmpty {
                    Text("No todos yet.")
                        .font(.subheadline)
                        .foregroundStyle(Theme.textTertiary)
                        .frame(maxWidth: .infinity, minHeight: 44, alignment: .leading)
                        .padding(.horizontal, 12)
                } else {
                    ForEach(Array(model.sessionTodos.enumerated()), id: \.element.id) { index, todo in
                        todoRow(todo)
                        if index < model.sessionTodos.count - 1 {
                            Rectangle()
                                .fill(Theme.borderSoft)
                                .frame(height: 1)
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
    }

    private func todoRow(_ todo: CloudTodoItem) -> some View {
        let done = isDone(todo.status)
        let inProgress = isInProgress(todo.status)
        return HStack(spacing: 12) {
            Circle()
                .fill(done ? Theme.accent : (inProgress ? Theme.accentTint : Color.clear))
                .overlay {
                    Circle()
                        .strokeBorder(
                            done || inProgress ? Theme.accent : Theme.textTertiary,
                            lineWidth: 1.5
                        )
                }
                .frame(width: 16, height: 16)
                .accessibilityHidden(true)
            Text(todo.content)
                .font(.subheadline)
                .foregroundStyle(done ? Theme.textTertiary : Theme.textPrimary)
                .strikethrough(done, color: Theme.textTertiary)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(.horizontal, 12)
        .frame(minHeight: 44)
        .accessibilityElement(children: .combine)
        .accessibilityValue(done ? "Done" : (inProgress ? "In progress" : "To do"))
    }

    private func isDone(_ status: String) -> Bool {
        ["done", "completed", "complete"].contains(status.lowercased())
    }

    private func isInProgress(_ status: String) -> Bool {
        ["in_progress", "in progress", "doing", "active", "running"].contains(status.lowercased())
    }
}
