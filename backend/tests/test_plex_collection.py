from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from requests import ConnectionError

from plexscope.config import Settings
from plexscope.plex import PlexGateway, collect_libraries, collect_sessions, extract_external_ids, valid_artwork_path


def server_with_library():
    item = NS(ratingKey=123, title='Example film', type='movie', year=2025,
              addedAt=datetime(2025, 1, 1, tzinfo=timezone.utc),
              thumb='/library/metadata/123/thumb/456',
              guids=[NS(id='imdb://tt1234567')])
    section = NS(key=1, title='Movies', type='movie', totalSize=42,
                 recentlyAdded=Mock(return_value=[item]))
    server = NS(friendlyName='Home', version='1.0', machineIdentifier='id',
                sessions=Mock(return_value=[]), library=NS(sections=Mock(return_value=[section])))
    return server, section


def test_live_collection_reaches_snapshot(monkeypatch):
    from plexscope.service import DashboardService

    server, section = server_with_library()
    factory = Mock(return_value=server)
    monkeypatch.setattr('plexscope.plex.PlexServer', factory)
    service = DashboardService(Settings(_env_file=None, plex_token='private-token', collect_plex_metrics=False))
    snapshot = service.snapshot()
    assert snapshot.connection.status == 'online'
    assert snapshot.sessions.status == 'available'
    assert snapshot.sessions.items == []
    assert snapshot.libraries.items[0].count == 42
    assert snapshot.recent.items[0].title == 'Example film'
    assert snapshot.recent.items[0].artwork_available is True
    assert snapshot.recent.items[0].external_ids == {'imdb': 'tt1234567'}
    section.recentlyAdded.assert_called_once_with(maxresults=8)
    service.snapshot()
    factory.assert_called_once()
    assert 'private-token' not in snapshot.model_dump_json()


@pytest.mark.parametrize('transcode,mode', [
    (None, 'Direct Play'),
    (NS(videoDecision='copy', audioDecision='copy'), 'Direct Stream'),
    (NS(videoDecision='copy', audioDecision='transcode'), 'Transcoding'),
    (NS(videoDecision='transcode', audioDecision='copy'), 'Transcoding'),
    (NS(videoDecision=None, audioDecision=None), 'Unknown'),
])
def test_playback_decision(transcode, mode):
    session = NS(sessionKey=1, title='Example', usernames=['Alex'],
                 player=NS(title='Living room', state='paused'), transcodeSession=transcode,
                 duration=1000, viewOffset=250)
    result = collect_sessions(NS(sessions=lambda: [session]))
    assert result.status == 'available'
    assert result.items[0].mode == mode
    assert result.items[0].progress == 25
    assert result.items[0].state == 'paused'


def test_sessions_failure_does_not_hide_libraries(monkeypatch, caplog):
    server, _ = server_with_library()
    server.sessions.side_effect = ConnectionError('private-token')
    monkeypatch.setattr('plexscope.plex.PlexServer', Mock(return_value=server))
    data = PlexGateway(Settings(_env_file=None, plex_token='private-token', collect_plex_metrics=False)).collect()
    assert data.connection.status == 'online'
    assert data.sessions.status == 'unavailable'
    assert data.libraries.status == 'available'
    assert 'private-token' not in data.model_dump_json() + caplog.text


def test_recent_failure_preserves_library_count():
    server, section = server_with_library()
    section.recentlyAdded.side_effect = RuntimeError('private-token')
    libraries, recent = collect_libraries(server)
    assert libraries.items[0].count == 42
    assert recent.status == 'partial'
    assert recent.items == []


def test_malformed_metadata_is_partial_and_not_returned():
    server, section = server_with_library()
    section.recentlyAdded.return_value = [NS(ratingKey=1, title=['invalid'], type='movie')]
    libraries, recent = collect_libraries(server)
    assert libraries.status == 'available'
    assert recent.status == 'partial'
    assert recent.items == []


@pytest.mark.parametrize('path,expected', [
    ('/library/metadata/123/thumb/456', True),
    ('/library/metadata/123/thumb', True),
    ('https://example.com/poster.jpg', False),
    ('//example.com/library/metadata/123/thumb', False),
    ('/library/metadata/124/thumb/456', False),
    ('/library/metadata/123/art/456', False),
    ('/library/metadata/123/thumb/456?X-Plex-Token=secret', False),
])
def test_artwork_paths_are_same_item_and_relative(path, expected):
    assert valid_artwork_path(path, '123') is expected


def test_external_ids_allowlist_known_plex_guids_only():
    guids = [
        NS(id='imdb://tt1234567'),
        NS(id='tmdb://movie/42'),
        NS(id='tvdb://series/9001'),
        NS(id='https://attacker.example/123'),
        NS(id='imdb://not-an-id'),
    ]
    assert extract_external_ids(guids) == {'imdb': 'tt1234567', 'tmdb': '42', 'tvdb': '9001'}


def test_artwork_fetch_uses_fixed_validated_plex_path_and_keeps_token_private(monkeypatch, caplog):
    from unittest.mock import MagicMock

    response = MagicMock()
    response.status_code = 200
    response.headers = {'Content-Type': 'image/jpeg; charset=binary', 'Content-Length': '6'}
    response.iter_content.return_value = [b'poster']
    response.__enter__.return_value = response
    plex_session = MagicMock()
    image_session = MagicMock()
    plex_session.__enter__.return_value = plex_session
    image_session.__enter__.return_value = image_session
    image_session.get.return_value = response
    sessions = iter([plex_session, image_session])
    monkeypatch.setattr('plexscope.plex.Session', lambda: next(sessions))
    server = NS(
        fetchItem=Mock(return_value=NS(thumb='/library/metadata/123/thumb/456')),
        url=Mock(return_value='http://127.0.0.1:32400/library/metadata/123/thumb/456?X-Plex-Token=private-token'),
    )
    monkeypatch.setattr('plexscope.plex.PlexServer', Mock(return_value=server))

    result = PlexGateway(Settings(_env_file=None, plex_token='private-token')).artwork('123')

    assert result == (b'poster', 'image/jpeg')
    server.fetchItem.assert_called_once_with(123)
    server.url.assert_called_once_with('/library/metadata/123/thumb/456', includeToken=True)
    image_session.get.assert_called_once()
    assert image_session.get.call_args.kwargs['allow_redirects'] is False
    assert 'private-token' not in str(result) + caplog.text


def test_unconfigured_does_not_contact_plex(monkeypatch):
    factory = Mock()
    monkeypatch.setattr('plexscope.plex.PlexServer', factory)
    data = PlexGateway(Settings(_env_file=None, plex_token='')).collect()
    assert data.connection.status == 'unconfigured'
    assert data.sessions.status == 'unavailable'
    assert data.libraries.status == 'unavailable'
    factory.assert_not_called()
