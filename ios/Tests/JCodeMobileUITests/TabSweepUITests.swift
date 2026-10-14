import XCTest

final class TabSweepUITests: XCTestCase {
    @MainActor
    func testDashboardUsageBrainChatAndTabNavigation() throws {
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
        XCTAssertTrue(app.buttons["tab_Chat"].exists, "Chat navigation is available outside Chat")
        XCTAssertTrue(app.staticTexts["Usage"].waitForExistence(timeout: 10))
        let connectionStatus = app.descendants(matching: .any)["connection_status"]
        XCTAssertTrue(connectionStatus.waitForExistence(timeout: 30))
        let liveStatus = XCTNSPredicateExpectation(
            predicate: NSPredicate(format: "value == %@", "live"), object: connectionStatus
        )
        XCTAssertEqual(
            XCTWaiter.wait(for: [liveStatus], timeout: 15), .completed,
            "The restored session should connect on the Dashboard"
        )
        XCTAssertLessThanOrEqual(
            app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "recent_session_")).count,
            10
        )
        capture("dashboard", app)

        let settingsButton = app.buttons["dashboard_settings"]
        XCTAssertTrue(settingsButton.waitForExistence(timeout: 10), "Dashboard should expose Settings")
        settingsButton.tap()
        let settingsTitle = app.descendants(matching: .any).matching(
            NSPredicate(format: "label == %@ AND identifier != %@", "Settings", "dashboard_settings")
        ).firstMatch
        XCTAssertTrue(settingsTitle.waitForExistence(timeout: 10), "Settings title should be visible")
        let settingsDone = app.buttons["Done"]
        XCTAssertTrue(settingsDone.waitForExistence(timeout: 5), "Settings should offer Done")
        capture("settings", app)
        settingsDone.tap()
        XCTAssertTrue(settingsTitle.waitForNonExistence(timeout: 10), "Done should close Settings")
        XCTAssertTrue(dashboardTab.waitForExistence(timeout: 10), "Done should return to the Dashboard")

        let tokenDay = app.buttons.matching(
            NSPredicate(format: "identifier BEGINSWITH %@", "token_day_")
        ).firstMatch
        XCTAssertTrue(tokenDay.waitForExistence(timeout: 15), "Daily token usage bars should be tappable")
        tokenDay.tap()
        XCTAssertTrue(
            app.descendants(matching: .any)["daily_token_detail_card"].waitForExistence(timeout: 5),
            "Selecting a day should show its detailed usage card"
        )
        let dashboardScroll = app.scrollViews.firstMatch
        dashboardScroll.swipeUp()
        XCTAssertTrue(app.staticTexts["INPUT"].isHittable, "Daily token details should be visible below the chart")
        capture("token_day_detail", app)
        for _ in 0..<4 {
            if app.staticTexts["Recent sessions"].exists { break }
            dashboardScroll.swipeUp()
        }
        XCTAssertTrue(app.staticTexts["Recent sessions"].waitForExistence(timeout: 10))
        XCTAssertLessThanOrEqual(
            app.buttons.matching(NSPredicate(format: "identifier BEGINSWITH %@", "recent_session_")).count,
            10
        )
        capture("recent_sessions", app)

        app.buttons["tab_Brain"].tap()
        let allFolders = app.buttons["brain_folder_all"]
        XCTAssertTrue(allFolders.waitForExistence(timeout: 10), "Brain folder filters should be visible")
        let folderChip = app.buttons.matching(
            NSPredicate(format: "identifier BEGINSWITH %@ AND identifier != %@", "brain_folder_", "brain_folder_all")
        ).firstMatch
        XCTAssertTrue(folderChip.waitForExistence(timeout: 10), "Brain should expose folder filters")
        XCTAssertNotEqual(folderChip.identifier, "brain_folder__attic", "Underscore folders should sort last")
        folderChip.tap()
        XCTAssertEqual(folderChip.value as? String, "Selected")
        capture("brain_folders", app)

        app.buttons["tab_Graphs"].tap()
        let graphNodeCount = app.descendants(matching: .any).matching(
            NSPredicate(format: "label MATCHES %@", "(?is).*(\\d[\\d,.]*\\s*[kKmM]?\\s*nodes?\\b|nodes?\\b(\\s*count)?\\s*:?\\s*\\d).*")
        ).firstMatch
        XCTAssertTrue(graphNodeCount.waitForExistence(timeout: 20), "Graphs should show the live node count")
        capture("graphs", app)

        app.buttons["tab_Chat"].tap()
        let backToDashboard = app.buttons["chat_back_dashboard"]
        XCTAssertTrue(backToDashboard.waitForExistence(timeout: 10), "Chat navigation must remain reachable")
        XCTAssertFalse(app.buttons["tab_Chat"].exists, "The floating tab bar is hidden in Chat")
        let usageRing = app.buttons["chat_usage_ring"]
        XCTAssertTrue(usageRing.waitForExistence(timeout: 10), "Chat header should show the context ring")
        XCTAssertTrue(usageRing.isHittable, "The context ring should be tappable in Chat")
        capture("chat_restored_session", app)

        let chatTitle = app.buttons["chat_title"]
        XCTAssertTrue(chatTitle.waitForExistence(timeout: 5), "Chat title should be tappable")
        chatTitle.tap()
        let detailsTitle = app.buttons["session_details_title"]
        XCTAssertTrue(detailsTitle.waitForExistence(timeout: 5), "Tapping the chat title should open session details")
        XCTAssertTrue(app.buttons["session_details_handoff"].exists, "Session details should offer the Discord handoff")
        capture("chat_session_details", app)
        detailsTitle.tap()
        let titleField = app.textFields["session_details_title_field"]
        XCTAssertTrue(titleField.waitForExistence(timeout: 5), "Tapping the session name should start an inline rename")
        capture("chat_rename", app)
        app.buttons["Cancel"].tap()
        XCTAssertTrue(titleField.waitForNonExistence(timeout: 5), "Cancel should end the inline rename")
        app.buttons["Close"].tap()
        XCTAssertTrue(detailsTitle.waitForNonExistence(timeout: 5), "Close should dismiss session details")

        let composer = app.textFields["composer_field"]
        XCTAssertTrue(composer.waitForExistence(timeout: 5), "Chat composer should be available")
        composer.tap()
        let keyboard = app.keyboards.firstMatch
        XCTAssertTrue(keyboard.waitForExistence(timeout: 10), "Composer tap should open the software keyboard")
        XCTAssertGreaterThan(keyboard.frame.height, 200, "The full software keyboard should be visible")
        XCTAssertTrue(keyboard.isHittable, "The software keyboard should be on-screen")
        XCTAssertLessThan(keyboard.frame.minY, app.frame.maxY, "The keyboard should overlap the app's visible screen area")
        XCTAssertLessThanOrEqual(
            composer.frame.maxY,
            keyboard.frame.minY,
            "Composer should sit above the software keyboard"
        )
        XCTAssertTrue(usageRing.exists, "The context ring should remain in Chat with the keyboard open")
        capture("chat_keyboard_composer", app)
        backToDashboard.tap()
        XCTAssertTrue(dashboardTab.waitForExistence(timeout: 5))
        capture("dashboard_return", app)
    }

    @MainActor
    private func capture(_ name: String, _ app: XCUIApplication) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
