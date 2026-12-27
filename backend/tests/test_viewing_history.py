from datetime import datetime, timezone
from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

from plexscope.config import Settings
from plexscope.history import HistoryRepository
from plexscope.plex import PlexGateway
from plexscope.viewing import ViewingHistoryMonitor


def event(key, user='7', title='Film', item='101', when=1_000, media='movie'):
    return {
        'history_key': key, 'user_id': user, 'display_name': f'User {user}',
        'item_id': item, 'rating_key': item, 'title': title, 'year': 2020,
        'media_type': media, 'episode_title': None, 'viewed_at': when,
    }


def session(offset, state='playing'):
    return {
        'session_key': 's1', 'user_id': '7', 'display_name': 'User 7',
        'item_id': '101', 'rating_key': '101', 'title': 'Film', 'year': 2020,
        'media_type': 'movie', 'episode_title': None, 'state': state,
        'view_offset_ms': offset, 'duration_ms': 100_000,
    }


def test_history_import_is_deduplicated_and_profile_keeps_unknown_duration(tmp_path):
    repo = HistoryRepository(tmp_path / 'history.sqlite3')
    record = event('h-1')
    assert repo.import_playback_events('target', 'server', [record]) == 1
    assert repo.import_playback_events('target', 'server', [record]) == 0

    board = repo.viewing_leaderboard('target', 'server', 'all', 'both', 'watch_time', 2_000)
    profile = repo.playback_profile('target', 'server', '7', 'all', 'both', 2_000)
    assert board['users'][0]['recorded_events'] == 1
    assert board['users'][0]['observed_watch_seconds'] == 0
    assert profile['recent_events'][0]['completion'] == 'unknown'
    assert profile['recent_events'][0]['observed_seconds'] is None


def test_observed_play_counts_only_advancing_position_and_marks_threshold_crossing(tmp_path):
    repo = HistoryRepository(tmp_path / 'history.sqlite3')
    repo.observe_playback_sessions('target', 'server', [session(80_000)], 100, 60)
    repo.observe_playback_sessions('target', 'server', [session(95_000)], 130, 60)
    # A paused, unchanged position adds no observed seconds.
    repo.observe_playback_sessions('target', 'server', [session(95_000, 'paused')], 160, 60)
    repo.observe_playback_sessions('target', 'server', [], 170, 60)

    profile = repo.playback_profile('target', 'server', '7', 'all', 'both', 200)
    observed = profile['recent_events'][0]
    assert observed['observed_seconds'] == 15
    assert observed['completion'] == 'completed'
    assert observed['source'] == 'plexscope'


def test_seek_and_long_gap_are_not_counted_as_watch_time(tmp_path):
    repo = HistoryRepository(tmp_path / 'history.sqlite3')
    repo.observe_playback_sessions('target', 'server', [session(10_000)], 100, 60)
    repo.observe_playback_sessions('target', 'server', [session(90_000)], 130, 60)
    repo.observe_playback_sessions('target', 'server', [session(99_000)], 300, 60)
    repo.observe_playback_sessions('target', 'server', [], 301, 60)
    profile = repo.playback_profile('target', 'server', '7', 'all', 'both', 500)
    assert profile['recent_events'] == []


def test_period_and_media_filters_bound_leaderboard_and_repeat_list(tmp_path):
    repo = HistoryRepository(tmp_path / 'history.sqlite3')
    repo.import_playback_events('target', 'server', [
        event('old', when=100, item='a'), event('recent-1', when=699_950, item='a'),
        event('recent-2', when=699_960, item='a'), event('tv', when=699_970, item='show', media='tv'),
    ])
    with repo.connect() as db:
        db.execute("UPDATE playback_events SET completion='completed' WHERE event_id IN (?, ?, ?)",
                   tuple(repo._event_id('plex', key) for key in ('old', 'recent-1', 'recent-2')))
    board = repo.viewing_leaderboard('target', 'server', '7d', 'movies', 'completed_plays', 700_000, limit=1)
    profile = repo.playback_profile('target', 'server', '7', '7d', 'movies', 700_000)
    assert board['users'][0]['completed_plays'] == 2
    assert len(profile['recent_events']) == 2
    assert profile['most_rewatched'][0]['repeat_plays'] == 1


def test_unknown_completion_plex_history_can_still_show_repeated_plays(tmp_path):
    repo = HistoryRepository(tmp_path / 'history.sqlite3')
    repo.import_playback_events('target', 'server', [event('a', when=900), event('b', when=950)])
    profile = repo.playback_profile('target', 'server', '7', 'all', 'both', 1_000)
    assert profile['most_rewatched'][0]['repeat_plays'] == 1
    assert profile['most_rewatched'][0]['completed_plays'] == 0
    assert len(profile['most_rewatched'][0]['watch_dates']) == 2


def test_user_identity_uses_server_scoped_id_and_ties_are_deterministic(tmp_path):
    repo = HistoryRepository(tmp_path / 'history.sqlite3')
    renamed = event('u-2-b', user='2', title='Film 2', when=950, item='c')
    renamed['display_name'] = 'Renamed user'
    repo.import_playback_events('target', 'server', [
        event('u-2-a', user='2', when=900, item='a'),
        event('u-1-a', user='1', when=900, item='b'),
        event('u-1-b', user='1', when=940, item='d'),
        renamed,
    ])
    board = repo.viewing_leaderboard('target', 'server', 'all', 'both', 'unique_titles', 1_000)
    other_server = repo.playback_profile('target', 'different-server', '2', 'all', 'both', 1_000)
    assert [user['user_id'] for user in board['users']] == ['1', '2']
    assert board['users'][1]['display_name'] == 'Renamed user'
    assert other_server['recent_events'] == []


