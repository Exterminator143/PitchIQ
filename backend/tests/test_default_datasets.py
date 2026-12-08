from pathlib import Path
from threading import Event

import pytest

from app import config
from app import default_datasets as defaults


def test_startup_reuses_valid_datasets_and_continues_after_provider_failure(tmp_path, monkeypatch):
    ready, failed, restored = defaults.CATALOG[1:4]
    monkeypatch.setattr(defaults, "CATALOG", (ready, failed, restored))
    monkeypatch.setattr(config, "DATA", tmp_path)
    existing = tmp_path / "existing.duckdb"
    existing.touch()
    monkeypatch.setattr(defaults, "matches_default", lambda p, item: p == existing and item == ready)
    calls = []

    def acquire(item):
        calls.append(item)
        if item == failed:
            raise OSError("provider unavailable")
        return "new"

    monkeypatch.setattr(defaults, "acquire", acquire)
    initialization = defaults.Initialization()
    initialization.start()
    initialization.worker.join(5)
    assert calls == [failed, restored]
    assert initialization.status() == {"active": False, "datasets": [
        {"name": ready.name, "status": "ready", "id": "existing"},
        {"name": failed.name, "status": "unavailable", "detail": "The demo dataset could not be restored on this startup."},
        {"name": restored.name, "status": "ready", "id": "new"},
    ]}


def test_initialization_is_visible_and_cannot_start_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(defaults, "CATALOG", defaults.CATALOG[1:2])
    started, complete = Event(), Event()

    def acquire(_item):
        started.set()
        if not complete.wait(5):
            raise TimeoutError
        return "ready"

    monkeypatch.setattr(defaults, "acquire", acquire)
    initialization = defaults.Initialization()
    initialization.start()
    worker = initialization.worker
    try:
        assert started.wait(5)
        assert initialization.status()["datasets"][0]["status"] == "importing"
        initialization.start()
        assert initialization.worker is worker
    finally:
        complete.set()
        worker.join(5)
    assert not initialization.status()["active"]


def test_staged_file_is_not_published_when_validation_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)

    def run(_args, *, cwd, env, timeout, check):
        assert timeout == 240 and check
        assert env["GEMINI_API_KEY"] == ""
        stage = Path(env["PITCHIQ_PROCESSED_DIR"])
        assert stage.parent == tmp_path
        (stage / "bad.duckdb").write_bytes(b"bad")

    monkeypatch.setattr(defaults.subprocess, "run", run)
    with pytest.raises(ValueError, match="expected dataset"):
        defaults.acquire(defaults.CATALOG[1])
    assert list(tmp_path.iterdir()) == []


def test_epl_download_disabled_without_provider_permission(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    monkeypatch.setattr(defaults, "CATALOG", defaults.CATALOG[:1])
    monkeypatch.delenv("PITCHIQ_ENABLE_EPL_DOWNLOAD", raising=False)
    initialization = defaults.Initialization()
    initialization.start()
    initialization.worker.join(5)
    assert initialization.status()["datasets"][0]["status"] == "disabled"


def test_private_manifest_never_falls_back_to_downloads(tmp_path, monkeypatch):
    monkeypatch.setenv("PITCHIQ_SEED_DIR", str(tmp_path))

    def fail(_item):
        pytest.fail("Private initialization must not call a provider")

    monkeypatch.setattr(defaults, "acquire", fail)
    initialization = defaults.Initialization()
    initialization.start(private_only=True)
    initialization.worker.join(5)
    jobs = initialization.status()["datasets"]
    assert len(jobs) == 5
    assert all(job["status"] == "unavailable" for job in jobs)
