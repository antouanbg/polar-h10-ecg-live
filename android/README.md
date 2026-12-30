# Android

Early test version (0.1). Kotlin app on top of the official Polar BLE SDK; the counting is done by the same Python
code and the same trained models as the desktop program (`desktop/ecg_live.py`), run inside the app with Chaquopy,
so the numbers are the same on both.

* connects to the Polar H10 by itself, keeps working with the screen locked (foreground service);
* green-on-black text screen: pulse, rhythm, PVC burden, bigeminy, couplets, runs, ECG strip, events;
* writes the same CSV files as the desktop program (app folder, `записи/YYYY-MM-DD/`); the `[ ЗАПИСИ ]` button
  zips the current recording and opens the share sheet (Viber, Drive, e-mail).

Not yet: alarm settings (vibration / sound), automatic upload to Google Drive.

The APK is built by GitHub Actions on every change and published under the `android-latest` release.
Font: Handjet (SIL Open Font License). Questions: support@novacom.bg

Ранна пробна версия. Не е медицинско изделие.
