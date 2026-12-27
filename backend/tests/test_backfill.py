from datetime import datetime, timezone, timedelta
from types import SimpleNamespace as NS
from unittest.mock import Mock
import sqlite3

from plexscope.config import Settings
from plexscope.history import HistoryRepository
from plexscope.models import ResourceSample
from plexscope.plex import read_resource_backfill


def imported(ts, cpu=10, memory=1):
    return ResourceSample(timestamp=datetime.fromtimestamp(ts,timezone.utc),server_id='server',source='plex_statistics',status='partial',interval_seconds=5,cpu_percent=cpu,memory_percent=memory,memory_basis='plex_reported_percent')


def test_documented_resources_mapping_never_imports_host_values(monkeypatch):
    now=datetime.now(timezone.utc)-timedelta(seconds=10)
    server=NS(machineIdentifier='server',resources=Mock(return_value=[NS(at=now,processCpuUtilization=2,processMemoryUtilization=1,hostCpuUtilization=90,hostMemoryUtilization=75),NS(at=now+timedelta(seconds=5),processCpuUtilization=3,processMemoryUtilization=1)]))
    monkeypatch.setattr('plexscope.plex.PlexServer',Mock(return_value=server))
    identity,points,message=read_resource_backfill(Settings(_env_file=None,plex_token='secret'))
    assert identity=='server'
    assert [p.cpu_percent for p in points]==[2,3]
    assert all(p.memory_bytes is None and p.process_count is None for p in points)
    assert all(p.memory_percent==1 and p.interval_seconds==5 and p.source=='plex_statistics' for p in points)
    server.resources.assert_called_once_with()
    assert 'secret' not in message


def test_resource_failure_is_optional_and_redacted(monkeypatch,caplog):
    monkeypatch.setattr('plexscope.plex.PlexServer',Mock(side_effect=RuntimeError('secret-token')))
    identity,points,message=read_resource_backfill(Settings(_env_file=None,plex_token='secret-token'))
    assert identity is None and points==[]
    assert 'secret-token' not in message+caplog.text


def test_import_deduplicates_and_keeps_percent_without_inventing_bytes(tmp_path):
    repo=HistoryRepository(tmp_path/'history.sqlite3')
    points=[imported(100),imported(105)]
    assert repo.import_points('target',points,7,110)==2
    assert repo.import_points('target',points,7,110)==0
    result=repo.history('target','server',300,2,7,110)
    assert len(result.points)==2
    assert all(p.memory_percent==1 and p.memory_bytes is None for p in result.points)
    assert all(p.memory_basis=='plex_reported_percent' for p in result.points)


def test_local_samples_take_precedence_over_imported_overlapping_buckets(tmp_path):
    repo=HistoryRepository(tmp_path/'history.sqlite3')
    repo.import_points('target',[imported(100,cpu=99)],7,110)
    local=ResourceSample(timestamp=datetime.fromtimestamp(100,timezone.utc),server_id='server',status='available',cpu_percent=2,memory_bytes=100,memory_percent=.5,memory_basis='resident_rss')
    repo.append('target',local,2,7)
    points=repo.history('target','server',300,2,7,110).points
    assert len(points)==1
    assert points[0].cpu_percent==2
    assert points[0].source=='plexscope'


def test_v1_database_migrates_without_losing_local_data(tmp_path):
    path=tmp_path/'old.sqlite3'
    with sqlite3.connect(path) as db:
        db.execute('''CREATE TABLE resource_samples(id INTEGER PRIMARY KEY AUTOINCREMENT,target TEXT NOT NULL,timestamp REAL NOT NULL,server_id TEXT,status TEXT NOT NULL,cpu_percent REAL,memory_bytes INTEGER,memory_percent REAL,memory_basis TEXT,process_count INTEGER,interval_seconds REAL NOT NULL)''')
        db.execute("INSERT INTO resource_samples(target,timestamp,server_id,status,cpu_percent,interval_seconds) VALUES('target',100,'server','partial',5,2)")
        db.execute('PRAGMA user_version=1')
    repo=HistoryRepository(path)
    points=repo.history('target','server',300,2,7,110).points
    assert len(points)==1 and points[0].source=='plexscope'
    with repo.connect() as db:
            assert db.execute('PRAGMA user_version').fetchone()[0]==3
