# Bug log

Every defect found in the program, newest first: what went wrong, how it showed, what was changed, and in which
version. Open problems and known limits are at the top. New features are not listed here - see the version notes at
the head of [`desktop/polar_h10_read.py`](desktop/polar_h10_read.py) and the commit history.

Versions: desktop / Android. "Checked on" says what the fix was verified against; where it says "not on a device",
the fix has not been confirmed on real hardware.

## Open problems and known limits

| # | Problem | Effect | Workaround / plan |
|---|---|---|---|
| O1 | The APK built by GitHub Actions and the APK built on a Mac are signed with different debug keys. | Android refuses to install one over the other ("App not installed"). | Always update from the same source as the installed copy. Plan: one fixed signing key for both builds (a private key kept outside the repository). |
| O2 | Beat model on people it has not seen: 85-92 % of ventricular beats found, 73-97 % of the flagged beats correct (cross-validation by patient, see [MODELS.md](MODELS.md)). Earlier figures of 97-98 % for MIT-BIH and INCART were measured on training data. | Burden can be under- or over-counted by a few percent on a new person. | More annotated databases ([DATASETS.md](DATASETS.md)) and new waveform features; extra training passes on the same data did not help. |
| O3 | Supraventricular beats are not reliable. | Shown as "orientation only". | No fix planned until the ventricular model is settled. |
| O4 | A "vulnerable zone" (R-on-T) event can be triggered by a motion artefact. | Rare false event. | Each such event must be checked on the trace; the program says so in the event text. |
| O5 | In an hour with many "unclear" beats the burden for that hour is computed on fewer beats. | The hourly figure is less certain. | The count of unclear beats is shown next to it. |
| O6 | Movesense MD support has only been run against a simulated sensor. | Unknown behaviour on a real device (firmware, units, sample width). | Test when the sensor arrives. |
| O7 | The database downloaders (`validate_db.py --more-bases`, `vitaldb_download.py`) have only been run against simulated server replies. | A URL or file layout may differ from what the script expects. | First real run will show; the scripts skip what is missing and can be re-run. |
| O8 | A "run of 3" can be reported inside plain bigeminy when the normal-timed beat between two PVCs has a mixed shape (fusion-like). | Seen 2027-01-01 21:02:51: W (561 ms) - beat at 1185 ms, the time of the normal beat, shape between normal (0.80) and PVC (0.91) - W (561 ms); reported as "run", "accelerated ventricular rhythm 3 beats, 69/min". The learned usual interval was the post-PVC interval (1338 ms), so the middle beat counted as "early". Not a fast run. | Open: a beat that arrives at the normal-beat time inside bigeminy should not extend a run; to be designed and checked on MIT-BIH/INCART first. |

## Fixed

