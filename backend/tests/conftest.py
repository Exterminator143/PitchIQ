from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app import config
from app.database.ingestion import ingest
from app.main import app

FIXTURES = b"""Date,HomeTeam,AwayTeam,FTHG,FTAG,HS,AS,HST,AST
09/08/2023,Arsenal,Liverpool,2,0,4,5,2,2
10/08/2023,Liverpool,Arsenal,1,1,8,20,3,4
11/08/2023,Arsenal,Liverpool,3,0,,7,,1
12/08/2023,Liverpool,Arsenal,,,,,,
"""

@pytest.fixture
def client():
    return TestClient(app, client=(uuid4().hex, 50000))

@pytest.fixture
def directory(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    return tmp_path

@pytest.fixture
def football(directory):
    return ingest(FIXTURES, "football.csv")["id"]

@pytest.fixture
def generic(directory):
    return ingest(b"product,sales\nApples,5\nOranges,8\n", "sales.csv")["id"]

