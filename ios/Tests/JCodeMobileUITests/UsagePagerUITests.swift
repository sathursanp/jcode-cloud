import XCTest

final class UsagePagerUITests: XCTestCase {
    @MainActor
    func testUsagePagerDrivesTokenFlowProviderAndWeekStepper() throws {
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
        XCTAssertTrue(app.staticTexts["Usage"].waitForExistence(timeout: 10), "Usage heading should be visible")

        let pager = app.scrollViews["usage_pager"]
        XCTAssertTrue(pager.waitForExistence(timeout: 15), "Usage should render as a horizontal pager")
        let dashboardScroll = app.scrollViews.matching(NSPredicate(format: "identifier != %@", "usage_pager")).firstMatch

        // The dashboard may be scrolled down (for example to Token flow), so bring the pager back on screen.
        revealPager(pager, dashboardScroll: dashboardScroll, app: app)

        let tokenChip = app.descendants(matching: .any)["token_flow_provider"]
        XCTAssertTrue(tokenChip.waitForExistence(timeout: 10), "Token flow should name the provider in view")
        XCTAssertEqual(tokenChip.label, "All providers", "The pager starts on All providers")
        capture("usage_pager_all", app)

        revealPager(pager, dashboardScroll: dashboardScroll, app: app)
        pager.swipeLeft()
        let leftAllProviders = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "label != %@", "All providers"), object: tokenChip
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [leftAllProviders], timeout: 10), .completed,
            "Swiping left should move Token flow to the next provider"
        )
        XCTAssertNotEqual(tokenChip.label, "All providers")
        capture("usage_pager_provider", app)

        revealPager(pager, dashboardScroll: dashboardScroll, app: app)
        pager.swipeRight()
        let backToAll = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "label == %@", "All providers"), object: tokenChip
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [backToAll], timeout: 10), .completed,
            "Swiping right should return Token flow to All providers"
        )

        // Scroll down to the Token flow week stepper. Check the frame, since isHittable can be true
        // while the centre is still below the screen.
        let previousWeek = app.buttons["token_week_prev"]
        for _ in 0..<6 {
            if isOnScreen(previousWeek, app: app, bottomInset: 120) { break }
            dashboardScroll.swipeUp()
        }
        XCTAssertTrue(previousWeek.waitForExistence(timeout: 5), "The week stepper should offer going back")
        previousWeek.tap()
        let weekLabel = app.descendants(matching: .any)["token_week_label"]
        let lastWeek = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "label CONTAINS %@", "LAST WEEK"), object: weekLabel
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [lastWeek], timeout: 10), .completed,
            "Going back one week should label the range LAST WEEK"
        )
        capture("token_week_last", app)
    }

    /// Scrolls the dashboard back up (max 5 swipes) until the pager's visible frame is on screen.
    @MainActor
    private func revealPager(_ pager: XCUIElement, dashboardScroll: XCUIElement, app: XCUIApplication) {
        for _ in 0..<5 {
            if isOnScreen(pager, app: app, bottomInset: 60) { return }
            dashboardScroll.swipeDown()
        }
    }

    /// True when the element has a non-empty frame whose centre sits inside the visible app area.
    @MainActor
    private func isOnScreen(_ element: XCUIElement, app: XCUIApplication, bottomInset: CGFloat) -> Bool {
        guard element.exists else { return false }
        let frame = element.frame
        return frame.height > 0 && frame.width > 0
            && frame.midY > app.frame.minY + 60 && frame.midY < app.frame.maxY - bottomInset
    }

    @MainActor
    private func capture(_ name: String, _ app: XCUIApplication) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
