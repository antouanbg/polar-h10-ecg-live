# Backend (stage 1)

Server for patients, doctors and reports. Same analysis engine as the Android app and the desktop program
(`desktop/ecg_live.py`). **Not a medical device; no diagnosis.** For personal use and trials only until the legal and
regulatory review in the design is done.

Stage 1 of the design covers: accounts and roles (patient, doctor, admin), the doctor-patient link both ways
(patient invites a doctor with a one-time code; doctor creates the patient, link active only after the patient confirms),
revoking access, uploading a recording, a job queue in the database, analysis by a worker, the per-upload report.
Later stages (day/week/month reports, messages and orders, reminders, patient's own cloud, consents, external
devices, app integration) are not here yet.

## Run at home

```
cd backend
cp .env.example .env        # change the secrets
docker compose up -d --build
```

Containers: `db` (PostgreSQL 16), `api` (FastAPI), `worker` (analysis), `proxy` (Caddy, HTTPS on port 8443 with a
self-signed certificate for `localhost`). API docs: `https://localhost:8443/docs`.

The user who registers with the email in `ECG_ADMIN_EMAIL` becomes the administrator. The administrator approves
doctor accounts and has no access to patients' health data.

## Main endpoints

| Endpoint | Who | What |
|---|---|---|
| `POST /auth/register`, `/auth/login`, `/auth/refresh`, `/auth/password`, `GET /auth/me` | all | accounts (Argon2 passwords, JWT) |
| `POST /invites` | patient | one-time code for a doctor |
| `POST /invites/accept` | approved doctor | link to the patient who issued the code |
| `POST /doctor/patients`, `GET /doctor/patients` | approved doctor | create a patient (temporary password), list own patients |
| `GET /me/doctors`, `POST /me/doctors/{id}/confirm`, `/revoke` | patient | who can see my data |
| `GET /admin/doctors`, `POST /admin/doctors/{id}/verify` | admin | approve doctors |
| `POST /recordings`, `GET /recordings` | patient uploads; linked doctor reads | ZIP from the app or `PolarH10_ecg_*.csv` |
| `GET /reports?kind=import`, `GET /reports/{id}` | patient, linked doctor | per-upload report |

## Tests

```
cd backend && pip install -r requirements.txt pytest httpx && python -m pytest -q
```

The tests use an artificial ECG (the repository holds no recordings of people). To check real numbers:
`ECG_TEST_RECORDING=/path/PolarH10_....zip ECG_TEST_EXPECT=beats,weak python -m pytest -q -k real`.

Checked on 2027-01-02: two real recordings give the same beat and weak-beat counts as the desktop replay
(36325 / 1971 and 24072 / 2264). **Not checked:** the Docker images and compose file were written but not built
or run; PostgreSQL was not exercised (tests run on SQLite).

## Planned for the oxygen part of the reports (requested 2027-01-02)

Per ring recording, as in the app's O2 history page: time worn, mean and lowest oxygen, time under 90 %,
total drops, drops per hour (3 % and 4 %), and **drops by depth** (3 %, 4 %, 5-6 %, 7-9 %, 10 %+, by the deepest
point of each drop), plus pulse mean and range. Same method as `android/app/src/main/python/bridge_o2.py` (`_summarize`).
The vendor's "O2 Score" is proprietary and is not reproduced.
