#!/bin/zsh
set -e
cd "$(dirname "$0")"
A=Termpad.app
rm -rf $A && mkdir -p $A/Contents/MacOS
swiftc -O main.swift -o $A/Contents/MacOS/termpad \
  -F /System/Library/PrivateFrameworks -framework MultitouchSupport
cat > $A/Contents/Info.plist <<P
<?xml version="1.0" encoding="UTF-8"?>
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>local.termpad</string>
<key>CFBundleName</key><string>Termpad</string>
<key>CFBundleExecutable</key><string>termpad</string>
<key>LSUIElement</key><true/>
<key>NSAppleEventsUsageDescription</key><string>Termpad controls iTerm2 tabs.</string>
</dict></plist>
P
codesign --force --sign - $A
echo "built $A  ->  open $A"
