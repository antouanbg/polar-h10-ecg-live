"""Бекенд за пациенти, лекари и доклади. Етап 1: вход, роли, връзка лекар-пациент, качване, смятане, доклад за внасянето."""
from fastapi import FastAPI
from .routers import auth, links, recordings

app = FastAPI(title='Polar H10 ECG - бекенд', version='0.1.0',
              description='Не е медицинско изделие и не поставя диагноза. Етап 1 от дизайна.')
app.include_router(auth.router)
app.include_router(links.router)
app.include_router(recordings.router)


@app.get('/health', tags=['състояние'])
def health():
    return {'ok': True, 'version': app.version}
