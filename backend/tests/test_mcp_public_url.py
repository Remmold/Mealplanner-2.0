import importlib

import pytest


def _load(monkeypatch, public_url: str):
    monkeypatch.setenv("SUPABASE_URL", "https://auth.example.test")
    monkeypatch.setenv("HEARTH_PUBLIC_URL", public_url)
    monkeypatch.delenv("HEARTH_MCP_RESOURCE_URL", raising=False)
    monkeypatch.delenv("HEARTH_MCP_ALLOWED_HOSTS", raising=False)
    import api.mcp_server as m

    return importlib.reload(m)


def test_production_advertises_the_public_mcp_url(monkeypatch):
    m = _load(monkeypatch, "https://mealplanner.darkfallcompanion.se")
    meta = m.protected_resource_metadata()
    assert meta["resource"] == "https://mealplanner.darkfallcompanion.se/mcp"
    assert meta["authorization_servers"] == ["https://auth.example.test/auth/v1"]
    assert "mealplanner.darkfallcompanion.se" in m._allowed_hosts


@pytest.mark.parametrize("public_url", ["http://localhost:5173", ""])
def test_local_dev_keeps_the_backend_mcp_url(monkeypatch, public_url):
    m = _load(monkeypatch, public_url)
    assert m.protected_resource_metadata()["resource"] == "http://127.0.0.1:8000/mcp"
    assert "127.0.0.1:8000" in m._allowed_hosts
