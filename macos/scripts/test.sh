#!/bin/sh
# Run the Swift tests with the Command Line Tools (no Xcode), which keep Testing.framework out of the search path.
set -eu
cd "$(dirname "$0")/.."

TOOLS=/Library/Developer/CommandLineTools
if [ "$(xcode-select -p)" = "$TOOLS" ]; then
    export SDKROOT="$TOOLS/SDKs/MacOSX26.5.sdk"
    F="$TOOLS/Library/Developer/Frameworks"
    exec swift test --build-system native -Xswiftc -F"$F" -Xlinker -F"$F" \
        -Xlinker -rpath -Xlinker "$F" -Xlinker -rpath -Xlinker "$TOOLS/Library/Developer/usr/lib"
fi
exec swift test
