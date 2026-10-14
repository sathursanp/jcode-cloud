import XCTest

final class ScrollToBottomUITests: XCTestCase {
    @MainActor
    func testScrollToBottomButtonAppearsWhenScrolledUp() throws {
        XCUIDevice.shared.orientation = .portrait
        let app = XCUIApplication()
        app.launch()

        app.buttons["tab_Dashboard"].tap()
        let search = app.textFields["Search sessions"]
        XCTAssertTrue(search.waitForExistence(timeout: 10), "Dashboard session search should be available")
        for _ in 0..<5 where !search.isHittable {
            app.scrollViews.firstMatch.swipeUp()
        }
        search.tap()
        search.typeText("IOS UI & Backend Fixes")
        app.keyboards.buttons["Return"].tap()
        XCTAssertTrue(app.keyboards.firstMatch.waitForNonExistence(timeout: 10), "Session search should finish before opening a result")
        let populatedSession = app.buttons.matching(
            NSPredicate(format: "label CONTAINS %@", "IOS UI & Backend Fixes")
        ).firstMatch
        XCTAssertTrue(populatedSession.waitForExistence(timeout: 15), "A populated session should be searchable")
        for _ in 0..<3 where !populatedSession.isHittable {
            app.scrollViews.firstMatch.swipeUp()
        }
        populatedSession.tap()

        let transcript = app.scrollViews["transcript_scroll"]
        XCTAssertTrue(transcript.waitForExistence(timeout: 15), "The selected session should load its transcript")
        let scrollToBottom = app.buttons["Scroll to bottom"]
        XCTAssertFalse(scrollToBottom.exists, "Scroll-to-bottom button should stay hidden while pinned to the bottom")

        let firstText = transcript.staticTexts.firstMatch
        XCTAssertTrue(firstText.waitForExistence(timeout: 10), "Transcript should render message text")
        let restingMinY = firstText.frame.minY
        for _ in 0..<3 {
            transcript.swipeDown()
        }
        if firstText.exists && abs(firstText.frame.minY - restingMinY) < 1 {
            throw XCTSkip("Transcript fixture is too short to scroll, so the scroll-to-bottom button cannot be exercised")
        }

        XCTAssertTrue(scrollToBottom.waitForExistence(timeout: 3), "Scroll-to-bottom button should appear after scrolling up")
        scrollToBottom.tap()
        let hiddenAfterTap = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "exists == false"),
            object: scrollToBottom
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [hiddenAfterTap], timeout: 5),
            .completed,
            "Scroll-to-bottom button should hide after tapping it"
        )

        let composer = app.textFields["composer_field"]
        XCTAssertTrue(composer.waitForExistence(timeout: 10), "Chat composer should be available")
        composer.tap()
        XCTAssertTrue(app.keyboards.firstMatch.waitForExistence(timeout: 10), "Composer tap should open the software keyboard")
        transcript.swipeDown()
        let hiddenWithKeyboard = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "exists == false"),
            object: scrollToBottom
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [hiddenWithKeyboard], timeout: 3),
            .completed,
            "Scroll-to-bottom button should stay hidden while the keyboard is up"
        )
    }
}
