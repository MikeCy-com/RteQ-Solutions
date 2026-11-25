"""Release guard for repository-managed ingress and privilege isolation."""
import ast
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("filename", ["docker-compose.yml", "docker-compose.hostinger.yml"])
def test_no_direct_public_service_ports_and_isolated_database(filename):
    config = yaml.safe_load((ROOT / filename).read_text(encoding="utf-8"))
    services = config["services"]
    assert config["networks"]["database"]["internal"] is True
    for name, service in services.items():
        assert not service.get("ports"), name
        assert service.get("network_mode") != "host", name
        assert not service.get("privileged"), name
        assert all("docker.sock" not in str(mount) for mount in service.get("volumes", [])), name
    for name in ("mongo", "mongo-init"):
        assert set(services[name]["networks"]) == {"database"}
        assert "traefik.enable=false" in services[name]["labels"]
    if "source" in services:
        assert "traefik.enable=false" in services["source"]["labels"]
    assert set(services["api"]["networks"]) == {"proxy", "database", "scanning"}
    assert config["networks"]["scanning"]["internal"] is True
    assert set(services["scanner"]["networks"]) == {"scanning", "scanner_egress"}
    assert "traefik.enable=false" in services["scanner"]["labels"]
    assert set(services["frontend"]["networks"]) == {"proxy"}
    for name in ("api", "frontend"):
        assert "ALL" in services[name]["cap_drop"]
        assert "no-new-privileges:true" in services[name]["security_opt"]
        assert "traefik.enable=true" in services[name]["labels"]
        assert not services[name].get("cap_add"), name


def test_public_openapi_route_disabled():
    tree = ast.parse((ROOT / "backend/server.py").read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
             and n.func.id == "FastAPI"]
    assert len(calls) == 1
    options = {kw.arg: kw.value for kw in calls[0].keywords}
    for name in ("docs_url", "redoc_url", "openapi_url"):
        assert isinstance(options[name], ast.Constant)
        assert options[name].value is None
