# Jcode Cloud iOS production checklist

## App and architecture

- [ ] XcodeGen creates the `JCodeMobile` project and scheme for iOS 18 or newer.
- [ ] The app remains a pure SwiftUI client with four primary tabs: Chat,
  Dashboard, Brain, and Graphs.
- [ ] Shared protocol and connection behavior comes from the local `JCodeKit`
  package, covered by `JCodeKitTests`.
- [ ] `com.jcode.cloud`, marketing version `2.1.0`, build `1`, and the AppIcon
  asset catalog are present in the generated app.
- [ ] The iOS privacy manifest and required usage descriptions in
  `Sources/JCodeMobile/Info.plist` are reviewed for the final build.

## Cloud connection

- [ ] From the iPhone, the configured Jcode Cloud API URL is reachable over
  Tailscale or public HTTPS.
- [ ] Sign-in calls `POST /api/v2/auth/login`, stores the returned device bearer
  token, and sends it on every `/api/v2` call and on the `/api/v2/gateway/ws`
  handshake. `subscribe` is sent only with a target session.
- [ ] The selected session reconnects after the app returns to the foreground.
- [ ] Errors for unavailable API, expired token, and unavailable gateway are
  understandable and do not expose the token in logs or UI.
- [ ] `cd ios && ./TestHarness/check_production.sh` passes against the target
  Jcode Cloud API.

## Build and install

- [ ] On a Mac with Xcode, run `./scripts/install-ios-mac.sh` to run
  `JCodeKitTests`, generate the Xcode project, build, and install on a connected
  iPhone.
- [ ] If more than one phone is connected, select one with
  `./scripts/install-ios-mac.sh --device <UDID>`.
- [ ] Verify simulator launch with `./scripts/install-ios-mac.sh --simulator`.
- [ ] Confirm automatic signing with the configured team `TAS6ARKDN7`, or pass
  `--team <TEAM_ID>` for another signing team.
- [ ] Test fresh install, relaunch, background/foreground reconnect, and a
  disconnected-Tailscale recovery on a physical iPhone.

## Store / release readiness

- [ ] Review display name, app icon, version, privacy nutrition details, and
  export-compliance answers in App Store Connect.
- [ ] Confirm no credentials, gateway tokens, or private endpoint secrets are
  embedded in the archive.
- [ ] Archive and validate a signed Release build in Xcode before TestFlight or
  App Store submission.
- [ ] Push: the app has the `aps-environment` entitlement
  (`Sources/JCodeMobile/JCodeMobile.entitlements`) and the Push Notifications
  capability on the app ID.
- [ ] Push: the server has its APNs key set up as in
  [push notifications](../docs/setup/push.md), and `GET /api/v2/push/status`
  (signed in) reports `configured: true`.
