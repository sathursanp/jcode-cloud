import XCTest

final class KeyboardUITests: XCTestCase {
    @MainActor
    func testComposerStaysVisibleAndTranscriptBackgroundTapDismissesKeyboard() throws {
        let app = XCUIApplication()
        app.launch()

        let chatTab = app.buttons["tab_Chat"]
        XCTAssertTrue(chatTab.waitForExistence(timeout: 20), "Chat navigation should be available")
        chatTab.tap()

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
        XCTAssertEqual(composer.value as? String, "Message", "Clearing the draft should restore the composer placeholder")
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
    private func capture(_ name: String, _ app: XCUIApplication) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
        print("KB2_SCREENSHOT_READY \(name)")
        Thread.sleep(forTimeInterval: 3)
    }
}
