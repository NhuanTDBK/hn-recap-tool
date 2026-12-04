#!/bin/sh
# Draw the app icon into Resources/AppIcon.icns: sh scripts/make-icon.sh [graphite|orange|silver]
set -eu
cd "$(dirname "$0")/.."

SDK=/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk
if [ -d "$SDK" ] && [ "$(xcode-select -p)" = /Library/Developer/CommandLineTools ]; then
    export SDKROOT="$SDK"
fi

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
SET="$WORK/AppIcon.iconset"
mkdir "$SET"
swift scripts/make-icon.swift "${1:-graphite}" "$WORK/icon.png"
for size in 16 32 128 256 512; do
    sips -z $size $size "$WORK/icon.png" --out "$SET/icon_${size}x${size}.png" >/dev/null
    sips -z $((size * 2)) $((size * 2)) "$WORK/icon.png" --out "$SET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$SET" -o Resources/AppIcon.icns
echo "Wrote $PWD/Resources/AppIcon.icns"
