import ApplicationServices
import Foundation

enum ScreenContext {
    typealias Candidate = (text: String, focus: Int)

    static func focusedWindow(_ pid: pid_t) -> AXUIElement? {
        guard AXIsProcessTrusted() else { return nil }
        let app = AXUIElementCreateApplication(pid)
        AXUIElementSetMessagingTimeout(app, 0.04)
        var result: CFTypeRef?
        guard AXUIElementCopyAttributeValue(app, kAXFocusedWindowAttribute as CFString, &result) == .success,
              let result, CFGetTypeID(result) == AXUIElementGetTypeID() else { return nil }
        return unsafeBitCast(result, to: AXUIElement.self)
    }

    static func capture(pid: pid_t) -> [Candidate] {
        guard AXIsProcessTrusted() else { return [] }
        let app = AXUIElementCreateApplication(pid)
        let deadline = ProcessInfo.processInfo.systemUptime + 0.30
        func value(_ node: AXUIElement, _ key: String) -> CFTypeRef? {
            guard ProcessInfo.processInfo.systemUptime < deadline else { return nil }
            AXUIElementSetMessagingTimeout(node, 0.04)
            var result: CFTypeRef?
            guard AXUIElementCopyAttributeValue(node, key as CFString, &result) == .success else { return nil }
            return result
        }
        func element(_ node: AXUIElement, _ key: String) -> AXUIElement? {
            guard let item = value(node, key), CFGetTypeID(item) == AXUIElementGetTypeID() else { return nil }
            return unsafeBitCast(item, to: AXUIElement.self)
        }
        guard let focus = element(app, kAXFocusedUIElementAttribute),
              value(focus, kAXSubroleAttribute) as? String != kAXSecureTextFieldSubrole else { return [] }
        var candidates: [Candidate] = []
        var seen = Set<String>()
        var remaining = 1200
        func add(_ string: String?, _ priority: Int = 0) {
            for line in (string ?? "").prefix(300).split(whereSeparator: \.isNewline) {
                let text = String(line.split(whereSeparator: \.isWhitespace).joined(separator: " ").prefix(150))
                if text.count > remaining || text.isEmpty || !seen.insert(text).inserted { continue }
                candidates.append((text, priority))
                remaining -= text.count
            }
        }
        if let selection = value(focus, kAXSelectedTextRangeAttribute),
           CFGetTypeID(selection) == AXValueGetTypeID() {
            var range = CFRange()
            if AXValueGetValue(unsafeBitCast(selection, to: AXValue.self), .cfRange, &range),
               let length = value(focus, kAXNumberOfCharactersAttribute) as? Int, range.location >= 0 {
                let start = max(0, range.location - (range.length == 0 ? 70 : 0))
                var slice = CFRange(location: start, length: min(range.length > 0 ? min(150, range.length) : 150, max(0, length - start)))
                var text: CFTypeRef?
                if slice.length > 0, let parameter = AXValueCreate(.cfRange, &slice),
                   AXUIElementCopyParameterizedAttributeValue(focus, kAXStringForRangeParameterizedAttribute as CFString,
                                                            parameter, &text) == .success { add(text as? String, 3) }
            }
        }
        add(value(focus, kAXTitleAttribute) as? String, 2)
        add(value(focus, kAXDescriptionAttribute) as? String, 2)
        var queue = [element(focus, kAXParentAttribute), element(app, kAXFocusedWindowAttribute)].compactMap { $0 }
        var visited = Set<AXUIElement>()
        var index = 0
        while index < queue.count && index < 160 && remaining > 0 && ProcessInfo.processInfo.systemUptime < deadline {
            let node = queue[index]
            index += 1
            guard visited.insert(node).inserted, let role = value(node, kAXRoleAttribute) as? String,
                  !["AXMenu", "AXMenuBar", "AXToolbar", "AXScrollBar", "AXApplication"].contains(role),
                  value(node, kAXSubroleAttribute) as? String != kAXSecureTextFieldSubrole else { continue }
            add(value(node, kAXTitleAttribute) as? String)
            if role == kAXStaticTextRole { add(value(node, kAXValueAttribute) as? String) }
            if !CFEqual(node, focus), [kAXTextFieldRole, kAXTextAreaRole, kAXComboBoxRole].contains(role),
               let length = value(node, kAXNumberOfCharactersAttribute) as? Int, (1...150).contains(length) {
                add(value(node, kAXValueAttribute) as? String)
            }
            var children: CFArray?
            if AXUIElementCopyAttributeValues(node, kAXChildrenAttribute as CFString, 0, 32, &children) == .success,
               let list = children as? [AXUIElement] { queue.append(contentsOf: list.prefix(max(0, 160 - queue.count))) }
        }
        return candidates
    }

    static func select(_ candidates: [Candidate], for transcript: String) -> String {
        let stopWords = PersonalVocabulary.stopWords
        var readings: [Character: String] = [:]
        func fuzzy(_ syllable: String) -> String {
            var result = syllable
            if ["zh", "ch", "sh"].contains(where: { result.hasPrefix($0) }) {
                result.remove(at: result.index(after: result.startIndex))
            }
            if ["ang", "eng", "ing"].contains(where: { result.hasSuffix($0) }) { result.removeLast() }
            return result
        }
        func terms(_ text: String) -> Set<String> {
            var result = Set<String>()
            var previous: Character?
            var word = ""
            for c in text.lowercased() + " " {
                if c.isASCII && (c.isLetter || c.isNumber) { word.append(c) }
                else {
                    if word.count >= 2, !stopWords.contains(word), word.contains(where: \.isLetter) {
                        result.insert(word)
                    }
                    word = ""
                }
                guard let scalar = c.unicodeScalars.first, (0x3400...0x9fff).contains(scalar.value) else {
                    previous = nil
                    continue
                }
                if readings[c] == nil {
                    readings[c] = String(c).applyingTransform(.toLatin, reverse: false)?
                        .folding(options: .diacriticInsensitive, locale: nil)
                }
                if let p = previous, !stopWords.contains(String(p) + String(c)) {
                    result.insert(String(p) + String(c))
                    if let a = readings[p], let b = readings[c] {
                        result.insert("~" + a + "/" + b)
                        result.insert("~f:" + fuzzy(a) + "/" + fuzzy(b))
                    }
                }
                previous = c
            }
            let lower = text.lowercased()
            for run in lower.split(whereSeparator: { !($0.isASCII && ($0.isLetter || $0.isNumber || $0 == " " || $0 == "-")) }) {
                let tokens = run.split { $0 == " " || $0 == "-" }
                for (a, b) in zip(tokens, tokens.dropFirst()) {
                    let joined = String(a) + String(b)
                    if !stopWords.contains(String(a)), !stopWords.contains(String(b)), joined.contains(where: \.isLetter) {
                        result.insert(joined)
                    }
                }
            }
            return result
        }
        let query = terms(String(transcript.prefix(4096)))
        var ranked: [(Int, Int, String)] = []
        for (index, candidate) in candidates.enumerated() {
            guard candidate.text.contains(where: \.isLetter) else { continue }
            let matches = terms(candidate.text).intersection(query)
            guard !matches.isEmpty else { continue }
            let score = matches.reduce(candidate.focus) { $0 + ($1.hasPrefix("~") ? 1 : 3) }
            if score > 0 { ranked.append((score, index, candidate.text)) }
        }
        ranked.sort { $0.0 == $1.0 ? $0.1 < $1.1 : $0.0 > $1.0 }
        return String(ranked.prefix(3).map { $0.2 }.joined(separator: "\n").prefix(300))
    }
}
