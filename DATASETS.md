# Public ECG databases used by this project

One place for every database the project uses or plans to use, with its link, what it is used for and its state.
Which model was trained on what, and the measured results, are in [MODELS.md](MODELS.md).

No database is stored in this repository. They are downloaded to `~/.polar-h10-validation` by the scripts in
[`desktop/`](desktop): `validate_db.py` (PhysioNet) and `vitaldb_download.py` (VitalDB Arrhythmia, CPSC 2020).
On a Mac, `desktop/vsichki_bazi_start.command` downloads everything in section 2 in one go.

The licence column says what the database page stated when it was last read (31 Dec 2026); "not checked" means the
page has not been read for the licence yet. This is not legal advice - read the page before any commercial use.

## 1. In use (downloaded, in the training or test sets)

| Database | Link | Content | Used for | Licence |
|---|---|---|---|---|
| MIT-BIH Arrhythmia | https://physionet.org/content/mitdb/1.0.0/ | 48 records, 30 min, 360 Hz, beat labels | beat model: training and test | ODC-By (per catalogue) |
| St Petersburg INCART | https://physionet.org/content/incartdb/1.0.0/ | 75 records, 30 min, 257 Hz, beat labels | beat model: training and test | not checked |
| Icentia11k (sample of ~150 patients) | https://physionet.org/content/icentia11k-continuous-ecg/1.0/ | single-lead chest patch, 250 Hz, beat labels | beat model: training and test; the only wearable base with beat labels so far | CC BY-NC-SA (per catalogue): non-commercial, to be replaced before any paid version |
| MIT-BIH Supraventricular (SVDB) | https://physionet.org/content/svdb/1.0.0/ | 78 records, 30 min, 128 Hz, beat labels | beat model: training and test | ODC-By (per catalogue) |
| MIT-BIH Long-Term (LTDB) | https://physionet.org/content/ltdb/1.0.0/ | 7 records, 14-22 h, 128 Hz, beat labels | beat model: training and test | not checked |
| MIT-BIH Normal Sinus Rhythm (NSRDB) | https://physionet.org/content/nsrdb/1.0.0/ | 18 records, ~24 h, 128 Hz, healthy | false-alarm rate | ODC-By (per catalogue) |
| MIT-BIH Noise Stress Test (NSTDB) | https://physionet.org/content/nstdb/1.0.0/ | real electrode-motion, muscle and baseline noise | noise added to MIT-BIH for training | not checked |
| MIT-BIH Malignant Ventricular Ectopy (VFDB) | https://physionet.org/content/vfdb/1.0.0/ | 22 records, 30 min, 250 Hz, rhythm labels only | rhythm model (ventricular fibrillation) | not checked |
| CPSC 2021 (sample) | https://physionet.org/content/cpsc2021/1.0.0/ | Holter excerpts with atrial fibrillation labels | rhythm model (atrial fibrillation) | not checked |

## 2. Queued (downloader ready, not yet downloaded or trained on)

| Database | Link | Content | Planned use | Licence |
|---|---|---|---|---|
| European ST-T (EDB) | https://physionet.org/content/edb/1.0.0/ | 90 records, 2 h, 250 Hz, beat labels | beat model: training | ODC-By (per catalogue) |
| Sudden Cardiac Death Holter (SDDB) | https://physionet.org/content/sddb/1.0.0/ | 23 records, 4-25 h, 250 Hz, beat labels on part of them | beat model: training | ODC-By (per catalogue) |
| Long-Term AF (LTAFDB) | https://physionet.org/content/ltafdb/1.0.0/ | 84 records, 24 h, 128 Hz, beat and rhythm labels | beat model and rhythm model | ODC-By (per catalogue) |
| Long-Term ST (LTSTDB) | https://physionet.org/content/ltstdb/1.0.0/ | 86 records, 21-24 h, 250 Hz, beat labels | beat model: training | ODC-By (per catalogue) |
| VitalDB Arrhythmia | https://physionet.org/content/vitaldb-arrhythmia/1.0.0/ (labels also at https://github.com/vitaldb/arrdb); signals from https://vitaldb.net/dataset/ | 482 surgical patients, lead II, 500 Hz, beat labels N/S/V/U checked by anaesthesiologists | beat model: training | CC BY 4.0 (labels and VitalDB signals) |
| CPSC 2020 | https://www.pastconf.com/icbeb/2020/CSPC2020.html (archive: https://opensz.oss-cn-beijing.aliyuncs.com/ICBEB2020/file/TrainingSet.zip) | 10 records, ~24 h, single-lead wearable, 400 Hz; only V and S beats are marked | wearable test set; training only if the terms allow | none stated on the page |
| BUT QDB | https://physionet.org/content/butqdb/1.0.0/ | 18 records, 24+ h, single-lead wearable with accelerometer, 1000 Hz; signal-quality classes, no beat labels | false beats under wearable noise | CC BY 4.0 |
| Noise Holter Database | https://physionet.org/content/noise-holter-database/1.0.0/ | 6,255 short Holter segments from 258 people, beat labels, noise class and noise type | false beats by noise type | ODC-By 1.0 |
| CU Ventricular Tachyarrhythmia (CUDB) | https://physionet.org/content/cudb/1.0.0/ | 35 records, ~8.5 min, 250 Hz | rhythm model (ventricular flutter/fibrillation) | not checked |
| QT Database (QTDB) | https://physionet.org/content/qtdb/1.0.0/ | 105 fifteen-minute excerpts with P, QRS and T boundaries marked by hand | reference for the QT measurement (our QT and the NeuroKit2 T-end disagree by an estimated 30-40 ms) | ODC-By (per catalogue) |
| MIT-BIH Atrial Fibrillation (AFDB) | https://physionet.org/content/afdb/1.0.0/ | 25 records, 10 h, 250 Hz, rhythm labels | rhythm model (atrial fibrillation) | ODC-By (per catalogue) |
| MIT-BIH ST Change (STDB) | https://physionet.org/content/stdb/1.0.0/ | 28 exercise records, 360 Hz, beat labels | beat model: training (beats during exercise) | ODC-By (per catalogue) |

