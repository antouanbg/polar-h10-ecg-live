# Trained models and what they were trained on

All databases are public and come from [PhysioNet](https://physionet.org). No recordings from the strap and no
personal data were used for training. Detailed tables: [desktop/VALIDATION.md](desktop/VALIDATION.md) (in Bulgarian).
Training scripts: [desktop/obuchenie](desktop/obuchenie).

The models are plain JSON (gradient-boosted trees exported from scikit-learn `HistGradientBoostingClassifier`) and are
evaluated in pure Python, so the same files can be used by the Android and iOS apps later.

## 1. `desktop/pvc_model.json` - ventricular (PVC) beats

One decision per detected beat, from 41 features of the beat (shape vs. the running template, timing, width, T wave,
noise). Version `v4-2026-12-30`.

| Database | Records | Role |
|---|---|---|
| MIT-BIH Arrhythmia | 44 (paced excluded) | training |
| St Petersburg INCART (lead II) | 75 | training |
| Icentia11k (sample, single-lead chest patch) | 149 | training |

5-fold cross-validation grouped by patient (caught / correct, %): MIT-BIH 89.9 / 89.9, INCART 87.2 / 96.6,
Icentia11k 90.5 / 83.8. Bigeminy episodes caught: 77%.

External check on databases the model never saw:

| Database | Caught | Correct | False PVCs per 24 h |
|---|---|---|---|
| MIT-BIH Long-Term (7 patients) | 83.8% | 97.2% | 253 |
| MIT-BIH Supraventricular (78 patients) | 86.7% | 73.0% | 1962 |
| MIT-BIH Normal Sinus Rhythm (18 healthy, 410 h) | - | - | 2 |
| MIT-BIH with added electrode-motion / muscle noise (NSTDB, 6 dB) | 80.5% | 86.4% | 1050 |

A retrained candidate on all 371 patients (`desktop/obuchenie/v5/pvc_model_kandidat.json`) was not better on average
and is not used.

## 2. `desktop/rhythm_model.json` - rhythms "just in case"

Two small models. Both are an orientation from one lead, not a diagnosis.

**Atrial fibrillation** - 14 features of the last 32 RR intervals, alarm after about a minute of irregular rhythm.

| Database | Role |
|---|---|
| MIT-BIH Arrhythmia, Icentia11k (sample), CPSC 2021 (sample of 238 records) | training; 30 patients with AF |

Cross-validation by patient: 176 of 203 episodes longer than 30 s caught (87%); 3.2 false alarms per 24 h in
records without AF.

**Ventricular fibrillation / flutter and fast ventricular tachycardia** - 5 features of 4 s of the raw trace, alarm
when 4 of the last 8 seconds are positive.

| Database | Role |
|---|---|
| MIT-BIH Malignant Ventricular Ectopy (VFDB), 22 records | positives and negatives |
| MIT-BIH Arrhythmia, INCART, Icentia11k | negatives |

Cross-validation by record: fibrillation/flutter 24 of 27 episodes (89%), delay about 6 s; ventricular tachycardia
longer than 8 s 17 of 25 (68%); 3 false alarms in 233 h of ambulatory recordings.

## 3. Supraventricular beats

No trained model. A model trained with the Supraventricular database was not better than the simple rule
(early beat with normal shape), so the program shows them as "orientation only, no accuracy".

## Licences of the data

Icentia11k is CC BY-NC-SA 4.0, therefore both model files are for non-commercial use only (see [LICENSE](LICENSE)).
The other databases are under open PhysioNet licences; see each database page for its terms and citation.

## Limits

Everything above was measured on public databases recorded with adhesive electrodes, not on recordings from a chest
strap. Accuracy on the strap itself has not been measured against a Holter monitor.
