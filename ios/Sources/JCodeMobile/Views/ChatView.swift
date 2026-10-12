import JCodeKit
import SwiftUI
import UIKit

struct ChatView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.compactEdgePads) private var edgePads
    @State private var showSettings = false
    @State private var showModelPicker = false
    @State private var showSwarm = false
    @State private var showUsage = false
    @State private var showRename = false
    @State private var renameDraft = ""
    @State private var sendCount = 0
    @State private var keyboardFrameMinY: CGFloat?
    @State private var keyboardDuration = 0.25
    @State private var composerBottomY: CGFloat = 0
    @State private var keyboardOverlap: CGFloat = 0

    private var keyboardVisible: Bool { keyboardFrameMinY != nil }

    private var entries: [TranscriptEntry] {
        model.inspectingWorker == nil ? model.session.transcript : model.workerTranscript
    }

    private var isProcessing: Bool {
        let processing = model.inspectingWorker?.alive ?? model.session.isProcessing
        let streaming = entries.last?.isStreaming ?? false
        return processing || streaming
    }

    var body: some View {
        @Bindable var model = model
        VStack(spacing: 0) {
            ChatHeader(
                title: workerTitle ?? model.session.sessionTitle ?? "Jcode Cloud",
                swarmAlive: model.swarmWorkers.filter(\.alive).count,
                swarmEmpty: model.swarmWorkers.isEmpty,
                contextUsage: ContextUsage.current(model),
                onBack: goBack,
                onNavigate: { model.selectedTab = $0 },
                onRename: {
                    guard model.inspectingWorker == nil else { return }
                    renameDraft = model.session.sessionTitle ?? ""
                    showRename = true
                },
                onSwarm: { showSwarm = true },
                onSettings: { showSettings = true },
                onUsage: { showUsage = true }
            )
            if let worker = model.inspectingWorker {
                HStack(spacing: 6) {
                    Text("Viewing worker \(worker.label.isEmpty ? worker.shortName : worker.label)")
                        .lineLimit(1)
                    Spacer(minLength: 4)
                    Button("Back to lead") { model.returnToLead() }
                        .font(.caption.weight(.semibold))
                        .foregroundStyle(Theme.accent)
                }
                .font(.caption)
                .foregroundStyle(Theme.textSecondary)
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .background(Theme.accentTint)
            }
            if model.inspectingWorker == nil, showConnectionBanner {
                ConnectionBanner(phase: model.session.phase) { model.retryConnection() }
                    .padding(.bottom, 8)
            }
            if model.inspectingWorker == nil, model.session.phase == .elsewhere {
                ElsewhereCard { model.retryConnection() }
                    .padding(.bottom, 8)
            }
            if let banner = model.session.errorBanner {
                ErrorBanner(message: banner) { model.dismissError() }.padding(.bottom, 8)
            }
            if !model.session.notices.isEmpty {
                NoticeStack(notices: model.session.notices, onDismiss: model.dismissNotice)
                    .padding(.bottom, 8)
            }
            if model.inspectingWorker == nil, let goal = model.goal {
                GoalPill(
                    goal: goal,
                    onPause: { Task { await model.pauseGoal() } },
                    onResume: { Task { await model.resumeGoal() } }
                )
            }
            TranscriptView(
                entries: entries,
                isReasoning: model.inspectingWorker == nil && model.session.isReasoning,
                isProcessing: isProcessing,
                turnStartedAt: model.session.turnStartedAt,
                lastTurnDurationSeconds: model.session.lastTurnDurationSeconds,
                keyboardVisible: keyboardVisible,
                onSuggestion: { model.draft = $0 },
                bottomInset: keyboardOverlap
            )
            if model.inspectingWorker == nil, model.session.hasPendingInterrupts {
                QueuedInterruptChip(count: model.session.pendingInterrupts.count) { model.cancelQueuedInterrupts() }
                    .padding(.bottom, 8)
            }
            Composer(
                draft: $model.draft,
                isProcessing: isProcessing,
                canSend: model.canSendDraft,
                attachments: model.draftAttachments,
                modelID: modelID,
                effort: model.session.reasoningEffort,
                dictation: model.dictation,
                onModelTap: { showModelPicker = true },
                onSend: { sendCount += 1; model.sendDraft() },
                onInterrupt: model.interrupt,
                onAddFile: { model.addAttachment(data: $0, filename: $1, mimeType: $2) },
                onRemoveAttachment: model.removeAttachment,
                onRetryAttachment: model.retryAttachment
            )
            .background {
                GeometryReader { proxy in
                    Color.clear.onChange(of: proxy.frame(in: .global), initial: true) { oldFrame, frame in
                        guard keyboardOverlap == 0 || oldFrame.height != frame.height else { return }
                        composerBottomY = frame.maxY + keyboardOverlap
                        guard let keyboardFrameMinY else { return }
                        let overlap = composerBottomY - keyboardFrameMinY
                        keyboardOverlap = overlap > 0 ? overlap + 5 : 0
                    }
                }
            }
            .offset(y: -keyboardOverlap)
        }
        .animation(.easeInOut(duration: keyboardDuration), value: keyboardOverlap)
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillChangeFrameNotification)) {
            updateKeyboardFrame($0)
        }
        .onReceive(NotificationCenter.default.publisher(for: UIResponder.keyboardWillHideNotification)) {
            hideKeyboard($0)
        }
        .alert("Rename session", isPresented: $showRename) {
            TextField("Title", text: $renameDraft)
            Button("Rename") { model.renameSession(renameDraft) }
            Button("Cancel", role: .cancel) {}
        }
        .sheet(isPresented: $showSettings) { SettingsView() }
        .sheet(isPresented: $showModelPicker) { ModelEffortPickerSheet().presentationDetents([.medium, .large]) }
        .sheet(isPresented: $showSwarm) {
            SwarmInspectorSheet()
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
        }
        .sheet(isPresented: $showUsage) {
            SessionUsageSheet()
                .presentationDetents([.medium, .large])
                .presentationDragIndicator(.visible)
        }
        .sensoryFeedback(.impact(weight: .light), trigger: sendCount)
        .sensoryFeedback(.error, trigger: model.session.errorBanner) { $1 != nil }
    }

    private var showConnectionBanner: Bool {
        switch model.session.phase {
        case .reconnecting, .disconnected, .failed: true
        case .connected, .connecting, .elsewhere: false
        }
    }

    private func updateKeyboardFrame(_ notification: Notification) {
        guard let userInfo = notification.userInfo,
              let frame = userInfo[UIResponder.keyboardFrameEndUserInfoKey] as? CGRect else { return }
        keyboardDuration = userInfo[UIResponder.keyboardAnimationDurationUserInfoKey] as? Double ?? 0.25
        let window = UIApplication.shared.connectedScenes
            .compactMap { $0 as? UIWindowScene }
            .flatMap { $0.windows }
            .first { $0.isKeyWindow }
        let frameMinY = window?.convert(frame, from: nil).minY ?? frame.minY
        keyboardFrameMinY = frameMinY
        let overlap = composerBottomY - frameMinY
        keyboardOverlap = overlap > 0 ? overlap + 5 : 0
    }

    private func hideKeyboard(_ notification: Notification) {
        keyboardDuration = notification.userInfo?[UIResponder.keyboardAnimationDurationUserInfoKey] as? Double ?? 0.25
        keyboardFrameMinY = nil
        keyboardOverlap = 0
    }

    private var modelID: String {
        model.session.modelName ?? model.modelCatalog?.selectedModel ?? "Choose model"
    }

    private func goBack() {
        model.selectedTab = .dashboard
        UIApplication.shared.sendAction(
            #selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil
        )
    }

    private var workerTitle: String? {
        model.inspectingWorker.map { $0.label.isEmpty ? $0.shortName : $0.label }
    }
}
