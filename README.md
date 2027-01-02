# polar-h10-ecg-live

Real-time PVC and bigeminy monitor for the **Polar H10** chest strap: live single-lead ECG, PVC burden in %,
bigeminy, couplets and runs, rhythm alerts, and a Holter-style PDF report. Open source. **Not a medical device.**

| Platform | Folder | Status |
|---|---|---|
| PC / Mac (Python; macOS, Linux, Windows) | [desktop/](desktop/) | working, version 2.11.0 |
| Android (Kotlin + the same Python engine) | [android/](android/) | test build, version 0.15.0 - [download the APK](https://github.com/antouanbg/polar-h10-ecg-live/releases/tag/android-latest) |
| iOS (Swift) | [ios/](ios/) | planned |
| Second sensor: Movesense MD | [movesense/](movesense/) | driver written and tested against a simulated sensor only; off by default; sensor ordered |
| Third sensor: Wellue/Viatom O2Ring (oxygen) | [android/](android/) (`O2RingClient.kt`, `bridge_o2.py`) | live SpO2, pulse, drops and low-oxygen events on a third screen; own files `O2Ring_*.csv`; protocol taken from [viatom-ble](https://github.com/ecostech/viatom-ble) (MIT); connection and live values confirmed on a real O2Ring on 2027-01-02; history page with graphs for all stored ring recordings; off by default; not a reference for bigeminy |
| Backend for patients, doctors and reports | [backend/](backend/) | stage 1: accounts and roles, doctor-patient link both ways, upload, analysis worker, per-upload report; tests pass, real recordings give the same counts as the desktop replay; Docker setup written but not yet run |

## What it does (desktop)

* records ECG (130 Hz), RR intervals and the strap accelerometer to CSV;
* shows a live table: PVC burden overall / 5 min / 1 h, time in bigeminy, trigeminy, couplets, runs, ventricular
  tachycardia, pauses, QTc (orientation), posture and motion, strap contact;
* alerts for suspected atrial fibrillation and for ventricular fibrillation / fast ventricular tachycardia;
* reconnects by itself, and builds a PDF for the doctor.

* measures how long after the end of QT each PVC arrives, and flags a PVC that falls before the end of QT
  ("vulnerable zone", to be checked on the trace).

The program's screen and messages are in Bulgarian. How to run it: [desktop/README.md](desktop/README.md).

## Android

The phone app shows the same numbers as the desktop program, because it runs the same Python engine and the same
models. It connects to the strap by itself, keeps recording with the screen locked, writes the same CSV files, and
shares a recording as a ZIP. Details, limits and what has been tested: [android/README.md](android/README.md).

## Technology

| Part | What is used |
|---|---|
| Beat and rhythm engine (shared) | Python 3, NumPy; `desktop/ecg_live.py` - rules plus gradient-boosted trees stored as plain JSON and evaluated by the program itself |
| Desktop | Python 3, [bleak](https://github.com/hbldh/bleak) and [bleakheart](https://github.com/fsmeraldi/bleakheart) for Bluetooth LE, Matplotlib for the PDF report |
| Android | Kotlin, [Polar BLE SDK](https://github.com/polarofficial/polar-ble-sdk) 5.1.0 (RxJava 3), [Chaquopy](https://chaquo.com/chaquopy/) 17.2 running Python 3.10 + NumPy inside the app, a foreground service; plain Android views, no UI framework |
| Android build | Gradle 8.7, Android Gradle Plugin 8.5.2, Kotlin 1.9.24, JDK 17; built by GitHub Actions and by `android/build_on_mac.sh` |
| Model training | scikit-learn `HistGradientBoostingClassifier`, cross-validation by patient; scripts in `desktop/obuchenie/` |
| Training and test data | PhysioNet: MIT-BIH Arrhythmia, INCART, Icentia11k, SVDB, LTDB, NSRDB, NSTDB, VFDB; CPSC 2021 - see [MODELS.md](MODELS.md) |
| iOS (planned) | Swift with the Polar BLE SDK for iOS |

## Models and accuracy

Which model was trained on which database, and what was measured: [MODELS.md](MODELS.md).
Every public database used or planned, with links: [DATASETS.md](DATASETS.md).
Every bug found, fixed or still open: [BUGS.md](BUGS.md).
Short version, on public databases (not on strap recordings): PVC beats 84-90% caught, bigeminy episodes 77%,
atrial fibrillation episodes 87%, ventricular fibrillation 89%; 2 false PVCs per 24 h in healthy people.

## Limits

One lead at 130 Hz cannot show ST changes (ischaemia) or locate the focus. Accuracy on the strap itself has not been
measured against a Holter monitor. Results are for a conversation with a doctor, not for diagnosis.

## Licence

Code: MIT. The trained model files are for non-commercial use only (CC BY-NC-SA 4.0), because the training data
includes Icentia11k - see [LICENSE](LICENSE).

---

**На български:** програма за следене на живо на камерните екстрасистоли ("слабите удари") и бигеминията с гръден
колан Polar H10. Работят частта за компютър ([desktop/README.md](desktop/README.md)) и пробна версия за Android
([android/README.md](android/README.md)). Не е медицинско изделие.
