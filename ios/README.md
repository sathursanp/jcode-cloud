# Jcode Cloud for iOS

Jcode Cloud is a native, pure SwiftUI companion for the Jcode Cloud control
plane. Its four tabs are **Chat**, **Dashboard**, **Brain**, and **Graphs**.
The app uses the local `JCodeKit` Swift package for transport and protocol
logic, while the SwiftUI app owns navigation and presentation.

## One-tap Tailscale auto-connect

The app signs in with a username and password at `POST /api/v2/auth/login`
(`client: "device"`). The API returns a per-device bearer token, which is the
only credential the app keeps (in the Keychain). Every REST call and the
gateway WebSocket at `/api/v2/gateway/ws` send `Authorization: Bearer`. The
focused session comes from `GET /api/v2/gateway/focus`. A 401 signs the device
out. The gateway is never addressed directly, and there is no pairing-code flow.
Base URLs may be `http(s)://host[:port]`, so public HTTPS hosting works.

The Mac or iPhone must be connected to the same Tailscale network as Jcode
Cloud, and the configured API and gateway addresses must be reachable from that
device.

## Appearance and notifications

Settings has an **Appearance** picker (System, Light, Dark; System is the
default) and a **Notifications** section. Turning notifications on asks iOS
for permission, then registers the device's APNs token with the active
server. The four event switches choose what that server sends. Switching
servers moves the registration; removing a server or turning notifications
off removes it. Debug builds register as `sandbox`, release builds as
`production`.

Push needs the Push Notifications capability on the app ID (the app ships
`JCodeMobile.entitlements` with `aps-environment`) and an APNs key on the
server; see "Push notifications" in the root README.

## Build, test, and install from a Mac

From the repository root, connect an iPhone by USB or Wi-Fi and run:

```sh
./scripts/install-ios-mac.sh
```

The script verifies `JCodeKitTests` with `swift test`, generates
`JCodeMobile.xcodeproj` with XcodeGen, builds the Debug app, and installs it on
the first connected iPhone. Use `--device <UDID>` to choose a device and
`--team <TEAM_ID>` to override the signing team. XcodeGen is installed with
Homebrew when it is missing.

To build and launch in an already booted iOS Simulator instead:

```sh
./scripts/install-ios-mac.sh --simulator
```

The physical-device path uses automatic signing and may ask Xcode to authenticate
or register the device. The default development team is `TAS6ARKDN7` and the
bundle identifier is `com.jcode.cloud`.

## Local checks

```sh
cd ios
swift test
./TestHarness/check_production.sh
```

`check_production.sh` runs the cloud API and gateway contract smoke test, SwiftUI
design-token lint, deterministic reward checks, plist/privacy checks, and Swift
package tests when Swift is installed. The cloud contract test expects the API
on `127.0.0.1:8080` or `127.0.0.1:8081` and the gateway on `127.0.0.1:7643`.
