import pytest


@pytest.fixture(autouse=True)
def isolate_history(monkeypatch, tmp_path):
    monkeypatch.setenv("PLEXSCOPE_RESOURCE_HISTORY_ENABLED", "false")
    monkeypatch.setenv("PLEXSCOPE_POLLING_CONFIG_FILE", str(tmp_path / "polling.json"))
