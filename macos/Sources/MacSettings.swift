import Foundation
import Darwin

enum RecognitionProvider: String, Codable, CaseIterable {
    case doubao, volcengine, deepgram
    var name: String {
        switch self {
        case .doubao: return L("Doubao account", "豆包账号")
        case .volcengine: return L("Volcengine official API", "火山引擎官方 API")
        case .deepgram: return L("Deepgram Nova-3 (English)", "Deepgram Nova-3（英语）")
        }
    }
}

struct Shortcut: Codable, Equatable {
    var keyCode: UInt16 = 49
    // Portable flags: control=1, option=2, command=4, shift=8, fn=16.
    var modifiers: Int = 3
    var label: String {
        let names: [UInt16: String] = [49: "Space", 36: "↩", 53: "Esc", 51: "⌫", 48: "⇥",
            122: "F1", 120: "F2", 99: "F3", 118: "F4", 96: "F5", 97: "F6", 98: "F7", 100: "F8", 101: "F9",
            126: "↑", 125: "↓", 123: "←", 124: "→", 59: "⌃", 58: "⌥", 55: "⌘", 56: "⇧", 63: "fn"]
        let letters: [UInt16: String] = [0: "A", 1: "S", 2: "D", 3: "F", 4: "H", 5: "G", 6: "Z", 7: "X", 8: "C", 9: "V", 11: "B", 12: "Q", 13: "W", 14: "E", 15: "R", 16: "Y", 17: "T", 31: "O", 32: "U", 34: "I", 35: "P", 37: "L", 38: "J", 40: "K", 45: "N", 46: "M"]
        return [(1, "⌃"), (2, "⌥"), (4, "⌘"), (8, "⇧"), (16, "fn")]
            .filter { modifiers & $0.0 != 0 }.map { $0.1 }.joined()
            + (names[keyCode] ?? letters[keyCode] ?? "Key \(keyCode)")
    }
}

struct MacSettings: Codable, Equatable {
    var version = 1
    var onboardingComplete = false
    var provider: RecognitionProvider = .doubao
    var shortcut = Shortcut()
    var holdMilliseconds = 350
    var doubleMilliseconds = 300
    var doubleEnter = true
    var inputMethod = "auto"
    var microphoneID = ""
    var waveformStyle = "bars"
    var reducedMotion = false
    var autostart = false
    var polishEnabled = false
    var polishReasoningEnabled = false
    var screenContextEnabled = false
    var appRulesEnabled = false
    var appRules = """
    com.apple.Terminal=terminal
    com.googlecode.iterm2=terminal
    com.mitchellh.ghostty=terminal
    com.microsoft.VSCode=code
    com.apple.dt.Xcode=code
    com.tencent.xinWeChat=chat
    com.electron.lark=chat
    com.apple.mail=mail
    md.obsidian=markdown
    """
    var polishProvider = "api"
    var polishChatGPTModel = ""
    var polishBaseURL = "https://api.deepseek.com"
    var polishModel = "deepseek-flash"
    var polishPromptZH = PolishDefaults.chinese
    var polishPromptEN = PolishDefaults.english
    var vibekeyEnabled = false
    var aiocDeviceID = ""
    var aiocEnabled = false
    var aiocAutoInput = true
    var aiocThreshold = 0.012
    var vibekeyRecord: Shortcut? = nil
    var vibekeyEnter: Shortcut? = nil
    var vibekeyCancel: Shortcut? = nil
    var dialClockwise = Shortcut(keyCode: 125, modifiers: 0)
    var dialCounterclockwise = Shortcut(keyCode: 126, modifiers: 0)
    var dialPress = Shortcut(keyCode: 51, modifiers: 4)

    /// Keychain accounts are distinct for each scheme, host and effective port.
    var polishKeyAccount: String? {
        Self.polishOrigin(polishBaseURL).map { "polish-api-key:" + $0 }
    }

    static func polishOrigin(_ base: String) -> String? {
        guard base.count <= 2048, !base.contains(where: { $0.isWhitespace || $0.isNewline || $0 == "\\" }),
              let parts = URLComponents(string: base), let scheme = parts.scheme?.lowercased(),
              ["http", "https"].contains(scheme), let rawHost = parts.percentEncodedHost?.lowercased(),
              !rawHost.isEmpty, !rawHost.contains("%"), parts.user == nil, parts.password == nil,
              parts.query == nil, parts.fragment == nil, parts.url != nil else { return nil }
        let host = rawHost.trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
        let authority = host.contains(":") ? "[" + host + "]" : host
        let port = parts.port ?? (scheme == "https" ? 443 : 80)
        guard (1...65535).contains(port),
              let start = base.range(of: "://"),
              base[start.upperBound...].prefix(while: { $0 != "/" }).lowercased()
                == authority + (parts.port.map { ":" + String($0) } ?? "") else { return nil }
        if scheme == "http" && host != "localhost" {
            var v4 = in_addr(), v6 = in6_addr()
            let localV4 = inet_pton(AF_INET, host, &v4) == 1 && UInt32(bigEndian: v4.s_addr) >> 24 == 127
            let localV6 = inet_pton(AF_INET6, host, &v6) == 1 && withUnsafeBytes(of: v6) { bytes in
                bytes.dropLast().allSatisfy { $0 == 0 } && bytes.last == 1
            }
            guard localV4 || localV6 else { return nil }
        }
        return scheme + "://" + authority + ":" + String(port)
    }

