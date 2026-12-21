import SwiftUI

struct PolishingSettingsView: View {
    @ObservedObject var model: SettingsModel
    @ObservedObject var connection = ChatGPTConnectionModel.shared

    private var busy: Bool { model.testing || model.state.recordingState != .idle }

    private var contextNotice: String {
        let recipient = model.draft.polishProvider == "chatgpt" ? "ChatGPT" :
            (MacSettings.polishOrigin(model.draft.polishBaseURL) ?? L("the configured API service", "所设的 API 服务"))
        return L("Previews and final polishing send up to 3 matching excerpts (300 characters total) from the recording window to \(recipient). Excerpts can include unrelated text on the same line.",
                 "预览和最终润色会向 \(recipient) 发送录音窗口中最多 3 段匹配的原文（共 300 字以内），可能包含同一行里的无关文字。")
    }

    var body: some View {
        Form {
            Section {
                Toggle(L("Enable polishing · experimental", "开启润色（实验性）"), isOn: $model.draft.polishEnabled)
                Text(L("Previews and polishing send text to the selected service. After 5 seconds, the original is used.",
                       "预览和润色会将文字发送至所选服务。超过 5 秒保留原文。"))
                    .font(.callout).foregroundColor(.secondary)
            }
            Section {
                Picker(L("Polishing service", "润色服务"), selection: $model.draft.polishProvider) {
                    Text(L("API key", "API Key")).tag("api")
                    Text(L("ChatGPT plan", "ChatGPT 套餐")).tag("chatgpt")
                }.disabled(busy)
                if model.draft.polishProvider == "chatgpt" {
                    ChatGPTSettingsView(connection: connection, model: $model.draft.polishChatGPTModel, disabled: busy)
                } else {
                    TextField(L("Base URL", "接口地址"), text: $model.draft.polishBaseURL)
                    TextField(L("Model", "模型"), text: $model.draft.polishModel)
                    SecureField("API Key", text: $model.polishKey,
                                prompt: model.polishKeySaved ? Text(L("Saved · leave blank to keep", "已保存，留空不变")) : nil)
                    Text(L("Keys stay in Keychain.", "密钥存入系统钥匙串。"))
                        .font(.caption).foregroundColor(.secondary)
                }
                Toggle(isOn: $model.draft.polishReasoningEnabled) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(L("Reasoning", "推理"))
                        Text(L("Leave off for faster polishing.", "建议保持关闭，润色通常更快。"))
                            .font(.caption).foregroundColor(.secondary)
                    }
                }.disabled(busy)
                HStack {
                    Button(L("Test polishing", "测试润色")) { model.testPolish() }.disabled(model.testing)
                    if model.draft.polishProvider == "api" {
                        Button(L("Clear API key", "清除密钥")) { if let account = model.draft.polishKeyAccount { model.clearKey(account) } }.disabled(busy)
                    }
                }
            }
            Section {
                Toggle(L("Use window text for spelling", "参考窗口文字"), isOn: $model.draft.screenContextEnabled)
                    .accessibilityHint(Text(contextNotice))
                Text(contextNotice)
                    .font(.caption).foregroundColor(.secondary)
                prompts
            }
            Section {
                Toggle(L("Per-app rules", "应用规则"), isOn: $model.draft.appRulesEnabled)
                DisclosureGroup(L("Edit application rules", "编辑规则")) {
                    Text(L("One bundle ID per line, e.g. com.apple.dt.Xcode=code|SwiftUI,AppKit",
                           "每行一个应用标识，例如 com.apple.dt.Xcode=code|SwiftUI,AppKit"))
                        .font(.callout)
                    TextEditor(text: $model.draft.appRules)
                        .font(.system(.body, design: .monospaced)).frame(height: 130)
                        .accessibilityLabel(L("Per-app rules", "应用规则"))
                    Text(L("Styles and terms apply to polishing. Use code, chat, mail, markdown, default or terminal. Terminal also skips automatic Enter.",
                           "润色风格可选 code、chat、mail、markdown、default 或 terminal。terminal 还会跳过输入后的自动回车。"))
                        .font(.caption).foregroundColor(.secondary)
                }
                if (try? ApplicationRule.parse(model.draft.appRules)) == nil {
                    Label(L("Check the format and duplicate IDs.", "请检查规则格式和重复的应用标识。"),
                          systemImage: "exclamationmark.circle").foregroundColor(.red)
                }
            }
        }.formStyle(.grouped).padding(8)
    }

    private var prompts: some View {
        DisclosureGroup(L("Prompt settings", "提示词")) {
            Text(L("Selected by the main language of the transcript.", "按听写的主要语言自动选择。"))
                .font(.caption).foregroundColor(.secondary)
            promptEditor(L("Chinese", "中文"), text: $model.draft.polishPromptZH)
            promptEditor(L("English", "英文"), text: $model.draft.polishPromptEN)
            Button(L("Restore default prompts", "恢复默认提示词")) {
                model.draft.polishPromptZH = PolishDefaults.chinese
                model.draft.polishPromptEN = PolishDefaults.english
            }
        }
    }

    private func promptEditor(_ title: String, text: Binding<String>) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title).font(.headline)
            TextEditor(text: text).frame(height: 150).border(Color.secondary.opacity(0.25))
                .accessibilityLabel(title)
        }
    }
}
