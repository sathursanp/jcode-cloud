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

        XCTAssertTrue(transcript.staticTexts.firstMatch.waitForExistence(timeout: 10), "Transcript should render message text")
        guard let lastText = transcript.staticTexts.allElementsBoundByIndex.last else {
            XCTFail("Transcript should render message text")
            return
        }
        let openedAtBottom = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "isHittable == true"),
            object: lastText
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [openedAtBottom], timeout: 5),
            .completed,
            "Transcript should open scrolled to the latest message"
        )

        let restingMinY = lastText.frame.minY
        for _ in 0..<3 {
            transcript.swipeDown()
        }
        if lastText.exists && abs(lastText.frame.minY - restingMinY) < 1 {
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
        XCTAssertTrue(transcript.staticTexts.allElementsBoundByIndex.contains(where: { $0.isHittable }), "Transcript should still show messages after jumping to the bottom")

        // Momentum case: tap the arrow while a fast fling is still moving; the jump must still land on the bottom.
        transcript.swipeDown(velocity: .fast)
        transcript.swipeDown(velocity: .fast)
        XCTAssertTrue(scrollToBottom.waitForExistence(timeout: 2), "Scroll-to-bottom button should appear after a fast fling")
        scrollToBottom.tap()
        let hiddenAfterMomentumTap = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "exists == false"),
            object: scrollToBottom
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [hiddenAfterMomentumTap], timeout: 5),
            .completed,
            "Scroll-to-bottom button should hide after tapping it mid-momentum"
        )
        XCTAssertTrue(transcript.staticTexts.allElementsBoundByIndex.contains(where: { $0.isHittable }), "Transcript should still show messages after jumping to the bottom")
        // Lazy rows load and unload while scrolling, so look up the last message again.
        XCTAssertEqual(
            transcript.staticTexts.allElementsBoundByIndex.last?.isHittable,
            true,
            "Tapping the button mid-momentum should leave the latest message on screen"
        )

        // Double-tap case: a second tap right after the first must not leave the transcript blank.
        transcript.swipeDown(velocity: .fast)
        XCTAssertTrue(scrollToBottom.waitForExistence(timeout: 2), "Scroll-to-bottom button should appear after a fast fling")
        scrollToBottom.tap()
        if scrollToBottom.exists { scrollToBottom.tap() }
        let hiddenAfterDoubleTap = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "exists == false"),
            object: scrollToBottom
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [hiddenAfterDoubleTap], timeout: 5),
            .completed,
            "Scroll-to-bottom button should hide after a double tap"
        )
        XCTAssertEqual(
            transcript.staticTexts.allElementsBoundByIndex.last?.isHittable,
            true,
            "A double tap should leave the latest message on screen"
        )
        XCTAssertTrue(transcript.staticTexts.allElementsBoundByIndex.contains(where: { $0.isHittable }), "Transcript should still show messages after jumping to the bottom")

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
