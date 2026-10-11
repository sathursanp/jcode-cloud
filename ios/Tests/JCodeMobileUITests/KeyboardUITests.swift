import XCTest

final class KeyboardUITests: XCTestCase {
    @MainActor
    func testComposerStaysVisibleAndTranscriptBackgroundTapDismissesKeyboard() throws {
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
        XCTAssertTrue(
            app.scrollViews["transcript_scroll"].waitForExistence(timeout: 15),
            "The selected session should load its transcript"
        )

        let composer = app.textFields["composer_field"]
        XCTAssertTrue(composer.waitForExistence(timeout: 10), "Chat composer should be available")
        composer.tap()

        let keyboard = app.keyboards.firstMatch
        XCTAssertTrue(keyboard.waitForExistence(timeout: 10), "Composer tap should open the software keyboard")
        composer.typeText("hello")
        XCTAssertEqual(composer.value as? String, "hello", "Typed text should remain visible in the composer")
        capture("kb2_keyboard_up", app)
        XCTAssertTrue(composer.isHittable, "Composer should remain hittable with the keyboard open")
        XCTAssertLessThanOrEqual(
            composer.frame.maxY,
            keyboard.frame.minY,
            "Composer should sit above the software keyboard"
        )
        let transcript = app.scrollViews["transcript_scroll"]
        XCTAssertTrue(transcript.waitForExistence(timeout: 10), "Transcript scrolling area should be available")
        transcript.coordinate(withNormalizedOffset: CGVector(dx: 0.98, dy: 0.95)).tap()
        XCTAssertTrue(keyboard.waitForNonExistence(timeout: 10), "Tapping the transcript background should dismiss the keyboard")
        XCTAssertTrue(composer.isHittable, "Composer should remain visible after the keyboard closes")
        XCTAssertLessThanOrEqual(
            composer.frame.maxY,
            app.frame.maxY - 8,
            "Composer should remain above the home-indicator area"
        )
        capture("kb2_keyboard_dismissed", app)

        composer.coordinate(withNormalizedOffset: CGVector(dx: 0.95, dy: 0.5)).tap()
        XCTAssertTrue(keyboard.waitForExistence(timeout: 10))
        composer.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: 5))
        XCTAssertEqual(composer.value as? String, "Type / for commands", "Clearing the draft should restore the composer placeholder")
        composer.typeText("first line\nsecond line\nthird line")
        XCTAssertEqual(composer.value as? String, "first line\nsecond line\nthird line")
        XCTAssertTrue(composer.isHittable)
        XCTAssertLessThanOrEqual(composer.frame.maxY, keyboard.frame.minY)
        capture("kb2_multiline", app)

        XCUIDevice.shared.orientation = .landscapeLeft
        let composerClearsKeyboardOverlap = XCTNSPredicateExpectation(
            predicate: NSPredicate { _, _ in
                !keyboard.exists || composer.frame.maxY <= keyboard.frame.minY
            },
            object: composer
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [composerClearsKeyboardOverlap], timeout: 5),
            .completed,
            "Composer should remain above the keyboard after landscape rotation"
        )
        XCTAssertTrue(composer.exists, "Composer should remain present after rotation")
        XCTAssertTrue(composer.isHittable, "Composer should remain visible in landscape")
        if keyboard.exists {
            XCTAssertLessThanOrEqual(composer.frame.maxY, keyboard.frame.minY, "Composer should remain above a visible landscape keyboard")
        }
        capture("kb2_landscape", app)
    }

    @MainActor
    func testEmptyNewSessionComposerStaysVisibleAndDismissesKeyboard() throws {
        XCUIDevice.shared.orientation = .portrait
        let app = XCUIApplication()
        app.launch()

        app.buttons["tab_Dashboard"].tap()
        let newSession = app.buttons.matching(NSPredicate(format: "label CONTAINS %@", "New")).firstMatch
        XCTAssertTrue(newSession.waitForExistence(timeout: 20), "Dashboard should offer a new session")
        for _ in 0..<5 where !newSession.isHittable {
            app.scrollViews.firstMatch.swipeUp()
        }
        XCTAssertTrue(newSession.isHittable, "New session button should be reachable")
        newSession.tap()

        XCTAssertTrue(
            app.staticTexts["Ready when you are"].waitForExistence(timeout: 20),
            "New session should show the empty-transcript placeholder"
        )
        let composer = app.textFields["composer_field"]
        XCTAssertTrue(composer.waitForExistence(timeout: 10), "Empty session composer should be available")
        composer.tap()

        let keyboard = app.keyboards.firstMatch
        XCTAssertTrue(keyboard.waitForExistence(timeout: 10), "Composer tap should open the software keyboard")
        let composerAboveKeyboard = XCTNSPredicateExpectation(
            predicate: NSPredicate { _, _ in composer.frame.maxY <= keyboard.frame.minY },
            object: composer
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [composerAboveKeyboard], timeout: 5),
            .completed,
            "Empty-session composer should move above the keyboard"
        )
        XCTAssertTrue(composer.isHittable, "Empty-session composer should remain hittable")
        XCTAssertLessThanOrEqual(
            composer.frame.maxY,
            keyboard.frame.minY,
            "Empty-session composer should sit above the software keyboard"
        )
        capture("kb3_empty_new_session_keyboard_up", app)

        composer.typeText("hello")
        XCTAssertEqual(composer.value as? String, "hello", "Typed text should remain visible in the empty-session composer")
        composer.typeText("\nsecond line\nthird line")
        XCTAssertEqual(composer.value as? String, "hello\nsecond line\nthird line")
        let composerStaysAboveKeyboard = XCTNSPredicateExpectation(
            predicate: NSPredicate { _, _ in composer.frame.maxY <= keyboard.frame.minY },
            object: composer
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [composerStaysAboveKeyboard], timeout: 5),
            .completed,
            "Expanded empty-session composer should remain above the keyboard"
        )
        XCTAssertLessThanOrEqual(composer.frame.maxY, keyboard.frame.minY)
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.96, dy: 0.3)).tap()
        XCTAssertTrue(keyboard.waitForNonExistence(timeout: 10), "Tapping the empty transcript background should dismiss the keyboard")
    }

    @MainActor
    private func capture(_ name: String, _ app: XCUIApplication) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        print("KB2_SCREENSHOT_READY \(name)")
        Thread.sleep(forTimeInterval: 3)
    }
}
