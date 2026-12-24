from types import SimpleNamespace as NS
from unittest.mock import Mock

import psutil
import pytest

from plexscope.config import Settings
from plexscope.process_metrics import collect_plex_process_metrics, discover_processes, is_local_target, sample_processes


def process(pid, name='Plex Media Server', parent=0, cpu=0, rss=100, uss=80, executable=''):
    return Mock(
        pid=pid, info={'name': name, 'exe': executable, 'ppid': parent},
        is_running=Mock(return_value=True),
        cpu_percent=Mock(side_effect=[999, cpu]),
        memory_info=Mock(return_value=NS(rss=rss)),
        memory_full_info=Mock(return_value=NS(uss=uss)),
    )


@pytest.fixture(autouse=True)
def sampling_clock(monkeypatch):
    monkeypatch.setattr('plexscope.process_metrics.sleep', lambda _: None)
    monkeypatch.setattr('plexscope.process_metrics.psutil.cpu_count', lambda: 8)
    monkeypatch.setattr('plexscope.process_metrics.psutil.virtual_memory', lambda: NS(total=1000))


def test_only_server_tree_is_selected(monkeypatch):
    root = process(1)
    child = process(2, 'Plex Transcoder', 1)
    plugin = process(3, 'Python', 2)
    unrelated = process(4, 'Plexamp', 0)
    detached = process(5, 'Plex Transcoder', 0)
    plexscope = process(6, 'PlexScope', 0)
    iterator = Mock(return_value=[root, child, plugin, unrelated, detached, plexscope])
    monkeypatch.setattr('plexscope.process_metrics.psutil.process_iter', iterator)
    assert {item.pid for item in discover_processes(None)} == {1, 2, 3}
    iterator.assert_called_once_with(['name', 'exe', 'ppid'])


@pytest.mark.parametrize('name,executable', [
    ('Plex Media Serv', '/usr/lib/plexmediaserver/Plex Media Server'),
    ('Plex Media Server.exe', r'C:\Plex\Plex Media Server.exe'),
    ('Plex Media Server', '/Applications/Plex Media Server.app/Contents/MacOS/Plex Media Server'),
])
def test_cross_platform_server_identification(monkeypatch, name, executable):
    root = process(1, name, executable=executable)
    monkeypatch.setattr('plexscope.process_metrics.psutil.process_iter', lambda _: [root])
    assert discover_processes(None) == [root]


def test_multiple_servers_require_explicit_pid(monkeypatch):
    roots = [process(1), process(2)]
    monkeypatch.setattr('plexscope.process_metrics.psutil.process_iter', lambda _: roots)
    assert discover_processes(None) == []
    assert discover_processes(2) == [roots[1]]
    assert discover_processes(999) == []


def test_cpu_normalization_and_private_memory():
    result = sample_processes([process(1, cpu=200), process(2, cpu=100, rss=50, uss=30)])
    # Priming values (999) are discarded. 300 core-percent / 8 logical cores.
    assert result.cpu_percent == 37.5
    assert result.memory_bytes == 110
    assert result.memory_percent == 11
    assert result.memory_basis == 'private_uss'
    assert result.process_count == 2
    assert result.status == 'available'


def test_rss_fallback_never_mixes_memory_bases():
    root = process(1, rss=100, uss=80)
    child = process(2, rss=50)
    child.memory_full_info.side_effect = psutil.AccessDenied(2)
    result = sample_processes([root, child])
    assert result.memory_bytes == 150
    assert result.memory_basis == 'resident_rss'
    assert result.memory_percent == 15
    assert result.status == 'available'


def test_missing_resident_counter_can_still_use_complete_private_counters():
    root = process(1)
    root.memory_info.side_effect = psutil.AccessDenied(1)
    result = sample_processes([root])
    assert result.memory_bytes == 80
    assert result.memory_basis == 'private_uss'


def test_cpu_permission_failure_does_not_hide_memory():
    root = process(1)
    root.cpu_percent.side_effect = psutil.AccessDenied(1)
    result = sample_processes([root])
    assert result.cpu_percent is None
    assert result.memory_bytes == 80
    assert result.status == 'partial'


