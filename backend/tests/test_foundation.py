from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from plexapi.exceptions import Unauthorized
from pydantic import ValidationError
from requests import ConnectionError

from plexscope.config import Settings
from plexscope.main import create_app
from plexscope.plex import PlexGateway


@pytest.fixture
def settings():
    return Settings(_env_file=None, plex_token="", collect_plex_metrics=False, viewing_history_enabled=False)


def test_health_is_independent_of_plex(settings):
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        assert client.get('/api/health').json() == {'status': 'ok', 'version': '0.2.0'}
        data = client.get('/api/dashboard').json()
        assert data['connection']['status'] == 'unconfigured'
        assert data['host']['cpu_percent'] is None
        assert data['host']['status'] == 'disabled'
        assert client.get('/api/dashboard').headers['cache-control'] == 'no-store'


@pytest.mark.parametrize('url', [
    'ftp://localhost', 'http://user:password@localhost',
    'http://localhost?X-Plex-Token=secret', 'http://localhost/library', 'http://localhost:99999',
])
def test_reject_unsafe_origins(url):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, plex_url=url)


def test_readonly_identity_and_cache(monkeypatch, settings):
    settings.plex_token = 'private-token'
    factory = Mock(return_value=Mock(friendlyName='Home', version='1.0', machineIdentifier='abc'))
    monkeypatch.setattr('plexscope.plex.PlexServer', factory)
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        data = client.get('/api/plex/connection').json()
        assert data['status'] == 'online'
        assert data['name'] == 'Home'
        client.get('/api/dashboard')
        factory.assert_called_once()
        assert factory.call_args.kwargs['session'].max_redirects == 0
        assert 'private-token' not in str(data)


@pytest.mark.parametrize('exception,status', [
    (Unauthorized('private-token'), 'unauthorized'),
    (ConnectionError('private-token'), 'offline'),
    (ValueError('private-token'), 'invalid_response'),
    (RuntimeError('private-token'), 'offline'),
])
def test_failures_never_expose_token(monkeypatch, caplog, exception, status):
    factory = Mock(side_effect=exception)
    monkeypatch.setattr('plexscope.plex.PlexServer', factory)
    result = PlexGateway(Settings(_env_file=None, plex_token='private-token')).check()
    assert result.status == status
    assert 'private-token' not in result.model_dump_json() + caplog.text


def test_invalid_external_identity(monkeypatch):
    monkeypatch.setattr('plexscope.plex.PlexServer', Mock(return_value=Mock(
        friendlyName=['invalid'], version='1', machineIdentifier='abc',
    )))
    assert PlexGateway(Settings(_env_file=None, plex_token='secret')).check().status == 'invalid_response'


def test_reject_unknown_host(settings):
    with TestClient(create_app(settings), base_url="http://localhost") as client:
        assert client.get('/api/health', headers={'host': 'untrusted.example'}).status_code == 400


def test_artwork_proxy_requires_recent_allowlisted_item(settings):
    from types import SimpleNamespace

    app = create_app(settings)
    service = app.state.service
    service.snapshot = Mock(return_value=SimpleNamespace(
        connection=SimpleNamespace(status='online'),
        recent=SimpleNamespace(items=[SimpleNamespace(id='123', artwork_available=True)]),
    ))
    service.gateway.artwork = Mock(return_value=(b'poster-bytes', 'image/jpeg'))
    with TestClient(app, base_url='http://localhost') as client:
        response = client.get('/api/artwork/123')
        assert response.status_code == 200
        assert response.content == b'poster-bytes'
        assert response.headers['content-type'] == 'image/jpeg'
        assert response.headers['cache-control'] == 'no-store'
        assert 'token' not in response.text.lower()
        assert client.get('/api/artwork/999').status_code == 404
        assert client.get('/api/artwork/not-a-key').status_code == 404
    service.gateway.artwork.assert_called_once_with('123')
