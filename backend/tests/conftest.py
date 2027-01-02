import os, tempfile
_tmp = tempfile.mkdtemp(prefix='ecg_backend_test_')
os.environ['ECG_DATABASE_URL'] = 'sqlite:///' + os.path.join(_tmp, 'test.db')
os.environ['ECG_DATA_DIR'] = os.path.join(_tmp, 'data')
os.environ['ECG_SECRET'] = 'test-secret-test-secret-test-secret-123'
os.environ['ECG_ADMIN_EMAIL'] = 'admin@example.org'

import pytest
from fastapi.testclient import TestClient
from app.db import Base, engine
from app import models  # noqa: F401
from app.main import app


@pytest.fixture(scope='session')
def client():
    Base.metadata.create_all(engine)
    with TestClient(app) as c:
        yield c
