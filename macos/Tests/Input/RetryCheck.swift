import AppKit
import AVFoundation

// Dependencies are inert: no microphone, permissions, credentials or real input.
enum RecognitionProvider { case doubao, volcengine, deepgram; var rawValue: String { "synthetic" } }
struct ApplicationRule { var style = "default" }
struct MacSettings {
    var polishKeyAccount: String? { nil }
    var appRulesEnabled = false
    func rule(for bundle: String?) -> ApplicationRule? { nil }
    var provider: RecognitionProvider = .doubao; var polishEnabled = false; var inputMethod = "clipboard"; var microphoneID = "" }
@MainActor final class SettingsStore { static let shared = SettingsStore(); var value = MacSettings() }
enum PolishPolicy { static func credential(settings: MacSettings, apiKey: @autoclosure () -> String?) -> String { apiKey() ?? "" } }
enum SecretStore { static func load(_ key: String) -> String? { nil } }
enum ASRParamsStore { static var available = false; static func load() -> Int? { available ? 1 : nil }; static func clear() {} }
enum AVCaptureDevice {
    enum Status { case authorized, notDetermined }
    static func authorizationStatus(for type: AVMediaType) -> Status { .authorized }
    static func requestAccess(for type: AVMediaType, completionHandler: @escaping (Bool) -> Void) { completionHandler(true) }
}
func L(_ english: String, _ chinese: String) -> String { english }
struct Shortcut { var keyCode: UInt16; var modifiers: Int }
struct InputTarget {
    enum Focus { case ready(InputTarget), unavailable, window, notEditable }
    struct Scope: Equatable { let window: Int }
    static var available = true
    static func scope() -> Scope? { Scope(window: 1) }
    static func readFocus() -> Focus { available ? .ready(InputTarget()) : .unavailable }
    static func capture() -> InputTarget? { available ? InputTarget() : nil }
}
@MainActor final class PasteHelper {
    var allowFollowup: () -> Bool = { true }
    var diagnostic = "Synthetic delivery diagnostic"
    var usedClipboard = false
    var failureMessage: String? { Self.failImmediately ? "Synthetic target unavailable" : nil }
    static var events: [String] = []
    static var pending: ((Bool) -> Void)?
    static var failImmediately = false
    static var targetAvailable = false
    func cancel() {}
    func deliver(_ text: String, target: InputTarget?, method: String, sendEnter: Bool = false, completion: @escaping (Bool) -> Void) {
        Self.targetAvailable = target != nil
        Self.events.append("paste"); Self.pending = completion
        if Self.failImmediately { completion(false) }
    }
    static func sendShortcut(_ shortcut: Shortcut) { events.append("enter") }
}
final class AudioCaptureManager {
    static var starts = 0
    var onAudioData: ((Data) -> Void)?; var onRMS: ((Double) -> Void)?; var onError: (() -> Void)?
    func startCapture(deviceID: String) throws { Self.starts += 1 }
    func stopCapture() {}
}
@MainActor final class OverlayPanel { var isVisible = false; func showOverlay() { isVisible = true }; func hideOverlay() { isVisible = false } }
final class HotkeyManager {
    var interceptsInput = false
    enum HotkeyEvent { case start, stop, cancel, enter, prime, discard }
    var onHotkeyEvent: ((HotkeyEvent) -> Void)?
    func setEscapeHandlingEnabled(_ enabled: Bool, recording: Bool = false, interceptKeys: Bool? = nil) { interceptsInput = interceptKeys ?? recording }
    func start() {}
}
@MainActor final class PolishCoordinator {
    func hasCachedResult(for text: String) -> Bool { false }
    var onPreview: ((String, Bool) -> Void)?; var onProgress: ((String) -> Void)?
    func begin(settings: MacSettings, key: String) {}
    func update(text: String, speaking: Bool) {}
    func prepareFinal(text: String) {}
    func useOriginal() {}
    func cancel() {}
    static var holdFinal = false
    static var pending: ((String, Bool) -> Void)?
    func finish(text: String, completion: @escaping (String, Bool) -> Void) {
        if Self.holdFinal { Self.pending = completion } else { completion(text, false) }
    }
}
protocol ASRTransport: AnyObject {
    var onOpen: (() -> Void)? { get set }; var onResult: ((String) -> Void)? { get set }
    var onFinish: (() -> Void)? { get set }; var onAudioDrained: (() -> Void)? { get set }
    var onError: (() -> Void)? { get set }; var onAuthError: (() -> Void)? { get set }
    func sendAudio(_ data: Data); func finishSending(); func disconnect()
}
class DoubaoASRClient: ASRTransport {
    var failureDiagnostic = "Synthetic transport diagnostic"
    var isServiceLimited = false
    var audio = Data()
    static var latest: DoubaoASRClient?
    static var openImmediately = true
    init() { Self.latest = self }
    var onOpen: (() -> Void)?; var onResult: ((String) -> Void)?; var onFinish: (() -> Void)?
    var onAudioDrained: (() -> Void)?; var onError: (() -> Void)?; var onAuthError: (() -> Void)?
    func sendAudio(_ data: Data) { audio.append(data) }; func finishSending() {}; func disconnect() {}
    func connect(params: Int) { if Self.openImmediately { onOpen?() } }
}
final class APIASRClient: DoubaoASRClient {
    init(provider: RecognitionProvider) {}
    func connect(apiKey: String) { fatalError("Network must not be used") }
}
final class PersonalDataStore {
    static let shared = PersonalDataStore()
    func record(original: String, output: String, polished: Bool) throws -> String? { UUID().uuidString }
    func saveTimings(_ id: String?, values: [String: Double]) throws {}
    func status(_ id: String?, _ value: String) throws {}
}

