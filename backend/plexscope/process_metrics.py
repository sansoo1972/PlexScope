"""Local, read-only Plex process-tree resource measurements.

Never inspect command lines or environments: either can contain credentials.
"""
from collections import defaultdict
from ipaddress import ip_address
from pathlib import PurePath
import socket
from time import sleep
from urllib.parse import urlsplit

import psutil
from pydantic import ValidationError

from .config import Settings
from .models import PlexProcessMetrics

READ_ERRORS = (psutil.Error, OSError, AttributeError, TypeError, ValueError)


def is_local_target(url: str) -> bool:
    """Do not assign this machine's Plex process to a remote Plex server."""
    hostname = (urlsplit(url).hostname or "").rstrip(".").lower()
    if hostname == "localhost":
        return True
    try:
        address = ip_address(hostname.split("%", 1)[0])
        if address.is_loopback:
            return True
        addresses = {
            item.address.split("%", 1)[0]
            for interface in psutil.net_if_addrs().values()
            for item in interface
            if item.family in {socket.AF_INET, socket.AF_INET6}
        }
        return str(address) in addresses
    except ValueError:
        # Do not resolve arbitrary public hostnames or infer a remote host is local.
        try:
            return hostname == socket.gethostname().rstrip(".").lower()
        except OSError:
            return False
    except (psutil.Error, OSError):
        return False


def is_server_process(process: psutil.Process) -> bool:
    name = (process.info.get("name") or "").lower().removesuffix(".exe")
    executable = (process.info.get("exe") or "").replace("\\", "/")
    basename = PurePath(executable).name.lower().removesuffix(".exe")
    return name == "plex media server" or basename == "plex media server"


def discover_processes(pid: int | None) -> list[psutil.Process]:
    # Only names, executable paths and parent PIDs; no command lines or tokens.
    processes = list(psutil.process_iter(["name", "exe", "ppid"]))
    roots = [process for process in processes if is_server_process(process)]
    if pid is not None:
        roots = [process for process in roots if process.pid == pid]
    if len(roots) != 1:
        return []
    children: dict[int, list[psutil.Process]] = defaultdict(list)
    for process in processes:
        parent = process.info.get("ppid")
        if isinstance(parent, int):
            children[parent].append(process)
    selected: dict[int, psutil.Process] = {}
    queue = roots[:]
    while queue:
        process = queue.pop()
        if process.pid not in selected:
            selected[process.pid] = process
            queue.extend(children[process.pid])
    return list(selected.values())


def collect_plex_process_metrics(settings: Settings, connected: bool) -> PlexProcessMetrics:
    if not settings.collect_plex_metrics:
        return PlexProcessMetrics(status="disabled", message="Plex process collection is disabled.")
    if not connected:
        return PlexProcessMetrics(status="unavailable", message="Connect to Plex before measuring its local processes.")
    if not is_local_target(settings.plex_url):
        return PlexProcessMetrics(status="unavailable", message="Plex process metrics require PlexScope on the Plex host and a local server URL.")
    try:
        processes = discover_processes(settings.plex_process_pid)
        if not processes:
            return PlexProcessMetrics(status="unavailable", message="No unique, readable Plex Media Server process was found. For multiple local servers, set PLEXSCOPE_PLEX_PROCESS_PID.")
        return sample_processes(processes)
    except READ_ERRORS + (ValidationError,):
        return PlexProcessMetrics(status="unavailable", message="Plex process counters are unavailable with current host permissions.")


def sample_processes(processes: list[psutil.Process]) -> PlexProcessMetrics:
    cpu_ready: set[int] = set()
    for process in processes:
        try:
            if process.is_running():
                # Prime every process before the shared window; never report a first-call zero.
                process.cpu_percent(interval=None)
                cpu_ready.add(process.pid)
        except READ_ERRORS:
            pass
    sleep(0.2)
    cpu_total = 0.0
    cpu_complete = len(cpu_ready) == len(processes)
    resident_complete = True
    resident_bytes = 0
    private_bytes = 0
    private_complete = True
    for process in processes:
        try:
            # is_running checks identity, including PID reuse, before reading counters.
            if not process.is_running():
                cpu_complete = resident_complete = private_complete = False
                continue
        except READ_ERRORS:
            cpu_complete = resident_complete = private_complete = False
            continue
        try:
            if process.pid not in cpu_ready:
                cpu_complete = False
            else:
                cpu_total += process.cpu_percent(interval=None)
        except READ_ERRORS:
            cpu_complete = False
        try:
            resident_bytes += process.memory_info().rss
        except READ_ERRORS:
            resident_complete = False
        try:
            uss = getattr(process.memory_full_info(), "uss", None)
            if uss is None:
                private_complete = False
            else:
                private_bytes += uss
        except READ_ERRORS:
            private_complete = False
    try:
        logical_cpus = psutil.cpu_count()
    except READ_ERRORS:
        logical_cpus = None
    cpu = min(100.0, max(0.0, cpu_total / logical_cpus)) if cpu_complete and logical_cpus else None
    memory_bytes = private_bytes if private_complete else resident_bytes if resident_complete else None
    basis = ("private_uss" if private_complete else "resident_rss") if memory_bytes is not None else None
    try:
        total_memory = psutil.virtual_memory().total
        memory_percent = memory_bytes / total_memory * 100 if memory_bytes is not None and total_memory > 0 else None
    except READ_ERRORS:
        memory_percent = None
    status = "available" if cpu is not None and memory_bytes is not None else (
        "partial" if cpu is not None or memory_bytes is not None else "unavailable"
    )
    message = "Plex Media Server and its observed child processes, including transcoders and scanners."
    if status != "available":
        message += " Some counters could not be read; incomplete totals are unavailable."
    return PlexProcessMetrics(
        status=status, message=message, process_count=len(processes),
        cpu_percent=cpu, memory_bytes=memory_bytes, memory_percent=memory_percent, memory_basis=basis,
    )
