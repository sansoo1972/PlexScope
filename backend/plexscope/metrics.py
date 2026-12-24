from pathlib import Path

import psutil
from pydantic import ValidationError

from .models import HostMetrics


def collect_host_metrics(enabled: bool) -> HostMetrics:
    if not enabled:
        return HostMetrics(status="disabled")
    try:
        net = psutil.net_io_counters()
        return HostMetrics(
            status="available", cpu_percent=psutil.cpu_percent(interval=0.1),
            memory_percent=psutil.virtual_memory().percent,
            disk_percent=psutil.disk_usage(Path.cwd().anchor).percent,
            network_sent_bytes=net.bytes_sent if net else None,
            network_received_bytes=net.bytes_recv if net else None,
        )
    except (OSError, psutil.Error, ValidationError, AttributeError, TypeError, ValueError):
        return HostMetrics(status="unavailable")
