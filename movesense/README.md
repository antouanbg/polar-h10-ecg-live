# Movesense MD - second ECG source (planned)

Status: **plan only, nothing here has been run on a device yet.** The sensor (Movesense MD Developer Kit) has been
ordered. Every item marked *to verify* must be checked on the real sensor before it is relied on.

## Why add it

| What it adds | Why it matters here |
|---|---|
| A second ECG lead (glue-on patch electrodes can be placed at another angle than the chest strap) | A PVC that looks like a normal beat in one lead usually differs in another; two leads allow a vote |
| A certified reference (Class IIa medical device) worn together with the Polar H10 | Beat-by-beat comparison gives the first accuracy figures for the strap itself, not only for public databases |
| Sample rates up to 512 Hz (256 Hz or lower over Bluetooth) | Sharper QRS width and end-of-T measurement, so a better QT and coupling-to-QT margin |
| 9-axis motion (accelerometer + gyroscope + magnetometer) | Better posture and motion detection than the strap accelerometer alone |
| An artefact in one lead can be checked against the other | Fewer false "vulnerable zone" and false PVC events caused by electrode noise |

## What the sensor provides (from the manufacturer's documentation)

* raw single-channel ECG at 125 / 128 / 200 / 250 / 256 / 500 / 512 Hz; the manufacturer recommends 125-200 Hz and
  advises against more than 256 Hz over Bluetooth;
* ECG bandwidth 0.5-40 Hz, 15-bit resolution; output is unitless integers, a `/mV` resource also exists
  (*to verify*: the exact conversion factor);
* heart rate and R-R intervals (1 ms resolution only together with 125 Hz ECG, otherwise 8 ms);
* acceleration, gyroscope, magnetometer at 12.5-208 Hz;
* resources: `/Meas/ECG/{rate}`, `/Meas/ECG/Info`, `/Meas/IMU9/{rate}`, `/Meas/HR`.

Wearing: ECG needs the chest belt or the glue-on patch electrodes. The wrist mount in the kit has no electrodes, so
on the wrist the sensor gives motion only, no ECG.

## How it fits into this project

One engine, several sources. `desktop/ecg_live.py` stays the only place where beats are classified.

1. **Source layer.** A small common interface: `connect()`, a stream of `(samples in microvolts, time of the last
   sample)`, a stream of motion, `battery()`. Today's Polar H10 code becomes the first implementation, Movesense
   the second. Desktop: Python with `bleak`. Android: Kotlin.
2. **Sample rate.** The engine and both models work at 130 Hz. Movesense data is resampled to 130 Hz on input
   (planned: record at 200 Hz, keep the raw file, feed the engine a resampled copy). No retraining needed for a
   first version. *To verify*: that beat counts on a resampled public record match the 130 Hz result.
3. **Bluetooth protocol.** Two options, *to verify* on arrival which one the delivered firmware supports:
   the GATT Sensor Data Protocol (plain Bluetooth LE, same code path on desktop and Android), or the vendor's
   MDS library (Android / iOS only). GSP may require flashing the GSP sample firmware.
4. **Files.** Same CSV layout with a source tag in the name: `Movesense_ecg_*.csv`, `Movesense_acc_*.csv`, and the
   same `beats` / `events` files, so the report and Helti scripts read them unchanged.
5. **Two sources at once.** Each source runs its own engine instance. A third step aligns the two beat lists in
   time (by R peaks, tolerance about 80 ms) and writes a merged list:
   * beat seen in both, same label: accepted;
   * PVC in one lead, normal in the other: kept as PVC only if the timing is premature in both;
   * beat seen in one lead only while the other lead is clean: counted as artefact, not as a beat.
6. **Screen.** One more line per source (connection, battery, contact) and a combined burden; the per-source
   numbers stay visible, so a disagreement is seen, not hidden.

## Order of work

1. Sensor arrives: read `/Meas/ECG/Info`, record 10 minutes at rest with the belt, check units and rate.
2. Desktop reader that only records (no analysis) - to see the signal and the dropouts.
3. Feed the recording through the engine offline; compare with a Polar H10 recording made at the same time.
4. Live analysis on desktop, then Android.
5. Two-source merge, first offline on simultaneous recordings, then live.
6. Simultaneous recording with a clinical Holter (planned for January) with both sensors on.

## Open questions

* Can the chest belt of the Polar H10 and the Movesense belt be worn together, or must Movesense use the patch
  electrodes? (Patch electrodes give the more useful second direction anyway.)
* Battery: CR2025 coin cell, about 7 days of continuous ECG at 256 Hz according to the data sheet - *to verify*
  with streaming over Bluetooth.
* Whether retraining the beat model at a higher sample rate is worth it; decide after step 3.
