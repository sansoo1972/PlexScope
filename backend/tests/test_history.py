from datetime import datetime, timezone
from time import monotonic
from unittest.mock import Mock

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import pytest

from plexscope.config import Settings
from plexscope.history import HistoryRepository
from plexscope.main import create_app
from plexscope.models import Connection, PlexProcessMetrics, ResourceSample
from plexscope.monitor import ResourceMonitor


def sample(ts, cpu=20, memory=100, basis='resident_rss', server='server'):
    return ResourceSample(timestamp=datetime.fromtimestamp(ts, timezone.utc), server_id=server,
        status='available' if cpu is not None and memory is not None else 'unavailable',
        cpu_percent=cpu, memory_bytes=memory, memory_percent=1 if memory is not None else None,
        memory_basis=basis if memory is not None else None, process_count=2)


def test_persistence_retention_and_server_isolation(tmp_path):
    path=tmp_path/'history.sqlite3'
    repo=HistoryRepository(path)
    repo.append('one',sample(0),2,1)
    repo.append('one',sample(90000),2,1)
    repo.append('two',sample(90002,cpu=99),2,1)
    reopened=HistoryRepository(path)
    history=reopened.history('one','server',300,2,1,90010)
    assert len(history.points)==1
    assert history.points[0].cpu_percent==20
    assert history.first_recorded_at.timestamp()==90000
    assert reopened.history('one','different',300,2,1,90010).points==[]


def test_bucket_means_bounded_and_basis_changes_gap(tmp_path):
    repo=HistoryRepository(tmp_path/'history.sqlite3')
    repo.append('one',sample(100,10,100),2,7)
    repo.append('one',sample(102,30,300,basis='private_uss'),2,7)
    history=repo.history('one','server',86400,2,7,110)
    assert len(history.points)==1
    assert history.points[0].cpu_percent==20
    assert history.points[0].memory_bytes is None
    assert history.points[0].memory_basis is None


def test_unavailable_intervals_and_downtime_are_not_zero(tmp_path):
    repo=HistoryRepository(tmp_path/'history.sqlite3')
    for point in [sample(100),sample(102,cpu=None,memory=None),sample(120)]:
        repo.append('one',point,2,7)
    history=repo.history('one','server',300,2,7,125)
    assert history.points[0].cpu_percent==20
    assert history.points[1].cpu_percent is None
    assert history.points[2].cpu_percent is None


def test_sampler_stores_once_independent_of_readers(tmp_path,monkeypatch):
    settings=Settings(_env_file=None,resource_history_enabled=True, resource_database=tmp_path/'resources.sqlite3')
    repo=HistoryRepository(settings.resource_database)
    monitor=ResourceMonitor(settings,repo)
    monitor._connection=Connection(status='online',message='OK',identifier='server')
    monitor._checked=monotonic()
    counter=Mock(return_value=PlexProcessMetrics(status='available',message='Plex',cpu_percent=10,memory_bytes=100,memory_basis='resident_rss',process_count=1))
    monkeypatch.setattr('plexscope.monitor.collect_plex_process_metrics',counter)
    monitor.sample_once()
    for _ in range(5):
        monitor.state()
        monitor.history(300)
    counter.assert_called_once()
    assert len(monitor.history(300).points)==1


def test_storage_failure_preserves_live_metrics(tmp_path,monkeypatch,caplog):
    settings=Settings(_env_file=None)
    repo=Mock()
    repo.append.side_effect=OSError('secret-token')
    monitor=ResourceMonitor(settings,repo)
    monkeypatch.setattr('plexscope.monitor.collect_plex_process_metrics',lambda *_:PlexProcessMetrics(status='available',message='Plex',cpu_percent=5,memory_bytes=100))
    monitor.sample_once()
    assert not monitor.state().storage_available
    assert monitor.state().metrics.cpu_percent==5
    assert 'secret-token' not in caplog.text


