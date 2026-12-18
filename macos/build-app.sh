#!/bin/bash
set -e
cd "$(dirname "$0")/.."

APP="MarketLab.app"
ML_MODULE_CACHE="${TMPDIR:-/tmp}/market-lab-module-cache"
mkdir -p "$ML_MODULE_CACHE"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
swiftc macos/MarketLabApp.swift \
  -module-cache-path "$ML_MODULE_CACHE" \
  -o "$APP/Contents/MacOS/MarketLab" \
  -framework Cocoa -framework WebKit
cp macos/Info.plist "$APP/Contents/Info.plist"
echo "Built $PWD/$APP"
