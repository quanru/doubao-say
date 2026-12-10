import XCTest
@testable import DoubaoSayCore

final class ScreenContextTests: XCTestCase {
    func testHomophoneMatchesWithoutSharedWrittenPair() {
        let lines = [("归档消息", 0), ("产品负责人：沈栩宁", 0)]
        XCTAssertEqual(ScreenContext.select(lines, for: "请联系沈许宁"), "产品负责人：沈栩宁")
        XCTAssertEqual(ScreenContext.select(lines, for: "明天下雨"), "")
    }

    func testSelectionBudget() {
        let lines = (1...5).map { ("项目" + String(repeating: "文", count: 120) + String($0), 1) }
        let result = ScreenContext.select(lines, for: "项目")
        XCTAssertEqual(result.count, 300)
        XCTAssertEqual(result.split(separator: "\n").count, 3)
    }
}
