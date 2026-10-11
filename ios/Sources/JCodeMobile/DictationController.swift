import AVFoundation
import Foundation
import Observation
import Speech

/// Native speech-to-text for the composer. Streams the full transcript so far through `onText`.
@MainActor
@Observable
final class DictationController {
    private(set) var isListening = false
    var errorMessage: String?

    static let accessDeniedMessage = "Microphone or speech access is off. Enable it in Settings."

    @ObservationIgnored private let recognizer: SFSpeechRecognizer?
    @ObservationIgnored private let audioEngine = AVAudioEngine()
    @ObservationIgnored private var request: SFSpeechAudioBufferRecognitionRequest?
    @ObservationIgnored private var task: SFSpeechRecognitionTask?
    @ObservationIgnored private var onText: ((String) -> Void)?
    @ObservationIgnored private var isStarting = false
    /// Bumped on every start and cancelled start, so callbacks from older sessions are ignored.
    @ObservationIgnored private var sessionToken = 0

    init(locale: Locale = .current) {
        recognizer = SFSpeechRecognizer(locale: locale) ?? SFSpeechRecognizer()
    }

    func toggle(onText: @escaping (String) -> Void) {
        if isListening || isStarting {
            stop()
        } else {
            start(onText: onText)
        }
    }

    func stop() {
        if isStarting {
            isStarting = false
            sessionToken += 1
            return
        }
        guard isListening else { return }
        isListening = false
        stopAudio()
        // Let the recognizer deliver its final result, then release it. The timeout covers a final that never arrives.
        let token = sessionToken
        Task {
            try? await Task.sleep(for: .seconds(3))
            if token == self.sessionToken { self.finishRecognition() }
        }
    }

    private func start(onText: @escaping (String) -> Void) {
        errorMessage = nil
        sessionToken += 1
        isStarting = true
        self.onText = onText
        task?.cancel()
        task = nil
        request = nil
        let token = sessionToken
        Task { await begin(token: token) }
    }

    private func begin(token: Int) async {
        let speech = await Self.requestSpeechAuthorization()
        let microphone = await Self.requestMicrophoneAuthorization()
        guard token == sessionToken else { return }
        isStarting = false
        guard speech, microphone else {
            errorMessage = Self.accessDeniedMessage
            return
        }
        guard let recognizer, recognizer.isAvailable else {
            errorMessage = "Speech recognition isn't available right now."
            return
        }
        do {
            try startRecognition(recognizer, token: token)
        } catch {
            stopAudio()
            task?.cancel()
            task = nil
            request = nil
            isListening = false
            errorMessage = "Dictation couldn't start. Try again."
        }
    }

    private func startRecognition(_ recognizer: SFSpeechRecognizer, token: Int) throws {
        let audioSession = AVAudioSession.sharedInstance()
        try audioSession.setCategory(.record, mode: .measurement, options: .duckOthers)
        try audioSession.setActive(true, options: .notifyOthersOnDeactivation)

        let request = SFSpeechAudioBufferRecognitionRequest()
        request.shouldReportPartialResults = true
        request.requiresOnDeviceRecognition = recognizer.supportsOnDeviceRecognition
        self.request = request

        let input = audioEngine.inputNode
        input.installTap(
            onBus: 0,
            bufferSize: 1024,
            format: input.outputFormat(forBus: 0),
            block: Self.tapBlock(for: request)
        )
        audioEngine.prepare()
        try audioEngine.start()
        isListening = true

        task = recognizer.recognitionTask(
            with: request,
            resultHandler: Self.resultHandler(token: token, owner: self)
        )
    }

    private func handleRecognition(token: Int, text: String?, isFinal: Bool, failed: Bool) {
        guard token == sessionToken else { return }
        if let text { onText?(text) }
        if failed {
            if isListening {
                isListening = false
                stopAudio()
                errorMessage = "Dictation stopped. Try again."
            }
            finishRecognition()
        } else if isFinal {
            finishRecognition()
        }
    }

    private func finishRecognition() {
        task?.cancel()
        task = nil
        request = nil
        onText = nil
        isListening = false
        stopAudio()
    }

    private func stopAudio() {
        if audioEngine.isRunning { audioEngine.stop() }
        audioEngine.inputNode.removeTap(onBus: 0)
        request?.endAudio()
        try? AVAudioSession.sharedInstance().setActive(false, options: .notifyOthersOnDeactivation)
    }

    private static func requestSpeechAuthorization() async -> Bool {
        if SFSpeechRecognizer.authorizationStatus() == .authorized { return true }
        let status: SFSpeechRecognizerAuthorizationStatus = await withCheckedContinuation { continuation in
            SFSpeechRecognizer.requestAuthorization { continuation.resume(returning: $0) }
        }
        return status == .authorized
    }

    private static func requestMicrophoneAuthorization() async -> Bool {
        if AVAudioApplication.shared.recordPermission == .granted { return true }
        return await withCheckedContinuation { continuation in
            AVAudioApplication.requestRecordPermission { continuation.resume(returning: $0) }
        }
    }

    /// Built outside the main actor: the tap runs on the audio thread.
    nonisolated private static func tapBlock(for request: SFSpeechAudioBufferRecognitionRequest) -> AVAudioNodeTapBlock {
        { buffer, _ in request.append(buffer) }
    }

    /// Built outside the main actor: recognizer callbacks arrive on a background queue.
    nonisolated private static func resultHandler(
        token: Int,
        owner: DictationController
    ) -> @Sendable (SFSpeechRecognitionResult?, Error?) -> Void {
        { [weak owner] result, error in
            let text = result?.bestTranscription.formattedString
            let isFinal = result?.isFinal ?? false
            let failed = error != nil
            Task { @MainActor in
                owner?.handleRecognition(token: token, text: text, isFinal: isFinal, failed: failed)
            }
        }
    }
}