def test_plex_gateway_uses_stable_server_account_id_and_does_not_infer_unknown_session_user(monkeypatch):
    history_row = NS(accountID=8, viewedAt=datetime(2025, 1, 2, tzinfo=timezone.utc),
                     ratingKey=101, type='movie', title='Film', year=2020, historyKey=55)
    session = NS(type='movie', usernames=['Alex'], ratingKey=101, title='Film', year=2020,
                 sessionKey=1, viewOffset=1000, duration=100_000, player=NS(state='playing'))
    unknown = NS(type='movie', usernames=['Not Alex'], ratingKey=102, title='Other', year=2020,
                 sessionKey=2, viewOffset=1000, duration=100_000, player=NS(state='playing'))
    server = NS(machineIdentifier='server-id', systemAccounts=Mock(return_value=[NS(id=8, name='Alex')]),
                history=Mock(return_value=[history_row]), sessions=Mock(return_value=[session, unknown]))
    monkeypatch.setattr('plexscope.plex.PlexServer', Mock(return_value=server))
    request_session = MagicMock()
    request_session.__enter__.return_value = request_session
    monkeypatch.setattr('plexscope.plex.Session', lambda: request_session)

    data = PlexGateway(Settings(_env_file=None, plex_token='private-token')).viewing_data(None, 100)

    assert data['events'][0]['user_id'] == '8'
    assert data['sessions'][0]['user_id'] == '8'
    assert len(data['sessions']) == 1
    server.history.assert_called_once_with(maxresults=100, mindate=None)


def test_viewing_monitor_persists_offline_state_without_erasing_saved_history(monkeypatch, tmp_path):
    settings = Settings(_env_file=None, plex_token='', resource_database=tmp_path / 'history.sqlite3')
    repo = HistoryRepository(settings.resource_database)
    repo.save_playback_sync('target', 'server', 'available', 'Saved.', synced_at=1_000, coverage_complete=True)
    monitor = ViewingHistoryMonitor(settings, repo)
    monitor.target = 'target'
    monitor._server_id = 'server'
    monkeypatch.setattr('plexscope.viewing.PlexGateway.viewing_data', lambda *args: None)

    monitor.collect_once()

    status = monitor.status()
    assert status['status'] == 'unavailable'
    assert status['coverage_complete'] is True
    assert status['last_synced_at'] is not None


def test_monitor_backfills_when_plex_server_identity_changes(monkeypatch, tmp_path):
    settings = Settings(_env_file=None, plex_token='private-token', resource_database=tmp_path / 'history.sqlite3')
    repo = HistoryRepository(settings.resource_database)
    repo.save_playback_sync('target', 'old-server', 'available', 'Saved.', synced_at=1_000)
    monitor = ViewingHistoryMonitor(settings, repo)
    monitor.target = 'target'
    calls = []
    new_data = {'server_id': 'new-server', 'events': [event('new-history', when=900)],
                'history_available': True, 'history_truncated': False, 'sessions': []}

    class Gateway:
        def __init__(self, _settings):
            pass

        def viewing_data(self, mindate, limit):
            calls.append((mindate, limit))
            if len(calls) == 1:
                return {'server_id': 'new-server', 'events': [], 'history_available': True,
                        'history_truncated': False, 'sessions': []}
            return new_data

    monkeypatch.setattr('plexscope.viewing.PlexGateway', Gateway)
    monitor.collect_once()

    assert len(calls) == 2
    assert calls[0][0] is not None
    assert calls[1][0] is None
    assert repo.playback_cursor('target', 'new-server') is not None
    assert repo.playback_profile('target', 'new-server', '7', 'all', 'both', 2_000)['recent_events']


def test_viewing_history_api_exposes_bounded_rankings_and_validates_filters(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from plexscope.main import create_app

    settings = Settings(_env_file=None, plex_token='', resource_history_enabled=False,
                        resource_database=tmp_path / 'history.sqlite3')
    monkeypatch.setattr(ViewingHistoryMonitor, 'start', lambda self: None)
    with TestClient(create_app(settings), base_url='http://localhost') as client:
        # Startup owns the monitor; use its local repository to model saved Plex history.
        monitor = client.app.state.service.viewing_monitor
        monitor._server_id = 'server'
        monitor.repository.import_playback_events(monitor.target, 'server', [event('api-1')])
        monitor.repository.save_playback_sync(monitor.target, 'server', 'available', 'Saved.', synced_at=1_000)

        response = client.get('/api/viewing-history?period=all&media_filter=movies&sort_by=unique_titles')
        profile = client.get('/api/viewing-history/users/7?period=all')
        invalid = client.get('/api/viewing-history?period=forever')

    assert response.status_code == 200
    assert response.json()['users'][0]['user_id'] == '7'
    assert profile.status_code == 200
    assert profile.json()['recent_events'][0]['completion'] == 'unknown'
    assert invalid.status_code == 422
