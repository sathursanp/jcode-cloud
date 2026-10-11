import XCTest

final class ComposerUITests: XCTestCase {
    @MainActor
    func testComposerIdleAttachMenuAndKeyboard() throws {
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

        let composer = app.textFields["composer_field"]
        XCTAssertTrue(composer.waitForExistence(timeout: 15), "Chat should show the composer field")
        let placeholder = "Type / for commands"
        XCTAssertEqual(
            composer.placeholderValue ?? composer.value as? String,
            placeholder,
            "Empty composer should show the slash-command placeholder"
        )

        let send = app.buttons["Send message"]
        XCTAssertTrue(send.waitForExistence(timeout: 5), "Send button should be present")
        XCTAssertFalse(send.isEnabled, "Send should be disabled while the draft is empty")
        capture("composer_idle", app)

        let plus = app.buttons["Add attachment or command"]
        XCTAssertTrue(plus.waitForExistence(timeout: 5), "The + menu should be present")
        plus.tap()
        XCTAssertTrue(app.buttons["Photos"].waitForExistence(timeout: 5), "+ menu should offer Photos")
        XCTAssertTrue(app.buttons["Files"].exists, "+ menu should offer Files")
        let planCommand = app.buttons["/plan"]
        XCTAssertTrue(planCommand.exists, "+ menu should offer /plan")
        planCommand.tap()

        XCTAssertTrue(
            ((composer.value as? String) ?? "").hasPrefix("/plan"),
            "Choosing /plan should fill the draft"
        )

        composer.tap()
        XCTAssertTrue(app.keyboards.firstMatch.waitForExistence(timeout: 10), "Keyboard should appear for the composer")
        capture("composer_keyboard", app)

        let typed = (composer.value as? String) ?? ""
        composer.typeText(String(repeating: XCUIKeyboardKey.delete.rawValue, count: typed.count))
    }

    @MainActor
    private func capture(_ name: String, _ app: XCUIApplication) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
