# Android

Test build, version 0.8.0. **Not a medical device.**

Kotlin app on top of the official Polar BLE SDK. The counting is done by the same Python code and the same trained
models as the desktop program (`desktop/ecg_live.py`, `pvc_model.json`, `rhythm_model.json`), run inside the app
with Chaquopy, so the numbers are the same on both.

## Install

Download `polar-h10-ecg.apk` from the [android-latest release](https://github.com/antouanbg/polar-h10-ecg-live/releases/tag/android-latest) and open it on
the phone (Android 8.0 or newer, 64-bit ARM). It is a debug build signed with a test key, so Android asks for
permission to install from an unknown source. On first start allow Bluetooth and notifications, and allow the app to
run without battery restrictions - otherwise the system may stop a long recording.

Only one program can take the ECG stream from the strap at a time: stop the desktop program and Polar Flow first.

## What it does

* connects to the Polar H10 by itself and reconnects after a drop; keeps working with the screen locked
  (foreground service);
* green-on-black text screen in the style of an 80s terminal; one column on a phone, two columns on a wide or
  unfolded screen;
* shows pulse, rhythm, PVC burden (overall / 5 min / 1 h), time in bigeminy, couplets, runs, ventricular
  tachycardia, pauses, QTc, posture and motion, strap contact and strap battery;
* live ECG strip and a pulse-over-time graph that marks the intervals with PVCs;
* events on a separate page;
* margin between each PVC and the end of QT; a PVC before the end of QT is flagged in red as "vulnerable zone";
* writes the same CSV files as the desktop program (`PolarH10_ecg/beats/events/acc_*.csv`, app folder,
  `записи/YYYY-MM-DD/`) while recording; the `[ ЗАПИСИ ]` button zips the current recording and opens the share
  sheet (Viber, Drive, e-mail). About 14 MB of CSV per hour, 2 MB zipped.

## What has been tested

* Version 0.1.0 recorded a full night on a Samsung Z Fold: 9 h 50 min, one 3-second gap, files read by the desktop
  code with identical beat counts.
* A later build (events page, vulnerable-zone flag) has been seen running on the phone for a full day
  (8.4 h recording, 31.12.2026). The second-sensor code added in 0.5.0 has not been tried with a real sensor.

## Second sensor (Movesense MD)

Version 0.5.0 can also read a Movesense MD sensor: page `[ СЕНЗОРИ ]`, switch `[ MOVESENSE: ВКЛ ]`. It is off by
default, counts separately and writes its own `Movesense_*.csv` files. Written from the documentation and checked
only against simulated packets - **not yet tried with a real sensor**. See [../movesense/](../movesense/).

## Not yet

Alarm settings (vibration / sound when a value crosses a level), automatic upload to Google Drive, recording into
the strap's own memory (for swimming), a signed release build.

## How it is built

| Part | Version |
|---|---|
| Language | Kotlin 1.9.24, JVM target 17 |
| Android | minSdk 26, compileSdk / targetSdk 34; plain views, no UI framework |
| Strap | Polar BLE SDK 5.1.0 (RxJava 3.1.6, RxAndroid 3.0.2): ECG 130 Hz and accelerometer streams |
| Python inside the app | Chaquopy 17.2.0, Python 3.10, NumPy; `app/src/main/python/bridge.py` feeds the samples to `ecg_live.py` and returns the state as JSON once a second |
| Build | Gradle 8.7, Android Gradle Plugin 8.5.2, JDK 17 |
| Font | Handjet (SIL Open Font License) |

Two ways to build:

* **GitHub Actions** (`.github/workflows/android.yml`): every change to `android/` or to the engine builds the APK
  and replaces the file in the `android-latest` release. One build at a time.
* **On a Mac, without Android Studio**: `android/build_on_mac.sh` downloads JDK 17, Gradle, the Android
  command-line tools and Python 3.10 into `~/.polar-android-build` (nothing is installed system-wide) and builds
  the same APK.

The model files are for non-commercial use only (see [LICENSE](../LICENSE)). Questions: support@novacom.bg

---

**На български:** пробна версия на приложението за Android. Показва същите числа като програмата за компютър,
защото смята със същия код и същите модели. Записва и при заключен екран; бутонът `[ ЗАПИСИ ]` изпраща записа като
ZIP. На телефон е проверена само версия 0.1.0 (цяла нощ запис); по-новите още не са пробвани. Не е медицинско изделие.