## 3. Looked at, not used - and why

| Database | Link | Why not (for now) |
|---|---|---|
| BIDMC Congestive Heart Failure | https://physionet.org/content/chfdb/1.0.0/ | beat annotations are automatic and were never corrected by hand |
| SHDB-AF | https://physionet.org/content/shdb-af/1.0.1/ | rhythm labels only (no beat types), 8.3 GB; candidate for the atrial-fibrillation model |
| VTaC | https://physionet.org/content/vtac/1.1/ | labels per alarm, not per beat; candidate test for false "run" alarms |
| Long-term ECG + Wrist PPG AF | https://doi.org/10.5281/zenodo.23921320 | atrial fibrillation only; candidate for the rhythm model |
| PTB-XL, Chapman-Shaoxing, CODE-15%, MIMIC-IV-ECG, ZZU-VADB | https://physionet.org/content/ptb-xl/ , https://physionet.org/content/ecg-arrhythmia/ , https://doi.org/10.5281/zenodo.4916206 , https://physionet.org/content/mimic-iv-ecg/ , https://doi.org/10.6084/m9.figshare.33942946 | 10-second 12-lead records with one diagnosis per record; no per-beat labels and too short for a per-beat model with rhythm context |
| Kaggle ECG Heartbeat Categorization | https://www.kaggle.com/datasets/shayanfazeli/heartbeat | the same MIT-BIH beats, cut out without their neighbouring intervals |
| Public Polar H10 recordings | https://doi.org/10.5281/zenodo.16735771 and Figshare sets "ecg-polar-h10" | same strap, but no beat labels and very large; a small part may be used later as a false-alarm test |
| PPG-DaLiA, WESAD | https://archive.ics.uci.edu/dataset/495/ppg+dalia , https://archive.ics.uci.edu/dataset/465/wesad+wearable+stress+and+affect+detection | chest ECG of healthy people during activity, no beat labels; candidate false-alarm test under motion |
| AHA Database | - | not public (paid) |
| Ningbo First Hospital (idiopathic ventricular arrhythmia) | https://doi.org/10.6084/m9.figshare.c.4668086 | 334 twelve-lead 10-second records labelled by the origin of the arrhythmia, not per beat |
| PhysioNet/CinC Challenge 2017 | https://physionet.org/content/challenge-2017/1.0.0/ | single-lead handheld device, 9-61 s, labels normal / AF / other / noisy per record; candidate for the atrial-fibrillation model and for a noise test |
| MedalCare-XL | on Zenodo (link not checked) | synthetic 12-lead records; real noise from NSTDB is already used |
| MIT-BIH Arrhythmia as CSV (Kaggle) | https://www.kaggle.com/ | the same database as in section 1, in another file format |

## 4. Catalogues that were searched

- https://github.com/aaekay/ecg-datasets - list of public ECG databases with links and licences (read in full, Dec 2026).
- https://github.com/vlbthambawita/ECGDatasets - table of 64 public databases by number of leads (read in full, Jan 2027); its single-lead list adds no database with per-beat labels beyond Icentia11k and VitalDB Arrhythmia.
  The same table is published as a Hugging Face Space ("ECG Datasets"). "Per catalogue" in the licence column means the licence is quoted from this table and has not been read on the database page.

## Independent methods used as a second opinion

[`desktop/second_opinion.py`](desktop/second_opinion.py) replays a recorded file through three published beat detectors from
NeuroKit2 (MIT licence) - NeuroKit, Pan-Tompkins 1985 and Hamilton 2002 - and reports how many of this program's beats
each of them also finds, plus an independent estimate of the end of the T wave. None of them separates ventricular
from normal beats, so this checks beat counting and the QT measurement, not the burden.
The same script has a third, classical counter: a beat found by the NeuroKit detector counts as ventricular when it is
premature (under 85 % of the usual interval), wide (QRS at least 1.25 times the usual width) and followed by a pause.
It shares nothing with this program's detector, templates or model.
torch_ecg (MIT) was looked at: it provides network architectures and dataset loaders but ships no trained weights.

## Notes

- Only recordings with per-beat labels can train the beat model. Databases with rhythm labels serve the rhythm model;
  databases without labels serve only as false-alarm tests.
- Every result quoted for a model is measured on people the model did not see during training (cross-validation by
  patient), unless stated otherwise.
- Own recordings from the strap are not in any training set and are not published.
