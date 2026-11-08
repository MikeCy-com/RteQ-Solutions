"""Guard both public hostnames routing to the same FastAPI service."""
from pathlib import Path
import pytest

ROOT=Path(__file__).resolve().parents[2]

@pytest.mark.parametrize('compose_file',['docker-compose.hostinger.yml','docker-compose.yml'])
def test_www_routes_frontend_and_api(compose_file):
    compose=(ROOT/compose_file).read_text(encoding='utf-8')
    assert 'traefik.http.routers.rteq-web.rule=Host(`${APP_HOST}`) || Host(`www.rteqsolutions.com`)' in compose
    assert 'traefik.http.routers.rteq-api.rule=(Host(`${APP_HOST}`) || Host(`www.rteqsolutions.com`)) && PathPrefix(`/api`)' in compose
    assert 'traefik.http.routers.rteq-api.priority=100' in compose
    assert 'traefik.http.routers.rteq-web.priority=10' in compose
    assert 'traefik.http.routers.rteq-api.entrypoints=websecure' in compose
    assert 'traefik.http.routers.rteq-web.entrypoints=websecure' in compose
    assert 'traefik.http.routers.rteq-web.tls=true' in compose
    assert 'TRUSTED_PROXY_ORIGINS: ${TRUSTED_PROXY_ORIGINS:-https://www.rteqsolutions.com}' in compose
    assert 'APP_ORIGIN: ${PUBLIC_APP_URL:' in compose

def test_browser_api_is_relative_to_current_hostname():
    source=(ROOT/'frontend/src/api.ts').read_text(encoding='utf-8')
    assert "export const API = devBackendOrigin ?" in source
    assert ": '/api/v1';" in source
    assert "process.env.NODE_ENV === 'development'" in source
    assert 'export const API = `${process.env.REACT_APP_BACKEND_URL}' not in source
