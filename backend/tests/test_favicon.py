from pathlib import Path

from fastapi.testclient import TestClient

from plexscope.config import Settings
from plexscope.main import create_app


def test_favicon_is_served_as_an_icon():
    settings = Settings(_env_file=None, resource_history_enabled=False, viewing_history_enabled=False)
    expected = Path(__file__).resolve().parents[2] / 'frontend' / 'public' / 'favicon.ico'

    with TestClient(create_app(settings), base_url='http://localhost') as client:
        response = client.get('/favicon.ico')

    assert response.status_code == 200
    assert response.headers['content-type'] == 'image/x-icon'
    assert response.content == expected.read_bytes()
