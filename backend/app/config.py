"""Настройки от средата (файл .env при docker compose). Нищо тайно не стои в кода."""
import os
from pydantic_settings import BaseSettings, SettingsConfigDict

HERE = os.path.dirname(os.path.abspath(__file__))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix='ECG_', env_file='.env', extra='ignore')
    database_url: str = 'sqlite:///./dev.db'
    secret: str = 'change-me'                 # ключ за подписване на токените; задължително се сменя в .env
    data_dir: str = './data'                  # суровите записи на пациентите, избрали сървъра
    engine_dir: str = os.path.normpath(os.path.join(HERE, '..', '..', 'desktop'))   # ecg_live.py и моделите
    admin_email: str = ''                     # този имейл става администратор при регистрация
    access_minutes: int = 30
    refresh_days: int = 30
    invite_days: int = 7
    max_upload_mb: int = 400


settings = Settings()
