import XCTest

/// Signs in on the sign-in screen when it is showing. Credentials come from the
/// JCODE_UI_TEST_USERNAME and JCODE_UI_TEST_PASSWORD environment variables; the
/// test is skipped when they are not set.
@MainActor
func signInIfNeeded(_ app: XCUIApplication) throws {
    let signIn = app.buttons["Sign in"]
    guard signIn.waitForExistence(timeout: 10) else { return }
    let environment = ProcessInfo.processInfo.environment
    guard let username = environment["JCODE_UI_TEST_USERNAME"],
        let password = environment["JCODE_UI_TEST_PASSWORD"]
    else {
        throw XCTSkip("Set JCODE_UI_TEST_USERNAME and JCODE_UI_TEST_PASSWORD to sign in on the simulator.")
    }
    let fallbackHost = app.buttons.matching(
        NSPredicate(format: "label CONTAINS %@ OR identifier CONTAINS %@", "100.69.126.47", "100.69.126.47")
    ).firstMatch
    if fallbackHost.waitForExistence(timeout: 5) { fallbackHost.tap() }

    let usernameField = app.textFields["Username"]
    XCTAssertTrue(usernameField.waitForExistence(timeout: 5), "Sign-in should show a username field")
    usernameField.tap()
    usernameField.typeText(username)
    let passwordField = app.secureTextFields["Password"]
    passwordField.tap()
    passwordField.typeText(password)
    signIn.tap()
}
