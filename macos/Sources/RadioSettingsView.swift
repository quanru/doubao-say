import SwiftUI

struct RadioSettingsView: View {
    @ObservedObject var model: SettingsModel
    @State private var inputs: [AudioInputDevice] = []
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Toggle(L("Walkie-talkie (AIOC)", "对讲机（AIOC）"), isOn: $model.draft.aiocEnabled)
            if model.draft.aiocEnabled { GroupBox { controls } }
        }.onAppear { if model.draft.aiocEnabled { inputs = RadioReceiver.inputs } }
            .onChange(of: model.draft.aiocEnabled) { enabled in
                if enabled { inputs = RadioReceiver.inputs }
            }
    }
    private var controls: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(L("Standby resumes on reconnect. Hold PTT to speak. Detected speech goes to your recognition service. Receive only.", "连接后自动待机，只收不发。按住 PTT 说话，语音会上传至识别服务。"))
            Picker(L("Radio audio input", "对讲机音频输入"), selection: $model.draft.aiocDeviceID) {
                Text(L("One connected AIOC · automatic", "自动选择唯一连接的 AIOC")).tag("")
                ForEach(inputs) { Text($0.name).tag($0.id) }
                if !model.draft.aiocDeviceID.isEmpty && !inputs.contains(where: { $0.id == model.draft.aiocDeviceID }) {
                    Text(L("Saved AIOC · disconnected", "已保存的 AIOC · 未连接")).tag(model.draft.aiocDeviceID)
                }
            }
            Toggle(L("Enter text into the current window", "将文字输入当前窗口"), isOn: $model.draft.aiocAutoInput)

            Text(L("When off, copy text manually.", "关闭后可手动复制。"))
                .font(.caption).foregroundColor(.secondary)
            HStack {
                Text(L("Speech threshold", "声音检测阈值"))
                Slider(value: $model.draft.aiocThreshold, in: 0.001...0.2, step: 0.001)
                Text(String(format: "%.3f", model.draft.aiocThreshold)).monospacedDigit()
            }
            Text(L("1.2 seconds of silence ends the call. Calls over 60 seconds or received while busy are skipped.",
                   "静音 1.2 秒结束。忙碌时跳过新呼叫，超出 60 秒的呼叫会丢弃。"))
                .font(.caption).foregroundColor(.secondary)
            HStack {
                if !model.aiocListening {
                    Button(L("Retry connection", "重新连接")) {
                        if model.saveIfNeeded() { model.toggleRadio?() }
                    }.disabled(model.testing || model.capturing || model.state.recordingState != .idle || model.state.inputPending)
                }
                Button(L("Refresh devices", "刷新设备")) { inputs = RadioReceiver.inputs }
            }
            if !model.aiocStatus.isEmpty { Text(model.aiocStatus).font(.callout).fixedSize(horizontal: false, vertical: true) }
        }.padding(8).frame(maxWidth: .infinity, alignment: .leading)
    }
}