    func validate() throws {
        guard aiocDeviceID.count <= 256, !aiocDeviceID.contains(where: { $0.isNewline || $0 == "\0" }),
              aiocThreshold.isFinite, (0.001...0.2).contains(aiocThreshold) else { throw SettingsError.invalid }
        _ = try ApplicationRule.parse(appRules)
        guard version == 1, ["api", "chatgpt"].contains(polishProvider), polishChatGPTModel.count <= 256,
              !polishChatGPTModel.contains(where: { $0.isNewline || $0 == "\0" }),
              (200...1500).contains(holdMilliseconds), (150...600).contains(doubleMilliseconds),
              ["auto", "clipboard", "direct"].contains(inputMethod), ["bars", "waves", "ripples", "basketball"].contains(waveformStyle),
              microphoneID.count <= 256, !microphoneID.contains("\0"),
              polishKeyAccount != nil,
              !polishModel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty, polishModel.count <= 256,
              !polishModel.contains(where: { $0.isNewline || $0 == "\0" }),
              [polishPromptZH, polishPromptEN].allSatisfy({ !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && $0.count <= 8000 && !$0.contains("\0") }) else { throw SettingsError.invalid }
        for value in [shortcut, dialClockwise, dialCounterclockwise, dialPress] + [vibekeyRecord, vibekeyEnter, vibekeyCancel].compactMap({ $0 }) {
            guard value.keyCode <= 126, (0...31).contains(value.modifiers), value.keyCode != 53 else { throw SettingsError.invalid }
        }
    }
    enum SettingsError: Error { case invalid }
}

@MainActor
final class SettingsStore {
    static let shared = SettingsStore()
    private let defaults: UserDefaults
    private(set) var value: MacSettings
    init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
        if let data = defaults.data(forKey: "macSettings"), data.count <= 100_000,
           let existing = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let defaultData = try? JSONEncoder().encode(MacSettings()),
           var merged = try? JSONSerialization.jsonObject(with: defaultData) as? [String: Any] {
            // Honor the implicit endpoint and model of older partial settings.
            if existing["polishEnabled"] as? Bool == true || existing["polishBaseURL"] != nil || existing["polishModel"] != nil {
                merged["polishBaseURL"] = "https://api.openai.com/v1"
                merged["polishModel"] = "gpt-4o-mini"
            }
            merged.merge(PolishDefaults.migrate(existing)) { _, old in old }
            if let base = merged["polishBaseURL"] as? String, base.lowercased().hasPrefix("http://"),
               MacSettings.polishOrigin(base) == nil {
                merged["polishBaseURL"] = "https://" + String(base.dropFirst(7))
                if merged["polishProvider"] as? String == "api" { merged["polishEnabled"] = false }
            }
            if let mergedData = try? JSONSerialization.data(withJSONObject: merged),
               let saved = try? JSONDecoder().decode(MacSettings.self, from: mergedData),
               (try? saved.validate()) != nil { value = saved; return }
        }
        value = MacSettings()
    }
    func save(_ next: MacSettings) throws {
        try next.validate()
        let data = try JSONEncoder().encode(next)
        defaults.set(data, forKey: "macSettings")
        value = next
    }
}

struct ApplicationRule {
    let style: String
    let terms: [String]
    static let instructions = [
        "default": "",
        "terminal": "Preserve literal commands, paths, flags, quoting and symbols. Never add a newline or punctuation.",
        "code": "Preserve identifiers, file paths, symbols, case and English technical terms exactly.",
        "chat": "Keep the speaker's conversational tone. Make only light edits.",
        "mail": "Use complete sentences and natural paragraphs. Do not invent a greeting or signature.",
        "markdown": "Use Markdown lists for explicit enumerations. Preserve code spans and links."
    ]
    static func parse(_ text: String) throws -> [String: ApplicationRule] {
        guard text.count <= 4096 else { throw MacSettings.SettingsError.invalid }
        var result: [String: ApplicationRule] = [:]
        for line in text.components(separatedBy: .newlines) {
            if line.trimmingCharacters(in: .whitespaces).isEmpty { continue }
            let fields = line.split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false)
            guard fields.count == 2 else { throw MacSettings.SettingsError.invalid }
            let app = fields[0].trimmingCharacters(in: .whitespaces).lowercased()
            let parts = fields[1].split(separator: "|", maxSplits: 1, omittingEmptySubsequences: false)
            let style = String(parts.first ?? "").trimmingCharacters(in: .whitespaces)
            let terms = parts.count == 2 ? parts[1].split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty } : []
            guard !app.isEmpty, result[app] == nil, instructions[style] != nil,
                  terms.allSatisfy({ $0.count <= 80 }), line.rangeOfCharacter(from: .controlCharacters) == nil
            else { throw MacSettings.SettingsError.invalid }
            result[app] = ApplicationRule(style: style, terms: terms)
        }
        return result
    }
}

extension MacSettings {
    func rule(for bundle: String?) -> ApplicationRule? {
        guard appRulesEnabled, let app = bundle?.lowercased(), let rules = try? ApplicationRule.parse(appRules) else { return nil }
        return rules[app]
    }
}
