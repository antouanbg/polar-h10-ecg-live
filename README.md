# polar-h10-ecg-live

Real-time PVC and bigeminy monitor for the **Polar H10** chest strap: live single-lead ECG, PVC burden in %,
bigeminy, couplets and runs, rhythm alerts, and a Holter-style PDF report. Open source. **Not a medical device.**

| Platform | Folder | Status |
|---|---|---|
| PC / Mac (Python; macOS, Linux, Windows) | [desktop/](desktop/) | working, version 2.4.1 |
| Android (Kotlin) | [android/](android/) | planned |
| iOS (Swift) | [ios/](ios/) | planned |

## What it does (desktop)

* records ECG (130 Hz), RR intervals and the strap accelerometer to CSV;
* shows a live table: PVC burden overall / 5 min / 1 h, time in bigeminy, trigeminy, couplets, runs, ventricular
  tachycardia, pauses, QTc (orientation), posture and motion, strap contact;
* alerts for suspected atrial fibrillation and for ventricular fibrillation / fast ventricular tachycardia;
* reconnects by itself, and builds a PDF for the doctor.

The program's screen and messages are in Bulgarian. How to run it: [desktop/README.md](desktop/README.md).

## Models and accuracy

Which model was trained on which database, and what was measured: [MODELS.md](MODELS.md).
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
колан Polar H10. Засега работи частта за компютър - виж [desktop/README.md](desktop/README.md). Не е медицинско изделие.