| Version | Bug | How it showed | Fix | Checked on |
|---|---|---|---|---|
| 2.7.8 / 0.6.8 | Electrode spike counted as a weak beat; single wrong QTc reading raised an alarm. | (1) A 3 mV spike while getting up was labelled weak and raised "vulnerable zone": the rules had marked it unclear for its amplitude, but the model overrode them. (2) "Long QTc 532 ms" from one measurement on a wandering baseline, while the trace was normal. | (1) A peak above 2.5 mV and above 3x the usual amplitude can no longer be turned into a weak beat by the model. (2) The long-QTc alarm needs two consecutive measurements above the limit. | Replay of the night recording that showed both (neither event appears); a 13.5 h recording: weak beats 1850 instead of 1856, same three couplets; a 10 h night recording: 191 instead of 192. Not on a device. |
| 2.7.7 / 0.6.7 | The screen looked frozen after a "vulnerable zone" event. | For 60 s the pulse number was replaced by the red warning, so nothing on the pulse row changed and the app seemed stuck. | The pulse number stays visible in front of the warning. | Build only. Not on a device. |
| 2.7.6 / 0.6.6 | False "vulnerable zone" (R-on-T) and false single weak beats at the start of an artefact. | An R-on-T event where the trace showed the first peak of a motion artefact; the same peak was also counted in the burden. | The rule of 2.7.5 now also covers a single weak beat: if two of the next three beats are unclear, it becomes "unclear", and its R-on-T event and QT margin are withdrawn. | Replay of a 13.5 h recording: the R-on-T event is withdrawn, three couplets remain; a 10 h night recording: 192 weak beats instead of 195, burden 0.58 % instead of 0.59 %. Not on a device. |
| replay | Replaying a recorded file ignored interruptions in the stream. | Beats on both sides of a lost-connection gap were joined, which produced a false couplet, and the time of day drifted by the total length of the gaps (15 minutes in one day-long file). The live program was not affected: it resets on every interruption. | The replay used for the daily summary now reads the real timestamps and resets at every gap longer than 0.5 s, as the live program does. | The same 13.5 h recording: the false couplet is gone. |
| 2.7.5 / 0.6.5 | False "couplet" at the start of an electrode artefact. | Event "couplet" where the trace showed a 3 mV step with a slow return (electrode contact disturbed) and the accelerometer showed no body movement, so the motion gate did not apply. The first two artefact peaks were counted as weak beats. | A couplet or run that is followed at once by unclear beats (two of the next three) is withdrawn: its beats become "unclear" and a "correction" event is written. | Replay of the recording that showed it (couplet withdrawn, weak beats 5 -> 3); a 13.5 h recording keeps its 4 couplets and all totals; a 10 h night recording unchanged. Not on a device. |
| 2.7.4 / 0.6.4 | False "pause" right after an artefact. | Event "pause 4.0 s without a beat" while the trace showed regular beats; they were small after the artefact and the detector missed them. | No pause is announced when an unclear beat occurred up to 8 s before the gap began. | Replay of the recording that showed it (event gone, beat totals unchanged) and of a 13.5 h recording (totals and events unchanged). Runs on the phone. |
| 2.7.3 / 0.6.3 | Counting got stuck on "unclear" after strong artefacts. | After the strap was moved, every beat was labelled "unclear" for 30 minutes until the recording was restarted; the screen froze on one pulse value and "checking the direction". The template and the usual interval had been learned from the artefacts, and no rule ever discarded them. | After 12 consecutive unclear beats at regular intervals the template, amplitude and usual interval are learned again from scratch. | Replay of the same recording: recovers within about a minute; the other 13 hours and a 10 h night recording give identical numbers. Runs on the phone. |
| 2.7.2 / 0.6.2 | Movesense samples assumed to be 32-bit. | Would have decoded 16-bit packets as garbage. Found by reading a working open-source client, before any device test. | Sample width (int16 / int32) is detected from the first packets; the motion stream is subscribed before ECG; an unsupported rate is treated as "no data", not as an error. | Simulated sensor, both widths. Not on a device. |
| 2.7.1 / 0.6.1 | Movesense microvolt factor rounded (0.381). | Amplitudes off by 0.1 %. | Exact published factor 0.381469726563. | Simulated sensor. Not on a device. |
| 2.6.1 / 0.5.1 | False "pause" and "missed beat" alarms when the signal returned. | Alarms while the strap was being re-seated. | Settling needs 6 consecutive regular beats (not just 6 beats), at most 20 beats; no pause alarms for 20 s afterwards or right after unclear beats. | Replay of the recording that showed it: the four false events gone, totals unchanged. |
| 2.6.0 / 0.5.0 | Movesense: one dropped packet restarted learning. | 1 % packet loss produced over a thousand unclear beats in the simulated test. | Gaps up to 0.5 s are filled by interpolation instead of resetting the engine. | Simulated sensor with 1 % and 5 % loss. Not on a device. |
| 0.5.0 | Android build failed: two methods with the same JVM signature (`setBattery`). | No APK from that commit. | Method renamed. | Build passes on GitHub Actions and on a Mac. |
| CI | Parallel GitHub Actions builds collided while publishing the release. | Two runs failed with "Not Found" when deleting the same asset. | One Android build at a time (`concurrency`). | Later runs succeed. |
| 2.5.0-2.6.0 | Board showed "-0,0 %" and cut the signal row. | Cosmetic. | Formatting fixed. | Simulated run. |
| 0.2.1 | Android: sample timestamps stepped backwards at packet boundaries. | Uneven times in the ECG file. | Timestamps are spread evenly over each packet. | Recordings from the phone. |
| 0.1.2 | Android: overnight recording could be stopped by battery optimisation. | Recording ended when the phone slept. | The app asks for a battery-optimisation exemption. | Recordings of about 10 h (night) and 13.5 h (day) ran to the end. |
| 0.1.1 | Android: ECG stream failed when the strap was busy; the screen was clipped on small displays. | "Stream failed", missing rows. | Retry with a clear message; the screen scrolls. | On the phone. |
| build | Mac build script downloaded a wrong Python 3.10 package. | Build stopped. | Download fixed. | Mac build. |
| downloader | Empty `.part` files left behind for annotation types a database does not have. | Clutter; re-runs retried them. | The file is written only after the download succeeds. | Simulated server. |
| 2.2.1 | Pulse row showed a meaningless number on an early beat or a long gap. | Misleading pulse. | A red mark instead of a number. | Recordings. |
| 2.0.1 | Supraventricular beats were presented as if reliable. | Wrong confidence. | Marked "orientation only, no accuracy" everywhere (see O3). | - |
| 1.3.2 | False couplet / run right after the signal returned. | Normal beats counted as weak while the template was stale. | The template is learned again and the first beats are not counted (later tightened in 2.6.1). | Recordings. |
| 1.3.1 | Strap direction was not re-checked after the strap was taken off. | Stale "inverted" state. | Direction is determined again after every interruption. | Recordings. |
| 1.2.1 | Inverted strap recognised slowly and unreliably. | Wrong QT, wrong template. | Faster and more robust sign. | Recordings. |

## How a bug is handled

1. Reproduce it by replaying the recorded ECG file through the same engine (`ecg_live.py`), outside the app.
2. Fix it, then replay that recording and at least one long unrelated recording to confirm that nothing else moved.
3. Patch number goes up (X.Y.**Z**), desktop and Android together, and the entry is added here.