@main struct RetryCheck {
    @MainActor static func main() {
        // Keep run-loop waits bounded even when the only pending work is on GCD.
        let wake = Timer(timeInterval: 0.01, repeats: true) { _ in }
        RunLoop.current.add(wake, forMode: .default)
        defer { wake.invalidate() }
        func wait() { RunLoop.current.run(until: Date().addingTimeInterval(3.2)) }
        func waitForDelivery() {
            let deadline = Date().addingTimeInterval(8)
            while PasteHelper.events.isEmpty && Date() < deadline {
                RunLoop.current.run(until: Date().addingTimeInterval(0.01))
            }
        }
        let state = AppState(); state.lastTranscript = "synthetic"
        let manager = TranscriptionManager(appState: state, overlayPanel: OverlayPanel(), hotkeyManager: HotkeyManager())
        manager.retryLast(); manager.retryLast(); manager.finishWithEnter()
        precondition(state.inputPending && !manager.canInstallUpdate)
        precondition(PasteHelper.events.isEmpty, "No Enter during countdown")
        waitForDelivery()
        precondition(PasteHelper.events == ["paste"], "Repeated clicks must deliver once")
        precondition(state.inputPending, "Keep ownership until delivery completes")
        manager.retryLast(); manager.finishWithEnter(); manager.startRecording()
        precondition(PasteHelper.events == ["paste"])
        PasteHelper.pending?(true)
        precondition(!state.inputPending)
        manager.finishWithEnter()
        precondition(PasteHelper.events == ["paste", "enter"], "Standalone Enter works after delivery")

        manager.retryLast(); manager.cancel()
        precondition(!state.inputPending)
        PasteHelper.events = []
        manager.retryLast()
        waitForDelivery()
        precondition(PasteHelper.events == ["paste"], "Cancelled countdown must not fire in a new retry: \(PasteHelper.events)")
        let oldCompletion = PasteHelper.pending
        manager.cancel(); manager.retryLast()
        oldCompletion?(false)
        precondition(state.inputPending, "Old completion must not release the new retry")
        manager.cancel()
        wait()
        precondition(PasteHelper.events == ["paste"])
        print("PASS: retry single delivery, pending Enter suppression, cancellation and stale completion isolation; no real input")
        ASRParamsStore.available = true; InputTarget.available = false; PasteHelper.failImmediately = true
        let radioState = AppState()
        let radioHotkey = HotkeyManager()
        let radioOverlay = OverlayPanel()
        let radioManager = TranscriptionManager(appState: radioState, overlayPanel: radioOverlay,
            hotkeyManager: radioHotkey, radioResultDuration: 0.2)
        let microphoneStarts = AudioCaptureManager.starts
        InputTarget.available = true; PasteHelper.failImmediately = false
        let ordinaryBaseline = PasteHelper.events.count
        radioManager.startRadio(Data([1, 2]), displayOnly: false)
        precondition(!radioHotkey.interceptsInput, "Radio standby must not consume normal typing")
        DoubaoASRClient.latest?.onResult?("synthetic radio dictation")
        RunLoop.current.run(until: Date().addingTimeInterval(0.05))
        radioManager.finishRadio(); DoubaoASRClient.latest?.onFinish?()
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        precondition(PasteHelper.events.count == ordinaryBaseline + 1 && PasteHelper.events.last == "paste")
        precondition(PasteHelper.targetAvailable && radioState.inputPending)
        precondition(AudioCaptureManager.starts == microphoneStarts, "Radio input must not open a microphone")
        PasteHelper.pending?(true)
        precondition(!radioState.inputPending && !radioOverlay.isVisible)
        InputTarget.available = false; PasteHelper.failImmediately = true
        print("PASS: radio dictation delivers once through ordinary target input, without Enter or microphone capture")
        let pasteBeforeRadio = PasteHelper.events.count
        radioManager.startRadio(Data([1, 2]), displayOnly: true)
        precondition(!radioHotkey.interceptsInput, "Background radio calls must not intercept ordinary typing")
        radioManager.receiveRadio(Data([3, 4]))
        let radioTransport = DoubaoASRClient.latest!
        precondition(radioTransport.audio == Data([1, 2, 3, 4]), "Radio audio must reach the selected ASR in order")
        precondition(AudioCaptureManager.starts == microphoneStarts, "Radio ASR must never open the ordinary microphone")
        radioTransport.onResult?("synthetic radio text")
        RunLoop.current.run(until: Date().addingTimeInterval(0.05))
        radioManager.finishRadio()
        radioTransport.onFinish?()
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        precondition(radioState.lastTranscript == "synthetic radio text" && PasteHelper.events.count == pasteBeforeRadio,
                     "Explicit display-only radio mode must retain text without sending paste or Enter")
        precondition(radioOverlay.isVisible)
        RunLoop.current.run(until: Date().addingTimeInterval(0.25))
        precondition(!radioOverlay.isVisible && radioState.lastTranscript == "synthetic radio text",
                     "Successful radio result must auto-hide without deleting Recent text")
        radioManager.startRadio(Data([1, 2]), displayOnly: true)
        DoubaoASRClient.latest?.onResult?("second synthetic radio text")
        RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        radioManager.finishRadio(); DoubaoASRClient.latest?.onFinish?()
        RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        radioManager.startRadio(Data([3, 4]), displayOnly: true)
        RunLoop.current.run(until: Date().addingTimeInterval(0.25))
        precondition(radioState.isRecording && radioOverlay.isVisible,
                     "An old result's dismiss timer must not cancel the next call")
        radioManager.cancel()
        radioManager.voiceTest()
        DoubaoASRClient.latest?.onResult?("synthetic voice test")
        RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        DoubaoASRClient.latest?.onFinish?()
        RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        precondition(!radioOverlay.isVisible && radioState.previewText == "synthetic voice test",
                     "The explicit voice test must hide its overlay on completion")
        print("PASS: radio result auto-dismiss, retained Recent text, next-call isolation and voice-test overlay cleanup")
        print("PASS: radio pre-roll and chunks use existing ASR without opening a microphone or pasting text")
        var limitPauses = 0
        radioManager.onRecognitionLimited = { limitPauses += 1 }
        radioManager.startRadio(Data([1, 2]), displayOnly: true)
        let limitedTransport = DoubaoASRClient.latest!
        limitedTransport.isServiceLimited = true
        limitedTransport.onError?()
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        precondition(limitPauses == 1 && radioState.recordingState == .idle && !radioState.inputPending)
        precondition(radioState.errorMessage?.contains("rate limited") == true)
        print("PASS: service limit pauses the radio session without paste, retry or clearing login")
        let failureState = AppState(), failureOverlay = OverlayPanel(), failureHotkey = HotkeyManager()
        let failureManager = TranscriptionManager(appState: failureState, overlayPanel: failureOverlay, hotkeyManager: failureHotkey)
        failureManager.start(); failureHotkey.onHotkeyEvent?(.start)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        precondition(failureState.isRecording)
        DoubaoASRClient.latest?.onResult?("synthetic recognized words")
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        failureHotkey.onHotkeyEvent?(.stop)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        DoubaoASRClient.latest?.onFinish?()
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        precondition(failureState.lastTranscript == "synthetic recognized words")
        precondition(failureOverlay.isVisible && failureState.transcriptionText == failureState.lastTranscript,
                     "Failed input after the stop shortcut must keep the recognized text visible")
        precondition(failureState.errorMessage != nil && !failureState.inputPending)
        InputTarget.available = true; PasteHelper.failImmediately = false
        PasteHelper.pending = nil
        failureManager.retryLast()
        let retryDeadline = Date().addingTimeInterval(8)
        while PasteHelper.pending == nil && Date() < retryDeadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.01))
        }
        precondition(PasteHelper.pending != nil, "The retry countdown must reach delivery before completing it")
        PasteHelper.pending?(true)
        precondition(!failureOverlay.isVisible && failureState.errorMessage == nil && !failureState.inputPending,
                     "Successful retry must clear the retained failure overlay")
        failureHotkey.onHotkeyEvent?(.start)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        DoubaoASRClient.latest?.onResult?("synthetic partial words")
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        failureHotkey.onHotkeyEvent?(.stop)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        let attempts = PasteHelper.events.count
        DoubaoASRClient.latest?.onError?()
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        precondition(failureOverlay.isVisible && failureState.transcriptionText == "synthetic partial words"
                     && failureState.lastTranscript == "synthetic partial words" && PasteHelper.events.count == attempts,
                     "Recognition failure after stopping must retain incomplete text without pasting it")
        failureManager.cancel()
        print("PASS: start/stop shortcut with unavailable target retains text and shows visible delivery failure; no real input")
        let cancelledState = AppState(), cancelledHotkey = HotkeyManager()
        let cancelledManager = TranscriptionManager(appState: cancelledState, overlayPanel: OverlayPanel(), hotkeyManager: cancelledHotkey)
        cancelledManager.start()
        cancelledHotkey.onHotkeyEvent?(.start)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        let oldTransport = DoubaoASRClient.latest!
        cancelledState.overlayStatus = "Preview ready · finish to input"
        cancelledHotkey.onHotkeyEvent?(.stop)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        precondition(cancelledState.recordingState == .stopping)
        precondition(cancelledState.overlayStatus.isEmpty, "A stale listening preview must not hide the stopping cancellation hint")
        cancelledHotkey.onHotkeyEvent?(.cancel)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        precondition(cancelledState.recordingState == .idle && !cancelledState.inputPending)
        cancelledHotkey.onHotkeyEvent?(.start)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        let pasteCount = PasteHelper.events.count
        oldTransport.onResult?("discarded words"); oldTransport.onFinish?(); oldTransport.onError?()
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        precondition(cancelledState.isRecording && cancelledState.transcriptionText.isEmpty && cancelledState.errorMessage == nil,
                     "Cancelled recognition callbacks must not mutate a new recording")
        precondition(PasteHelper.events.count == pasteCount, "Cancelled text must never be pasted")
        cancelledManager.cancel()
        print("PASS: cancelled finalization immediately allows another recording and rejects stale ASR callbacks")
        let recoveredState = AppState(), recoveredHotkey = HotkeyManager(), recoveredOverlay = OverlayPanel()
        let recoveredManager = TranscriptionManager(appState: recoveredState, overlayPanel: recoveredOverlay, hotkeyManager: recoveredHotkey)
        recoveredManager.start()
        InputTarget.available = false
        recoveredHotkey.onHotkeyEvent?(.prime)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        recoveredHotkey.onHotkeyEvent?(.start)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        recoveredHotkey.onHotkeyEvent?(.discard)
        InputTarget.available = true
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        DoubaoASRClient.latest?.onResult?("synthetic first activation words")
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        recoveredHotkey.onHotkeyEvent?(.stop)
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        DoubaoASRClient.latest?.onFinish?()
        RunLoop.current.run(until: Date().addingTimeInterval(0.1))
        PasteHelper.pending?(true)
        precondition(PasteHelper.targetAvailable, "A primed session must use the recovered target on its first recording: state=\(recoveredState.recordingState), diagnostic=\(recoveredState.inputDiagnostic), last=\(recoveredState.lastTranscript)")
        precondition(recoveredState.inputDiagnostic.contains("capture=recovered"))
        precondition(recoveredState.inputSent && recoveredOverlay.isVisible && !recoveredState.inputPending)
        recoveredHotkey.onHotkeyEvent?(.start)
        RunLoop.current.run(until: Date().addingTimeInterval(0.85))
        precondition(recoveredState.isRecording && recoveredOverlay.isVisible && !recoveredState.inputSent,
                     "The previous result must not hide a new recording")
        recoveredManager.cancel()
        print("PASS: actual transcription controller preserves focus recovery across prime/start and reports its capture diagnostic; no real input")
        func pump() { RunLoop.current.run(until: Date().addingTimeInterval(0.08)) }
        for phase in ["starting", "recording", "stopping", "polishing", "delivery"] {
            DoubaoASRClient.openImmediately = phase != "starting"
            PolishCoordinator.holdFinal = phase == "polishing"
            PolishCoordinator.pending = nil
            let state = AppState(), overlay = OverlayPanel(), hotkey = HotkeyManager()
            let controller = TranscriptionManager(appState: state, overlayPanel: overlay, hotkeyManager: hotkey)
            controller.start(); hotkey.onHotkeyEvent?(.start); pump()
            let oldClient = DoubaoASRClient.latest!
            if phase != "starting" { oldClient.onResult?("cancelled utterance"); pump() }
            if ["stopping", "polishing", "delivery"].contains(phase) { hotkey.onHotkeyEvent?(.stop); pump() }
            if ["polishing", "delivery"].contains(phase) { oldClient.onFinish?(); pump() }
            precondition(phase == "delivery" ? state.inputPending : state.recordingState != .idle)
            let lateResult = oldClient.onResult, lateFinish = oldClient.onFinish
            let latePolish = PolishCoordinator.pending, lateDelivery = PasteHelper.pending
            let attempts = PasteHelper.events.count
            hotkey.onHotkeyEvent?(.cancel); pump()
            precondition(state.recordingState == .idle && !state.inputPending && !overlay.isVisible && state.transcriptionText.isEmpty,
                         "Escape cancellation must reset every active phase and dismiss the overlay: \(phase)")
            DoubaoASRClient.openImmediately = true
            hotkey.onHotkeyEvent?(.start); pump()
            precondition(state.isRecording, "A fresh recording must start immediately after cancellation")
            lateResult?("stale text"); lateFinish?(); latePolish?("stale polish", true); lateDelivery?(false); pump()
            precondition(state.isRecording && state.transcriptionText.isEmpty && PasteHelper.events.count == attempts,
                         "Cancelled callbacks must not deliver text or disturb the new recording: \(phase)")
            controller.cancel()
        }
        print("PASS: cancel during starting, recording, stopping, polishing and delivery; immediate restart and stale callback isolation")

    }
}
