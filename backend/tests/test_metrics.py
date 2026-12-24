from types import SimpleNamespace
from unittest.mock import Mock

from plexscope.metrics import collect_host_metrics


def test_opt_in_prevents_collection(monkeypatch):
    cpu = Mock(side_effect=AssertionError('Must not collect'))
    monkeypatch.setattr('plexscope.metrics.psutil.cpu_percent', cpu)
    assert collect_host_metrics(False).status == 'disabled'
    cpu.assert_not_called()


def test_local_metrics_and_cumulative_network(monkeypatch):
    monkeypatch.setattr('plexscope.metrics.psutil.cpu_percent', lambda **_: 12.5)
    monkeypatch.setattr('plexscope.metrics.psutil.virtual_memory', lambda: SimpleNamespace(percent=30))
    monkeypatch.setattr('plexscope.metrics.psutil.disk_usage', lambda _: SimpleNamespace(percent=50))
    monkeypatch.setattr('plexscope.metrics.psutil.net_io_counters', lambda: SimpleNamespace(bytes_sent=123, bytes_recv=456))
    result = collect_host_metrics(True)
    assert result.status == 'available'
    assert result.cpu_percent == 12.5
    assert result.network_sent_bytes == 123
    assert result.network_received_bytes == 456


def test_os_failure_returns_unavailable(monkeypatch):
    monkeypatch.setattr('plexscope.metrics.psutil.net_io_counters', Mock(side_effect=OSError('denied')))
    result = collect_host_metrics(True)
    assert result.status == 'unavailable'
    assert result.cpu_percent is None
