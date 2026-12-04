#!/bin/sh
# Build "HN Pal.app" with the Command Line Tools (no Xcode).
set -eu
cd "$(dirname "$0")/.."

# The 27.x SDK turns @State into a macro whose plugin ships only with Xcode.
SDK=/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk
if [ -d "$SDK" ] && [ "$(xcode-select -p)" = /Library/Developer/CommandLineTools ]; then
    export SDKROOT="$SDK"
fi

# SwiftPM's default build system fails to start without Xcode ("Unknown error parsing property list").
BUILD_FLAGS="-c release --build-system native"
swift build $BUILD_FLAGS
BIN="$(swift build $BUILD_FLAGS --show-bin-path)"
APP="build/HN Pal.app"

rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp "$BIN/HNPal" "$APP/Contents/MacOS/"
cp -R "$BIN/HNPal_HNPalKit.bundle" "$APP/Contents/Resources/"
cp Resources/Info.plist "$APP/Contents/"
cp Resources/AppIcon.icns "$APP/Contents/Resources/"
codesign --force --sign - "$APP"
echo "Built $PWD/$APP"
