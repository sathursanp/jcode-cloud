import XCTest

final class ChatUsageUITests: XCTestCase {
    @MainActor
    func testChatContextRingOpensUsageSheet() throws {
        let app = XCUIApplication()
        app.launch()

        let cloudConnect = app.buttons["Connect to Jcode Cloud"]
        if cloudConnect.waitForExistence(timeout: 10) {
            let cloudPreset = app.buttons.matching(
                NSPredicate(format: "label CONTAINS %@ OR identifier CONTAINS %@", "100.69.126.47", "100.69.126.47")
            ).firstMatch
            XCTAssertTrue(cloudPreset.waitForExistence(timeout: 5), "Pairing should offer the 100.69.126.47 host preset")
            cloudPreset.tap()
            cloudConnect.tap()
        }

        let dashboardTab = app.buttons["tab_Dashboard"]
        XCTAssertTrue(dashboardTab.waitForExistence(timeout: 20), "Dashboard should be the landing tab")
        let chatTab = app.buttons["tab_Chat"]
        XCTAssertTrue(chatTab.waitForExistence(timeout: 10), "Chat navigation is available outside Chat")
        chatTab.tap()

        let ring = app.buttons["chat_usage_ring"]
        XCTAssertTrue(ring.waitForExistence(timeout: 15), "Chat header should show the context ring")
        XCTAssertTrue(app.buttons["chat_back_dashboard"].exists, "Chat back button should remain")
        capture("chat_header", app)
        ring.tap()

        XCTAssertTrue(
            app.staticTexts["Context window"].waitForExistence(timeout: 10),
            "Usage sheet should show the context window card"
        )
        let sessionTokens = app.staticTexts.matching(
            NSPredicate(format: "label ==[c] %@", "Session tokens")
        ).firstMatch
        XCTAssertTrue(sessionTokens.waitForExistence(timeout: 5), "Usage sheet should show session tokens")
        capture("usage_sheet", app)

        let close = app.buttons["Close"]
        XCTAssertTrue(close.waitForExistence(timeout: 5), "Usage sheet should offer a close button")
        close.tap()
        XCTAssertTrue(
            app.staticTexts["Context window"].waitForNonExistence(timeout: 10),
            "Close should dismiss the usage sheet"
        )
        XCTAssertTrue(ring.waitForExistence(timeout: 5), "Chat should return after closing the sheet")
    }

    @MainActor
    private func capture(_ name: String, _ app: XCUIApplication) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
