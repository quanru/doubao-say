import XCTest
@testable import DoubaoSayCore

final class ScreenContextTests: XCTestCase {
    func testHomophoneMatchesWithoutSharedWrittenPair() {
        let lines = [("归档消息", 0), ("产品负责人：沈栩宁", 0)]
        XCTAssertEqual(ScreenContext.select(lines, for: "请联系沈许宁"), "产品负责人：沈栩宁")
        XCTAssertEqual(ScreenContext.select(lines, for: "明天下雨"), "")
    }

    func testRepeatedSpelling() {
        let lines = [("其他草稿", 3), ("窝抡狗", 0)]
        XCTAssertEqual(ScreenContext.repeatedSpelling("涡轮狗。", candidates: lines), "窝抡狗。")
        XCTAssertNil(ScreenContext.repeatedSpelling("发动机的涡轮坏了。", candidates: lines))
        XCTAssertNil(ScreenContext.repeatedSpelling("涡轮狗。", candidates: lines + [("涡轮狗", 0)]))
        XCTAssertEqual(ScreenContext.select([("DeepSeek", 0)], for: "请打开 deep seek。"), "DeepSeek")
    }

    func testSelectionBudget() {
        let lines = (1...5).map { ("项目" + String(repeating: "文", count: 120) + String($0), 1) }
        let result = ScreenContext.select(lines, for: "项目")
        XCTAssertEqual(result.count, 300)
        XCTAssertEqual(result.split(separator: "\n").count, 3)
    }
}