def test_background_collection_ws_reconnect_and_origin(tmp_path,monkeypatch):
    settings=Settings(_env_file=None,plex_token='',resource_history_enabled=True,resource_database=tmp_path/'resources.sqlite3',resource_sample_seconds=1)
    count=Mock(return_value=PlexProcessMetrics(status='unavailable',message='No connection'))
    monkeypatch.setattr('plexscope.monitor.collect_plex_process_metrics',count)
    app=create_app(settings)
    with TestClient(app,base_url='http://localhost') as client:
        # A background sample exists without any dashboard request.
        with client.websocket_connect('ws://localhost/api/resources/ws',headers={'origin':'http://localhost'}) as ws:
            first=ws.receive_json()
            if not first['latest']:
                first=ws.receive_json()
            assert first['latest']['cpu_percent'] is None
        initial_calls=count.call_count
        with client.websocket_connect('ws://localhost/api/resources/ws',headers={'origin':'http://localhost'}) as ws:
            assert ws.receive_json()['latest']['timestamp'] >= first['latest']['timestamp']
        assert count.call_count <= initial_calls+1
        assert client.get('/api/resources/history?window_seconds=15').status_code==422
        assert client.get('/api/resources/history?window_seconds=300').status_code==200
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect('ws://localhost/api/resources/ws',headers={'origin':'https://evil.example'}):
                pass
    assert app.state.service.monitor is None


def test_disabled_history_does_not_create_database(tmp_path):
    path=tmp_path/'no.sqlite3'
    with TestClient(create_app(Settings(_env_file=None, resource_database=path, viewing_history_enabled=False)),base_url='http://localhost') as client:
        assert client.get('/api/resources/current').status_code==503
    assert not path.exists()


def test_long_history_is_downsampled_and_bounded(tmp_path):
    repo=HistoryRepository(tmp_path/'history.sqlite3')
    with repo.connect() as db:
        db.executemany('''INSERT INTO resource_samples(target,timestamp,server_id,status,cpu_percent,memory_bytes,memory_basis,process_count,interval_seconds) VALUES (?,?,?,?,?,?,?,?,?)''',
            [('one',t,'server','available',10,100,'resident_rss',2,2) for t in range(2,86401,2)])
    result=repo.history('one','server',86400,2,7,86400)
    assert len(result.points)<=601
    assert all(point.cpu_percent==10 for point in result.points)
    assert result.bucket_seconds==144


def test_storage_initialization_failure_keeps_live_service_up(tmp_path,monkeypatch,caplog):
    monkeypatch.setattr('plexscope.main.HistoryRepository',Mock(side_effect=OSError('secret-token')))
    monkeypatch.setattr('plexscope.monitor.collect_plex_process_metrics',lambda *_:PlexProcessMetrics(status='unavailable',message='No local counters'))
    settings=Settings(_env_file=None,plex_token='',resource_history_enabled=True,resource_database=tmp_path/'bad.sqlite3')
    with TestClient(create_app(settings),base_url='http://localhost') as client:
        assert client.get('/api/health').status_code==200
        assert client.get('/api/resources/history').json()['storage_available'] is False
    assert 'secret-token' not in caplog.text


def test_background_sampling_without_any_browser(tmp_path,monkeypatch):
    from threading import Event
    sampled=Event()
    settings=Settings(_env_file=None,plex_token='',resource_history_enabled=True)
    repo=HistoryRepository(tmp_path/'background.sqlite3')
    def counters(*_):
        sampled.set()
        return PlexProcessMetrics(status='unavailable',message='No local counters')
    monkeypatch.setattr('plexscope.monitor.collect_plex_process_metrics',counters)
    monitor=ResourceMonitor(settings,repo)
    monitor.start()
    try:
        assert sampled.wait(2)
    finally:
        monitor.stop()
    assert len(monitor.history(300).points)>=1


def test_identity_checker_recovers_without_logging_exception_text(tmp_path,monkeypatch,caplog):
    monitor=ResourceMonitor(Settings(_env_file=None),HistoryRepository(tmp_path/'identity.sqlite3'))
    gateway=Mock()
    gateway.check.side_effect=RuntimeError('secret-token')
    monkeypatch.setattr('plexscope.monitor.PlexGateway',lambda _:gateway)
    monkeypatch.setattr(monitor,'_wait_for_tick',lambda *_,**__:monitor._stop.set())
    monitor._identity_loop()
    assert monitor._connection.status=='offline'
    assert 'secret-token' not in caplog.text