def test_incomplete_memory_is_not_reported_as_a_smaller_total():
    child = process(2)
    child.memory_info.side_effect = psutil.AccessDenied(2)
    child.memory_full_info.side_effect = psutil.AccessDenied(2)
    result = sample_processes([process(1), child])
    assert result.cpu_percent == 0
    assert result.memory_bytes is None
    assert result.memory_percent is None
    assert result.status == 'partial'


def test_exit_or_pid_reuse_is_unavailable_not_idle():
    root = process(1)
    root.is_running.side_effect = [True, False]
    result = sample_processes([root])
    assert result.cpu_percent is None
    assert result.memory_bytes is None
    assert result.status == 'unavailable'


def test_unknown_cpu_count_does_not_assume_single_core(monkeypatch):
    monkeypatch.setattr('plexscope.process_metrics.psutil.cpu_count', lambda: None)
    result = sample_processes([process(1)])
    assert result.cpu_percent is None
    assert result.memory_bytes == 80


@pytest.mark.parametrize('options,connected', [
    ({'plex_url': 'http://192.0.2.25:32400'}, True),
    ({'collect_plex_metrics': False}, True),
    ({}, False),
])
def test_never_measure_remote_disabled_or_disconnected_server(monkeypatch, options, connected):
    monkeypatch.setattr('plexscope.process_metrics.is_local_target', lambda url: '192.0.2.25' not in url)
    discover = Mock(side_effect=AssertionError('Must not inspect processes'))
    monkeypatch.setattr('plexscope.process_metrics.discover_processes', discover)
    result = collect_plex_process_metrics(Settings(_env_file=None, **options), connected)
    assert result.cpu_percent is None
    assert result.memory_bytes is None
    discover.assert_not_called()


def test_no_process_is_unavailable_not_zero(monkeypatch):
    monkeypatch.setattr('plexscope.process_metrics.discover_processes', lambda _: [])
    result = collect_plex_process_metrics(Settings(_env_file=None), True)
    assert result.status == 'unavailable'
    assert result.process_count is None
    assert result.cpu_percent is None


def test_discovery_errors_never_expose_credentials(monkeypatch):
    monkeypatch.setattr('plexscope.process_metrics.discover_processes', Mock(side_effect=psutil.AccessDenied(1, msg='secret-token')))
    result = collect_plex_process_metrics(Settings(_env_file=None), True)
    assert result.status == 'unavailable'
    assert 'secret-token' not in result.model_dump_json()


def test_local_interface_target_is_supported(monkeypatch):
    monkeypatch.setattr('plexscope.process_metrics.psutil.net_if_addrs', lambda: {
        'en0': [NS(family=2, address='192.0.2.10')],
    })
    assert is_local_target('http://192.0.2.10:32400')
    assert not is_local_target('http://192.0.2.25:32400')
    assert is_local_target('http://127.0.0.1:32400')
    assert is_local_target('http://[::1]:32400')


def test_shared_rss_percentage_is_not_silently_capped():
    root = process(1, rss=1500)
    root.memory_full_info.side_effect = psutil.AccessDenied(1)
    result = sample_processes([root])
    assert result.memory_percent == 150
    assert result.memory_basis == 'resident_rss'


def test_snapshot_keeps_plex_and_host_metrics_separate(monkeypatch):
    from plexscope.models import Connection, HostMetrics, PlexData, PlexProcessMetrics
    from plexscope.service import DashboardService

    settings = Settings(_env_file=None, collect_host_metrics=True)
    service = DashboardService(settings)
    monkeypatch.setattr(service.gateway, 'collect', lambda: PlexData(
        connection=Connection(status='online', message='Connected'),
    ))
    collector = Mock(return_value=PlexProcessMetrics(
        status='available', message='Plex only', cpu_percent=2, memory_bytes=100,
        memory_percent=1, memory_basis='private_uss', process_count=1,
    ))
    monkeypatch.setattr('plexscope.service.collect_plex_process_metrics', collector)
    monkeypatch.setattr('plexscope.service.collect_host_metrics', lambda _: HostMetrics(
        status='available', cpu_percent=90, memory_percent=50,
    ))
    data = service.snapshot()
    assert data.plex_process.cpu_percent == 2
    assert data.plex_process.memory_percent == 1
    assert data.host.cpu_percent == 90
    assert data.host.memory_percent == 50
    collector.assert_called_once_with(settings, True)
