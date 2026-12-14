# Doubao Say 1.11.0

## English

- Custom polishing services now require HTTPS except on loopback. Saved API keys are scoped to the service origin. After upgrading, re-enter your polishing key once for the intended service.
- On Linux, Automatic input delivers text to the focused input field and keeps it on the clipboard if focus changes. You can also keep a clipboard copy after dictation or keep the microphone ready between recordings.
- Linux and macOS have a four-step setup flow, reorganized preferences and clearer feedback during dictation and delivery.
- Optional window context helps polishing preserve names and technical terms, including Mandarin words with similar pronunciations. Speech evaluation has been removed.
- On Linux, Fcitx5 hotwords can help recognition and spelling when enabled. Polishing preserves the original dictation when an edit appears to answer a question instead of transcribing it.
- Verify downloaded packages against SHA256SUMS.

---

## 简体中文

- 自定义润色服务除本机回环地址外必须使用 HTTPS。密钥按服务地址分别保存。升级后请为所用服务重新输入一次润色密钥。
- Linux 的自动输入模式会将文字送到当前输入框，失焦时把结果保留在剪贴板。也可以选择在输入后额外复制一份，或让麦克风在两次听写之间保持就绪。
- Linux 和 macOS 更新了四步设置流程、偏好设置和听写状态提示。
- 可选的窗口上下文可以帮助润色保留人名和技术术语，支持匹配发音相近的普通话词语。已移除语音评测功能。
- Linux 可按需启用 Fcitx5 热词来辅助识别和拼写。润色结果如果像是在回答问题，会保留原始听写内容。
- 可使用 SHA256SUMS 校验下载的安装包。
