#!/bin/bash
# Строи APK на Mac без Android Studio: сваля еднократно JDK 17, Gradle, Android SDK и Python 3.10 в
# ~/.polar-android-build (около 1,5 GB) и пуска строенето. Вика се от android_build_start.command.
# Употреба: build_on_mac.sh <папка за резултата> <папка с изходния код>
OUT="$1"; SRC="$2"; W="$HOME/.polar-android-build"; mkdir -p "$W"
LOG="$OUT/android_build.log"
exec > >(tee "$LOG") 2>&1
echo "=== строене на APK: $(date '+%Y-%m-%d %H:%M:%S') ==="
ARCH=$(uname -m); echo "процесор: $ARCH; macOS $(sw_vers -productVersion 2>/dev/null)"
fail() { echo "ГРЕШКА: $1"; echo "=== НЕУСПЕХ $(date '+%H:%M:%S') ==="; exit 1; }

# --- JDK 17 ---
if [ ! -x "$W/jdk/Contents/Home/bin/java" ]; then
  echo "Свалям JDK 17 ..."
  A=x64; [ "$ARCH" = "arm64" ] && A=aarch64
  curl -fL --retry 3 -o "$W/jdk.tgz" "https://api.adoptium.net/v3/binary/latest/17/ga/mac/$A/jdk/hotspot/normal/eclipse" || fail "JDK не се свали"
  rm -rf "$W/jdk"; mkdir -p "$W/jdk"; tar -xzf "$W/jdk.tgz" -C "$W/jdk" --strip-components=1 || fail "JDK не се разархивира"; rm -f "$W/jdk.tgz"
fi
export JAVA_HOME="$W/jdk/Contents/Home"; export PATH="$JAVA_HOME/bin:$PATH"
java -version 2>&1 | head -1 || fail "java не тръгва"

# --- Gradle 8.7 ---
if [ ! -x "$W/gradle-8.7/bin/gradle" ]; then
  echo "Свалям Gradle 8.7 ..."
  curl -fL --retry 3 -o "$W/gradle.zip" "https://services.gradle.org/distributions/gradle-8.7-bin.zip" || fail "Gradle не се свали"
  unzip -q -o "$W/gradle.zip" -d "$W" || fail "Gradle не се разархивира"; rm -f "$W/gradle.zip"
fi

# --- Android SDK (само инструментите от командния ред) ---
export ANDROID_HOME="$W/sdk"; export ANDROID_SDK_ROOT="$W/sdk"
SM="$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager"
if [ ! -x "$SM" ]; then
  echo "Свалям Android command-line tools ..."
  curl -fL --retry 3 -o "$W/cmdtools.zip" "https://dl.google.com/android/repository/commandlinetools-mac-11076708_latest.zip" || fail "Android tools не се свалиха"
  rm -rf "$W/cmdtmp"; mkdir -p "$W/cmdtmp" "$ANDROID_HOME/cmdline-tools"; unzip -q -o "$W/cmdtools.zip" -d "$W/cmdtmp" || fail "Android tools не се разархивираха"
  rm -rf "$ANDROID_HOME/cmdline-tools/latest"; mv "$W/cmdtmp/cmdline-tools" "$ANDROID_HOME/cmdline-tools/latest"; rm -rf "$W/cmdtmp" "$W/cmdtools.zip"
fi
if [ ! -d "$ANDROID_HOME/platforms/android-34" ] || [ ! -d "$ANDROID_HOME/build-tools/34.0.0" ]; then
  echo "Приемам лицензите на Android SDK и свалям платформата (няколко минути) ..."
  yes | "$SM" --licenses > /dev/null 2>&1
  "$SM" "platform-tools" "platforms;android-34" "build-tools;34.0.0" 2>&1 | grep -v "^\[" | tail -5 || fail "Android SDK не се свали"
fi
[ -d "$ANDROID_HOME/platforms/android-34" ] || fail "липсва платформата android-34"

# --- Python 3.10 (трябва на Chaquopy при строенето; същата версия като в приложението) ---
if [ ! -x "$W/python/bin/python3.10" ]; then
  echo "Свалям Python 3.10 ..."
  T=x86_64-apple-darwin; [ "$ARCH" = "arm64" ] && T=aarch64-apple-darwin
  URL=$(curl -fsSL "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest" | /usr/bin/python3 -c "
import sys, json
d = json.load(sys.stdin)
c = [a['browser_download_url'] for a in d.get('assets', []) if 'cpython-3.10.' in a['name'] and a['name'].endswith('$T-install_only.tar.gz')]
print(c[0] if c else '')")
  [ -n "$URL" ] || fail "не намерих Python 3.10 за сваляне"
  echo "  $URL"
  curl -fL --retry 3 -o "$W/python.tgz" "$URL" || fail "Python не се свали"
  rm -rf "$W/python"; tar -xzf "$W/python.tgz" -C "$W" || fail "Python не се разархивира"; rm -f "$W/python.tgz"
fi
export PATH="$W/python/bin:$PATH"
python3.10 --version || fail "python3.10 не тръгва"

# --- строене ---
cd "$SRC" || fail "няма изходен код в $SRC"
cp desktop/ecg_live.py desktop/pvc_model.json desktop/rhythm_model.json android/app/src/main/python/ || fail "липсват файловете от desktop/"
echo "Строя (първият път сваля библиотеки, 5-10 минути) ..."
"$W/gradle-8.7/bin/gradle" -p android assembleDebug --no-daemon --console=plain 2>&1 | grep -v "^Download \|^$" 
APK="android/app/build/outputs/apk/debug/app-debug.apk"
[ -f "$APK" ] || fail "строенето не даде APK - виж грешките по-горе"
cp "$APK" "$OUT/polar-h10-ecg.apk" && echo "APK: $OUT/polar-h10-ecg.apk ($(du -h "$APK" | cut -f1))"
echo "=== ГОТОВО $(date '+%H:%M:%S') ==="
