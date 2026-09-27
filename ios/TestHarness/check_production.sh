#!/usr/bin/env bash
# Cross-platform local production-readiness gate for the Jcode Cloud iOS app.
# Exit 0 = every locally checkable gate passed.
set -u
cd "$(dirname "$0")/.."

pass=0
fail=0
check() {
    local name="$1"
    shift
    if "$@" >/dev/null 2>&1; then
        echo "PASS  $name"
        pass=$((pass + 1))
    else
        echo "FAIL  $name"
        fail=$((fail + 1))
    fi
}
skip() { echo "SKIP  $1"; }

INFO_PLIST="Sources/JCodeMobile/Info.plist"
plist_has() {
    python3 -c 'import plistlib,sys; value=plistlib.load(open(sys.argv[1],"rb"))
for part in sys.argv[2].split(":"):
    value=value[int(part)] if isinstance(value,list) else value[part]' "$INFO_PLIST" "$1"
}

check "live cloud API and gateway contract" python3 TestHarness/cloud_contract_smoke_test.py
check "SwiftUI design-token lint (minimum 95)" python3 TestHarness/ui_lint.py --min 95
check "reward determinism" bash -c 'cd TestHarness && python3 -m reward.test_determinism'
check "interaction engine determinism" bash -c 'cd TestHarness && python3 -m reward.interaction.test_engine'

if command -v swift >/dev/null 2>&1; then
    check "JCodeKitTests (swift test)" swift test
else
    skip "swift test (Swift is not installed)"
fi

check "privacy manifest exists" test -f Sources/JCodeMobile/PrivacyInfo.xcprivacy
check "privacy manifest is valid plist XML" python3 -c 'import plistlib,sys; plistlib.load(open(sys.argv[1],"rb"))' Sources/JCodeMobile/PrivacyInfo.xcprivacy

if [[ -x /usr/libexec/PlistBuddy ]]; then
    plist_has() { /usr/libexec/PlistBuddy -c "Print :$1" "$INFO_PLIST" >/dev/null 2>&1; }
else
    check "Info.plist is valid XML" python3 -c 'import plistlib,sys; plistlib.load(open(sys.argv[1],"rb"))' "$INFO_PLIST"
fi
check "camera usage string" plist_has NSCameraUsageDescription
check "local network usage string" plist_has NSLocalNetworkUsageDescription
check "export compliance key" plist_has ITSAppUsesNonExemptEncryption
check "launch screen key" plist_has UILaunchScreen
check "URL scheme" plist_has CFBundleURLTypes:0:CFBundleURLSchemes:0
check "app icon set" test -d Sources/JCodeMobile/Assets.xcassets/AppIcon.appiconset
check "foreground reconnect handler" grep -q scenePhase Sources/JCodeMobile/JCodeMobileApp.swift
check "privacy manifest included with app sources" test -f Sources/JCodeMobile/PrivacyInfo.xcprivacy

echo
echo "passed: $pass  failed: $fail"
test "$fail" -eq 0
