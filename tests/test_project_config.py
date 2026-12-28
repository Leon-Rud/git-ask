"""Checks on what the app exposes and installs."""
import json
import re
from pathlib import Path

import pytest

from app.config import parse_origins

ROOT = Path(__file__).parent.parent


def test_docker_ports_are_published_on_this_machine_only():
    ports = re.findall(r'^\s+- "([\d.:]*\d+:\d+)"$', (ROOT / "docker-compose.yml").read_text(), re.M)
    assert len(ports) == 3
    assert all(p.startswith("127.0.0.1:") for p in ports)


def test_docker_pulls_the_chat_model_the_backend_uses():
    compose = (ROOT / "docker-compose.yml").read_text()
    used = re.search(r"OLLAMA_MODEL=(\S+)", compose)[1]
    assert f'"name": "{used}"' in compose


def test_vite_host_check_is_on():
    assert "allowedHosts" not in (ROOT / "client/vite.config.js").read_text()


def preflight(client, origin, method="POST"):
    return client.options("/api/query", headers={
        "Origin": origin,
        "Access-Control-Request-Method": method,
        "Access-Control-Request-Headers": "content-type",
    })


@pytest.mark.parametrize("origin", ["http://localhost:3000", "http://127.0.0.1:3000"])
def test_cors_allows_the_frontend(client, origin):
    res = preflight(client, origin)
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == origin
    assert "access-control-allow-credentials" not in res.headers


def test_cors_blocks_other_origins_and_methods(client):
    assert "access-control-allow-origin" not in preflight(client, "https://example.com").headers
    assert preflight(client, "http://localhost:3000", method="DELETE").status_code == 400


def test_allowed_origins_setting():
    assert parse_origins("https://a.example/, http://b.example") == ["https://a.example", "http://b.example"]
    default = ["http://localhost:3000", "http://127.0.0.1:3000"]
    assert parse_origins(None) == parse_origins("") == default


def test_unused_packages_are_gone():
    assert not re.search(r"^ollama\b", (ROOT / "requirements.txt").read_text(), re.M)
    package = json.loads((ROOT / "client/package.json").read_text())
    lock = json.loads((ROOT / "client/package-lock.json").read_text())
    assert "playwright-core" not in package["dependencies"]
    assert not [name for name in lock["packages"] if "playwright" in name]
    for group in ("dependencies", "devDependencies"):
        assert lock["packages"][""][group] == package[group]
