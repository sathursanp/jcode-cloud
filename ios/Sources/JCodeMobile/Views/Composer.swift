import PhotosUI
import SwiftUI

/// Chat composer: one rounded card holding the attachment strip, the field and a control row
/// (+, model pill, dictation, send). Slash suggestions sit directly above the card.
struct Composer: View {
    @FocusState private var isFocused: Bool
    @State private var photoItems: [PhotosPickerItem] = []
    @State private var showFileImporter = false

    @Binding var draft: String
    let isProcessing: Bool
    let canSend: Bool
    let attachments: [DraftAttachment]
    /// Slash commands matching the draft, from `AppModel.slashSuggestions`.
    let suggestions: [ComposerCommand]
    /// Raw model id; the pill derives its display name and tier from it.
    let modelID: String
    let effort: String?
    let dictation: DictationController
    let onModelTap: () -> Void
    let onSend: () -> Void
    let onInterrupt: () -> Void
    let onAddFile: (Data, String, String) -> Void
    let onRemoveAttachment: (UUID) -> Void
    let onRetryAttachment: (UUID) -> Void

    private static let cardRadius: CGFloat = 28
    /// Gap between the card and the keyboard, or the home indicator when the keyboard is down.
    private static let bottomGap: CGFloat = 10

    private var hasContent: Bool {
        !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !attachments.isEmpty
    }

    private var sendMode: ComposerSendButton.Mode {
        guard isProcessing else { return .send }
        return hasContent ? .queue : .stop
    }

    private var sendEnabled: Bool { sendMode == .stop || canSend }

    var body: some View {
        VStack(spacing: 8) {
            if !suggestions.isEmpty { suggestionList }
            if let dictationError = dictation.errorMessage {
                Text(dictationError)
                    .font(Theme.sans(12))
                    .foregroundStyle(Theme.error)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 4)
            }
            card
        }
        .padding(.horizontal, 16)
        .padding(.top, 8)
        .padding(.bottom, Self.bottomGap)
        .background(alignment: .top) {
            Theme.background.ignoresSafeArea(edges: .bottom)
        }
        .onChange(of: photoItems) { _, items in
            guard !items.isEmpty else { return }
            photoItems = []
            let add = onAddFile
            Task {
                for file in await ComposerImport.photos(items) {
                    add(file.data, file.filename, file.mimeType)
                }
            }
        }
    }

    private var card: some View {
        let shape = RoundedRectangle(cornerRadius: Self.cardRadius, style: .continuous)
        return VStack(spacing: 0) {
            if !attachments.isEmpty {
                ComposerAttachmentStrip(
                    attachments: attachments,
                    onRemove: onRemoveAttachment,
                    onRetry: onRetryAttachment
                )
            }
            messageField
            controlRow
                .padding(.bottom, 6)
        }
        .padding(.horizontal, 12)
        .background(Theme.surfaceElevated, in: shape)
        .overlay { shape.strokeBorder(Theme.border, lineWidth: 1) }
        .fileImporter(
            isPresented: $showFileImporter,
            allowedContentTypes: [.item],
            allowsMultipleSelection: true
        ) { result in
            guard case .success(let urls) = result else { return }
            let add = onAddFile
            Task {
                for file in await ComposerImport.files(urls) {
                    add(file.data, file.filename, file.mimeType)
                }
            }
        }
    }

    private var messageField: some View {
        TextField(isProcessing ? "Queue a message…" : "Type / for commands", text: $draft, axis: .vertical)
            .lineLimit(1...6)
            .font(Theme.sans(17))
            .foregroundStyle(Theme.textPrimary)
            .tint(Theme.accent)
            .focused($isFocused)
            .accessibilityIdentifier("composer_field")
            .padding(.horizontal, 6)
            .padding(.top, 16)
            // Controls keep a 44 pt hit frame around 36 pt visuals (4 pt each side), so the
            // field-to-visual gap is 6 + 4 = 10 pt.
            .padding(.bottom, 6)
    }

    private var controlRow: some View {
        HStack(spacing: 8) {
            ComposerPlusMenu(
                photoItems: $photoItems,
                onFiles: { showFileImporter = true },
                onCommand: insertCommand
            )
            ComposerModelPill(modelID: modelID, effort: effort, action: onModelTap)
            Spacer(minLength: 0)
            ComposerMicButton(isListening: dictation.isListening, action: toggleDictation)
            ComposerSendButton(mode: sendMode, enabled: sendEnabled, action: sendTapped)
        }
    }

    private var suggestionList: some View {
        let shape = RoundedRectangle(cornerRadius: Theme.Radius.large, style: .continuous)
        let rows = VStack(spacing: 0) {
            ForEach(suggestions) { command in
                Button { insertCommand(command) } label: {
                    HStack(spacing: 8) {
                        Text(command.name)
                            .font(Theme.mono(14, weight: .medium))
                            .foregroundStyle(Theme.textPrimary)
                        Text(command.hint)
                            .font(Theme.sans(13))
                            .foregroundStyle(Theme.textSecondary)
                            .lineLimit(1)
                        Spacer(minLength: 0)
                    }
                    .padding(.horizontal, 14)
                    .frame(minHeight: 44)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel(command.name)
                .accessibilityHint(command.hint)
            }
        }
        // Short lists size to their rows; longer ones scroll inside 4.5 rows (44 pt each), so the cut-off row hints at more.
        return ViewThatFits(in: .vertical) {
            rows
            ScrollView(.vertical) { rows }
                .scrollIndicators(.visible)
        }
        .frame(maxHeight: 198)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Theme.surfaceElevated, in: shape)
        .overlay { shape.strokeBorder(Theme.border, lineWidth: 1) }
    }

    private func insertCommand(_ command: ComposerCommand) {
        draft = command.name + " "
        isFocused = true
    }

    /// Dictation appends to whatever was typed before it started.
    private func toggleDictation() {
        let base: String
        if draft.isEmpty || draft.hasSuffix(" ") || draft.hasSuffix("\n") {
            base = draft
        } else {
            base = draft + " "
        }
        let target = $draft
        dictation.toggle { transcript in
            target.wrappedValue = base + transcript
        }
    }

    private func sendTapped() {
        if sendMode == .stop {
            onInterrupt()
        } else {
            onSend()
        }
    }
}
