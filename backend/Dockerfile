# Строи се от корена на хранилището (виж docker-compose.yml), за да влезе и двигателят от desktop/.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY desktop/ecg_live.py desktop/pvc_model.json desktop/rhythm_model.json /engine/
COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini .
ENV ECG_ENGINE_DIR=/engine ECG_DATA_DIR=/data
RUN useradd -r -u 10001 ecg && mkdir -p /data && chown ecg /data
USER ecg
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
