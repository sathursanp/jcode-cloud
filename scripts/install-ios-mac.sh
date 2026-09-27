#!/usr/bin/env bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [[ -d "/Applications/Xcode.app/Contents/Developer" ]]; then
  export DEVELOPER_DIR="/Applications/Xcode.app/Contents/Developer"
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SIMULATOR=0
DEVICE_UDID=""
TEAM_ID="Z5BL39KX84"
DERIVED_DATA="${TMPDIR:-/tmp}/jcode-cloud-ios-derived-${UID:-$(id -u)}"

usage() {
  cat <<'EOF'
Usage: ./scripts/install-ios-mac.sh [--simulator] [--device UDID] [--team TEAM_ID]

Default: build and install on a connected iPhone.
--simulator  Build and launch on an already booted iOS Simulator.
--device     Choose a connected iPhone by UDID instead of auto-discovery.
--team       Override the Xcode signing team (default: Z5BL39KX84).
EOF
}

while (($#)); do
  case "$1" in
    --simulator)
      SIMULATOR=1
      shift
      ;;
    --device)
      (($# >= 2)) || { echo "--device requires a UDID" >&2; exit 2; }
      DEVICE_UDID="$2"
      shift 2
      ;;
    --team)
      (($# >= 2)) || { echo "--team requires a team ID" >&2; exit 2; }
      TEAM_ID="$2"
      shift 2
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      echo "Unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "This script must run on macOS with Xcode installed." >&2
  exit 1
fi
if ((SIMULATOR)) && [[ -n "$DEVICE_UDID" ]]; then
  echo "Use either --simulator or --device, not both." >&2
  exit 2
fi

for command in xcodebuild swift xcrun; do
  if ! command -v "$command" >/dev/null 2>&1; then
    echo "Required command not found: $command (install Xcode and its command line tools)." >&2
    exit 1
  fi
done

if ! command -v xcodegen >/dev/null 2>&1; then
  if ! command -v brew >/dev/null 2>&1; then
    echo "XcodeGen is missing and Homebrew is unavailable. Install XcodeGen with: brew install xcodegen" >&2
    exit 1
  fi
  brew install xcodegen
fi

echo "== JCodeKit tests =="
cd "$ROOT/ios"
swift test

echo "== Generate Xcode project =="
xcodegen generate
PROJECT="$ROOT/ios/JCodeMobile.xcodeproj"
APP_BUNDLE_ID="com.jcode.cloud"

if ((SIMULATOR)); then
  DEVICE_UDID="$(xcrun simctl list devices booted | awk '
    /\(Booted\)/ {
      for (i = 1; i <= NF; i++) {
        value = $i
        gsub(/[()]/, "", value)
        if (length(value) >= 32 && value ~ /^[[:xdigit:]-]+$/) {
          print value
          exit
        }
      }
    }
  ')"
  if [[ -z "$DEVICE_UDID" ]]; then
    echo "No booted iOS Simulator found. Boot one in Simulator.app and retry." >&2
    exit 1
  fi
  echo "== Build for simulator $DEVICE_UDID =="
  xcodebuild -quiet -project "$PROJECT" -scheme JCodeMobile -configuration Debug \
    -destination "platform=iOS Simulator,id=$DEVICE_UDID" \
    -derivedDataPath "$DERIVED_DATA" CODE_SIGNING_ALLOWED=NO build
  APP_PATH="$DERIVED_DATA/Build/Products/Debug-iphonesimulator/JCodeMobile.app"
  echo "== Install and launch =="
  xcrun simctl install "$DEVICE_UDID" "$APP_PATH"
  xcrun simctl launch "$DEVICE_UDID" "$APP_BUNDLE_ID"
else
  if [[ -z "$DEVICE_UDID" ]]; then
    DEVICE_UDID="$(xcrun devicectl list devices 2>&1 | awk '
      tolower($0) ~ /iphone/ && (tolower($0) ~ /connected/ || tolower($0) ~ /(^|[[:space:]])available([[:space:]]|$)/) {
        for (i = 1; i <= NF; i++) {
          value = $i
          gsub(/[()]/, "", value)
          if (length(value) >= 20 && value ~ /^[[:xdigit:]-]+$/) {
            print value
            exit
          }
        }
      }
    ')"
  fi
  if [[ -z "$DEVICE_UDID" ]]; then
    echo "No connected iPhone found. Connect one or pass --device <UDID>." >&2
    echo "Detected devices:" >&2
    xcrun devicectl list devices >&2 || true
    exit 1
  fi
  echo "== Build for iPhone $DEVICE_UDID =="
  xcodebuild -quiet -project "$PROJECT" -scheme JCodeMobile -configuration Debug \
    -destination "generic/platform=iOS" -allowProvisioningUpdates \
    -derivedDataPath "$DERIVED_DATA" CODE_SIGN_STYLE=Automatic \
    DEVELOPMENT_TEAM="$TEAM_ID" build
  APP_PATH="$DERIVED_DATA/Build/Products/Debug-iphoneos/JCodeMobile.app"
  echo "== Install on iPhone =="
  xcrun devicectl device install app --device "$DEVICE_UDID" "$APP_PATH"
  echo "== Launch on iPhone =="
  xcrun devicectl device process launch --device "$DEVICE_UDID" "$APP_BUNDLE_ID" || \
    echo "App installed, but launch was unavailable. Check that the iPhone is awake and connected."
fi

echo "Done."
