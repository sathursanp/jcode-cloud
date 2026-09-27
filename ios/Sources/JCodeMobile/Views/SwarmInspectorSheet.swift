import JCodeKit
import SwiftUI

struct SwarmInspectorSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var showEnded = false

    private var liveWorkers: [CloudSwarmWorker] { model.swarmWorkers.filter(\.alive) }
    private var endedWorkers: [CloudSwarmWorker] { model.swarmWorkers.filter { !$0.alive } }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    if liveWorkers.isEmpty {
                        Text("No live workers for this session.")
                            .font(.subheadline)
                            .foregroundStyle(Theme.textSecondary)
                            .listRowBackground(Theme.surface)
                    } else {
                        ForEach(liveWorkers) { worker in workerRow(worker) }
                    }
                } header: { Label("Live workers", systemImage: "circle.fill").foregroundStyle(Theme.accent) }
                Section {
                    DisclosureGroup("Ended (\(endedWorkers.count))", isExpanded: $showEnded) {
                        ForEach(endedWorkers) { worker in workerRow(worker) }
                    }
                    .foregroundStyle(Theme.textSecondary)
                    .listRowBackground(Theme.surface)
                }
                Section("Session todos") {
                    if model.sessionTodos.isEmpty {
                        Text("No todos yet.").foregroundStyle(Theme.textTertiary).listRowBackground(Theme.surface)
                    } else {
                        ForEach(model.sessionTodos) { todo in
                            HStack(alignment: .top, spacing: 10) {
                                Image(systemName: isDone(todo.status) ? "checkmark.circle.fill" : "circle")
                                    .foregroundStyle(isDone(todo.status) ? Theme.accent : Theme.textTertiary)
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(todo.content).font(.subheadline).foregroundStyle(Theme.textPrimary)
                                    Text(todo.status.uppercased())
                                        .font(Theme.mono(9, weight: .medium))
                                        .foregroundStyle(Theme.textTertiary)
                                }
                            }
                            .padding(.vertical, 4)
                            .listRowBackground(Theme.surface)
                        }
                    }
                }
            }
            .scrollContentBackground(.hidden)
            .background(Theme.background)
            .listStyle(.insetGrouped)
            .navigationTitle("Swarm and todos")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Done") { dismiss() } }
            }
        }
        .preferredColorScheme(.dark)
        .task { await model.refreshSessionMeta() }
    }

    private func workerRow(_ worker: CloudSwarmWorker) -> some View {
        Button {
            model.inspectWorker(worker)
            dismiss()
        } label: {
            HStack(spacing: 10) {
                Circle().fill(worker.alive ? Theme.accent : Theme.textTertiary).frame(width: 8, height: 8)
                VStack(alignment: .leading, spacing: 4) {
                    Text(worker.label.isEmpty ? worker.shortName : worker.label)
                        .font(.subheadline.weight(.semibold)).foregroundStyle(Theme.textPrimary)
                    Text("\(worker.status) · \(worker.todosCompleted)/\(worker.todosTotal) todos")
                        .font(.caption).foregroundStyle(Theme.textTertiary)
                        .lineLimit(1)
                }
                Spacer()
                Image(systemName: "chevron.right").font(.caption.weight(.semibold)).foregroundStyle(Theme.textTertiary)
            }
            .padding(.vertical, 4)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .listRowBackground(Theme.surface)
        .accessibilityHint("Inspects this worker's live transcript")
    }

    private func isDone(_ status: String) -> Bool {
        ["done", "completed", "complete"].contains(status.lowercased())
    }
}
