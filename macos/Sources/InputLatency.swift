import Foundation

struct InputLatency {
    private let started = ProcessInfo.processInfo.systemUptime
    mutating func sinceStart(_ stage: String) {
        if values[stage] == nil { values[stage] = max(0, ProcessInfo.processInfo.systemUptime - started) * 1000 }
    }
    mutating func cached(_ hit: Bool) { values["preview"] = hit ? 1 : 0 }
    private var stopped: TimeInterval?
    private var last: TimeInterval?
    private(set) var values: [String: Double] = [:]
    mutating func stop(at now: TimeInterval) {
        guard stopped == nil else { return }
        stopped = now; last = now
    }
    mutating func mark(_ stage: String, at now: TimeInterval) {
        guard let stopped = stopped, let last = last, values[stage] == nil else { return }
        values[stage] = max(0, now - last) * 1000
        values["total"] = max(0, now - stopped) * 1000
        self.last = now
    }
}

extension InputLatency {
    static func summary(_ rows: [(Bool, [String: Double])]) -> String {
        var groups = [[Double]](repeating: [], count: 5)
        for (polished, timing) in rows {
            if let audio = timing["first_audio"] { groups[0].append(audio) }
            if let text = timing["first_result"] { groups[1].append(text) }
            if let total = timing["total"] {
                groups[timing["preview"] == 1 ? 3 : (polished ? 4 : 2)].append(total)
            }
        }
        let labels = [L("First audio", "首帧音频"), L("First text", "首段文字"), L("Original", "原文"),
                      L("Cached", "缓存"), L("Polished", "润色")]
        var parts: [String] = []
        for (index, values) in groups.enumerated() where !values.isEmpty {
            let value = values.sorted()[Int(ceil(Double(values.count) * 0.95)) - 1]
            parts.append(String(format: "%@ %.0f (%d)", labels[index], value, values.count))
        }
        return parts.isEmpty ? "" : "P95 ms (n) · " + parts.joined(separator: " · ")
    }
}
