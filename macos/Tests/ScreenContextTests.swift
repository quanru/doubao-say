import XCTest
@testable import DoubaoSayCore

final class ScreenContextTests: XCTestCase {
    struct Example: Decodable {
        let id, heard, window, context, expected: String
    }
    func testSharedDictationExamples() throws {
        let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
        let data = try Data(contentsOf: root.appendingPathComponent("tests/fixtures/dictation.json"))
        for sample in try JSONDecoder().decode([Example].self, from: data) {
            XCTAssertEqual(ScreenContext.select([(sample.window, 3)], for: sample.heard), sample.context, sample.id)
        }
    }

    func testContextAndRulesRequireOptIn() throws {
        var settings = MacSettings()
        XCTAssertFalse(settings.screenContextEnabled)
        XCTAssertNil(settings.rule(for: "com.apple.Terminal"))
        settings.appRulesEnabled = true
        settings.appRules = "com.apple.Terminal=terminal\neditor=code|SwiftUI,AppKit"
        try settings.validate()
        XCTAssertEqual(settings.rule(for: "com.apple.Terminal")?.style, "terminal")
        XCTAssertEqual(settings.rule(for: "EDITOR")?.terms, ["SwiftUI", "AppKit"])
        XCTAssertNil(settings.rule(for: "other"))
        settings.appRules += "\nEditor=chat"
        XCTAssertThrowsError(try settings.validate())
    }

    func testSelectionBudgetAndRanking() {
        let lines = (1...5).map { ("项目" + String(repeating: "文", count: 120) + String($0), 1) }
        let result = ScreenContext.select(lines, for: "项目")
        XCTAssertEqual(result.count, 300)
        XCTAssertEqual(result.split(separator: "\n").count, 3)
        XCTAssertEqual(ScreenContext.select([("栽花", 0), ("摘花", 0)], for: "摘花"), "摘花\n栽花")
    }
}
