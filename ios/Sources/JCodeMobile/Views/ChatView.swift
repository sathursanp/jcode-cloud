import JCodeKit
import SwiftUI
import UIKit

struct ChatView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.compactEdgePads) private var edgePads
    @State private var showSettings = false
    @State private var showModelPicker = false
    @State private var showSwarm = false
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
            header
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
                .background(Theme.mintTint)
            }
            if model.inspectingWorker == nil, showConnectionBanner {
                ConnectionBanner(phase: model.session.phase) { model.retryConnection() }
                    .padding(.bottom, 8)
            }
            if let banner = model.session.errorBanner {
                ErrorBanner(message: banner) { model.dismissError() }.padding(.bottom, 8)
            }
            if !model.session.notices.isEmpty {
                NoticeStack(notices: model.session.notices, onDismiss: model.dismissNotice)
                    .padding(.bottom, 8)
            }
            TranscriptView(
                entries: entries,
                isReasoning: model.inspectingWorker == nil && model.session.isReasoning,
                isProcessing: isProcessing,
                turnStartedAt: model.session.turnStartedAt,
                lastTurnDurationSeconds: model.session.lastTurnDurationSeconds,
                keyboardVisible: keyboardVisible,
                onSuggestion: { model.draft = $0 }
            )
            if model.inspectingWorker == nil, model.session.hasPendingInterrupts {
                QueuedInterruptChip(count: model.session.pendingInterrupts.count) { model.cancelQueuedInterrupts() }
                    .padding(.bottom, 8)
            }
            Composer(
                draft: $model.draft,
                isProcessing: isProcessing,
                isConnected: model.isConnected,
                onSend: { sendCount += 1; model.sendDraft() },
                onInterrupt: model.interrupt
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
        .sheet(isPresented: $showSettings) { SettingsView() }
        .sheet(isPresented: $showModelPicker) { ModelEffortPickerSheet().presentationDetents([.medium, .large]) }
        .sheet(isPresented: $showSwarm) { SwarmInspectorSheet().presentationDetents([.medium, .large]) }
        .sensoryFeedback(.impact(weight: .light), trigger: sendCount)
        .sensoryFeedback(.error, trigger: model.session.errorBanner) { $1 != nil }
    }

    private var showConnectionBanner: Bool {
        switch model.session.phase {
        case .reconnecting, .disconnected, .failed: true
        case .connected, .connecting: false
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

    private var header: some View {
        HStack(spacing: 8) {
            Button {
                model.selectedTab = .dashboard
                UIApplication.shared.sendAction(
                    #selector(UIResponder.resignFirstResponder), to: nil, from: nil, for: nil
                )
            } label: {
                Image(systemName: "chevron.left")
                    .font(.subheadline.weight(.semibold))
                    .foregroundStyle(Theme.textPrimary)
                    .frame(width: 36, height: 36)
                    .background(Theme.surface)
                    .clipShape(Circle())
                    .frame(width: 44, height: 44)
            }
            .buttonStyle(.plain)
            .accessibilityIdentifier("chat_back_dashboard")
            .accessibilityLabel("Dashboard")
            .contextMenu {
                Button("Dashboard", systemImage: AppTab.dashboard.symbol) { model.selectedTab = .dashboard }
                Button("Brain", systemImage: AppTab.brain.symbol) { model.selectedTab = .brain }
                Button("Graphs", systemImage: AppTab.graphs.symbol) { model.selectedTab = .graphs }
            }
            Button { showModelPicker = true } label: {
                VStack(alignment: .leading, spacing: 3) {
                    Text(workerTitle ?? model.session.sessionTitle ?? "Jcode Cloud")
                        .font(Theme.sans(16, weight: .semibold))
                        .foregroundStyle(Theme.textPrimary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                    Text(shortModelName(model.session.modelName ?? model.modelCatalog?.selectedModel ?? "Choose model"))
                        .font(Theme.mono(10))
                        .foregroundStyle(Theme.textTertiary)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityHint("Opens model and reasoning effort options")
            Spacer(minLength: 2)
            Button { showSwarm = true } label: {
                HStack(spacing: 5) {
                    Image(systemName: "point.3.connected.trianglepath.dotted")
                    Text("\(model.swarmWorkers.filter(\.alive).count)")
                        .font(Theme.mono(11, weight: .semibold))
                }
                .font(.caption.weight(.semibold))
                .foregroundStyle(model.swarmWorkers.isEmpty ? Theme.textTertiary : Theme.accent)
                .frame(minWidth: 44, minHeight: 44)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Swarm workers and todos")
            StatusPill(
                phase: model.session.phase,
                isProcessing: isProcessing,
                serverPhase: model.session.serverPhase,
                turnStartedAt: model.session.turnStartedAt
            )
            Button { showSettings = true } label: {
                Image(systemName: "ellipsis")
                    .font(.subheadline.weight(.bold))
                    .foregroundStyle(Theme.textSecondary)
                    .frame(width: 36, height: 36)
                    .background(Theme.surface)
                    .clipShape(Circle())
                    .overlay { Circle().stroke(Theme.border, lineWidth: 1) }
                    .frame(width: 44, height: 44)
            }
            .buttonStyle(PressableButtonStyle())
            .accessibilityLabel("Settings")
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 6)
        .padding(.top, edgePads.top)
        .background(alignment: .bottom) {
            ZStack(alignment: .bottom) { Theme.background; Theme.chrome; Hairline() }
                .ignoresSafeArea(edges: .top)
        }
    }

    private func shortModelName(_ name: String) -> String {
        guard let separator = name.firstIndex(of: ":"), separator != name.startIndex else { return name }
        return String(name[name.index(after: separator)...])
    }

    private var workerTitle: String? {
        model.inspectingWorker.map { $0.label.isEmpty ? $0.shortName : $0.label }
    }
}
