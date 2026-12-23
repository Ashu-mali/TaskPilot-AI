import os
from pathlib import Path
from dataclasses import replace
import pytest
from fastapi.testclient import TestClient
# Avoid creating a real workspace database during import.
os.environ.setdefault("TASKPILOT_DB_PATH",str(Path(__file__).parent.parent/"data"/"import-test.db"))
from app.config import get_settings
from app.main import create_app

@pytest.fixture
def settings(tmp_path):
    return replace(get_settings(),db_path=str(tmp_path/"test.db"),provider="demo",key="",guest_llm=False,secure_cookies=False,max_active=4)
@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        assert c.get("/api/session").status_code==200
        yield c
