#!/bin/bash
# Builds the two small ROM APKs (unsigned): ShomerSetup.apk and ShomerDefaults-overlay.apk.
# usage: build_small_apks.sh <build-tools dir> <android.jar> <out dir>
set -euo pipefail
BT=$1; AJAR=$2; OUT=$3
HERE=$(cd "$(dirname "$0")/.." && pwd)
W=$(mktemp -d); mkdir -p "$OUT"
# setup app
mkdir -p $W/setup/classes $W/setup/dex
"$BT/aapt2" compile --dir "$HERE/setup-app/res" -o $W/setup/res.zip
"$BT/aapt2" link -I "$AJAR" --manifest "$HERE/setup-app/AndroidManifest.xml" -o $W/setup/base.apk $W/setup/res.zip --min-sdk-version 30 --target-sdk-version 30
javac -source 8 -target 8 -nowarn -bootclasspath "$AJAR" -cp "$AJAR" -d $W/setup/classes $(find "$HERE/setup-app/src" -name '*.java') 2>&1 && true
"$BT/d8" --min-api 30 --lib "$AJAR" --output $W/setup/dex $(find $W/setup/classes -name '*.class')
cp $W/setup/base.apk $W/setup/u.apk
(cd $W/setup/dex && zip -q -X ../u.apk classes.dex)
"$BT/zipalign" -f -p 4 $W/setup/u.apk "$OUT/ShomerSetup.apk"
# overlay
"$BT/aapt2" compile --dir "$HERE/overlay/res" -o $W/ov.zip
"$BT/aapt2" link -I "$AJAR" --manifest "$HERE/overlay/AndroidManifest.xml" -o $W/ov.apk $W/ov.zip --min-sdk-version 30 --target-sdk-version 30
"$BT/zipalign" -f -p 4 $W/ov.apk "$OUT/ShomerDefaults-overlay.apk"
rm -rf $W
ls -l "$OUT"
