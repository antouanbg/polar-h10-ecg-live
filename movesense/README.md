# Movesense MD - second ECG source (planned)

Status: **the driver is written, but nothing here has been run on a real sensor yet.** The sensor (Movesense MD
Developer Kit) has been ordered. Every item marked *to verify* must be checked on the real sensor before it is relied on.

What exists now (desktop 2.6.0, Android 0.5.0):

* `desktop/movesense_gsp.py` - packet decoding for the GATT Sensor Data Protocol, sensor-clock mapping, resampling
  200 Hz -> 130 Hz, filling of short dropouts. Shared by desktop and Android.
* `desktop/movesense_source.py` - desktop connection (bleak), own engine instance, own files `Movesense_*.csv`.
* `desktop/movesense_test.py` - turns a real Polar H10 recording into the packet stream a Movesense would send and
  compares the result with direct counting. On a 60-minute recording: 44 PVCs both ways, burden 1.25% both ways;
  with 1% of packets dropped 43 PVCs, with 5% dropped 39.
* Android: `MovesenseClient.kt` (plain Bluetooth LE) and `bridge_ms.py` (second, independent engine instance).

It is **off by default** so that it cannot disturb Polar H10 recording:

* desktop: start with `--movesense`, or put an empty file `movesense_on.txt` next to the program. Keys `1` / `2` /
  `3` switch the screen: Polar H10, Movesense, both side by side;
* Android: page `[ СЕНЗОРИ ]` -> `[ MOVESENSE: ВКЛ ]`; the same page shows both sensors side by side and chooses
  which one the main screen shows.

Each sensor counts on its own. Merging the two beat lists (section "Two sources at once") is not written yet.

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
* ECG bandwidth 0.5-40 Hz, 15-bit resolution; output is unitless integers; published conversion factor
  1 LSB = 0.000381469726563 mV (used here; amplitude still *to verify* against the real sensor);
* live streaming over GSP needs sensor firmware 2.3.0 or later (2.3.1 for the MD variant); the Movesense Showcase
  app can update the firmware; the vendor's own Python client (`movesense-device-lib`, `samples/gatt_sensordata_app`)
  is the reference to check this driver against;
* heart rate and R-R intervals (1 ms resolution only together with 125 Hz ECG, otherwise 8 ms);
* acceleration, gyroscope, magnetometer at 12.5-208 Hz;
* resources: `/Meas/ECG/{rate}`, `/Meas/ECG/Info`, `/Meas/IMU9/{rate}`, `/Meas/HR`.

Cross-checked against an independent open-source project that was verified on a real Movesense MD
([sumeyye-agac/movesense-ecg-hrv-imu-dashboard](https://github.com/sumeyye-agac/movesense-ecg-hrv-imu-dashboard), MIT):
it reads ECG samples as int16 (other descriptions say int32), accelerometer values in m/s2, and notes that light
streams should be subscribed before heavy ones and that an unsupported rate simply produces no data. This driver
therefore detects the sample width from the data, accepts both units, and subscribes motion before ECG.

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
