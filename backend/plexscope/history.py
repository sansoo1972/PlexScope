"""SQLite repository for aggregate resource history; no credentials or process arguments."""
from datetime import datetime, timezone
from contextlib import contextmanager
from collections.abc import Iterator
from pathlib import Path
import sqlite3

from .models import ResourceHistory, ResourceSample


class HistoryRepository:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2):
                raise RuntimeError("Unsupported history database schema")
            db.execute("""CREATE TABLE IF NOT EXISTS resource_samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT, target TEXT NOT NULL,
                timestamp REAL NOT NULL, server_id TEXT, status TEXT NOT NULL,
                cpu_percent REAL, memory_bytes INTEGER, memory_percent REAL,
                memory_basis TEXT, process_count INTEGER, interval_seconds REAL NOT NULL
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS resource_target_time ON resource_samples(target, timestamp)")
            db.execute("CREATE INDEX IF NOT EXISTS resource_time ON resource_samples(timestamp)")
            columns = {row['name'] for row in db.execute('PRAGMA table_info(resource_samples)')}
            if 'source' not in columns:
                db.execute("ALTER TABLE resource_samples ADD COLUMN source TEXT NOT NULL DEFAULT 'plexscope'")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS resource_import_unique ON resource_samples(target,server_id,timestamp,source) WHERE source='plex_statistics'")
            db.execute("PRAGMA user_version=2")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def append(self, target: str, point: ResourceSample, interval: float, retention_days: int) -> None:
        with self.connect() as db:
            db.execute("""INSERT INTO resource_samples
                (target,timestamp,server_id,status,cpu_percent,memory_bytes,memory_percent,memory_basis,process_count,interval_seconds)
                VALUES (?,?,?,?,?,?,?,?,?,?)""", (
                target, point.timestamp.timestamp(), point.server_id, point.status,
                point.cpu_percent, point.memory_bytes, point.memory_percent,
                point.memory_basis, point.process_count, interval,
            ))
            db.execute("DELETE FROM resource_samples WHERE timestamp < ?", (point.timestamp.timestamp() - retention_days * 86400,))

    def import_points(self, target: str, points: list[ResourceSample], retention_days: int, now: float) -> int:
        with self.connect() as db:
            before = db.total_changes
            db.executemany("""INSERT OR IGNORE INTO resource_samples
                (target,timestamp,server_id,status,cpu_percent,memory_bytes,memory_percent,memory_basis,process_count,interval_seconds,source)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""", [
                (target, point.timestamp.timestamp(), point.server_id, point.status, point.cpu_percent,
                 None, point.memory_percent, point.memory_basis, None, point.interval_seconds, 'plex_statistics')
                for point in points if point.source == 'plex_statistics' and point.server_id
                and now-retention_days*86400 <= point.timestamp.timestamp() <= now
            ])
            added = db.total_changes - before
            db.execute("DELETE FROM resource_samples WHERE timestamp < ?",(now-retention_days*86400,))
            return added

    def history(self, target: str, server_id: str | None, window: int, interval: float,
                retention: int, now: float) -> ResourceHistory:
        bucket = max(interval, window / 600)
        with self.connect() as db:
            if server_id is None:
                row = db.execute("SELECT server_id FROM resource_samples WHERE target=? AND server_id IS NOT NULL ORDER BY timestamp DESC LIMIT 1", (target,)).fetchone()
                server_id = row[0] if row else None
            params = (target, server_id)
            first = db.execute("SELECT MIN(timestamp) FROM resource_samples WHERE target=? AND (server_id=? OR server_id IS NULL)", params).fetchone()[0]
            rows = db.execute("""WITH candidates AS (
                SELECT *, CASE WHEN source='plexscope' AND (cpu_percent IS NOT NULL OR memory_percent IS NOT NULL OR memory_bytes IS NOT NULL) THEN 2
                               WHEN source='plex_statistics' THEN 1 ELSE 0 END AS priority
                FROM resource_samples WHERE target=? AND (server_id=? OR server_id IS NULL)
                  AND timestamp >= ? AND timestamp <= ?
            ), ranked AS (
                SELECT *, MAX(priority) OVER (PARTITION BY CAST(timestamp / ? AS INTEGER)) AS preferred FROM candidates
            ), ordered AS (
                SELECT *, LAG(timestamp) OVER (ORDER BY timestamp,id) AS previous_time,
                       LAG(interval_seconds) OVER (ORDER BY timestamp,id) AS previous_interval
                FROM ranked WHERE priority=preferred
            ) SELECT MAX(timestamp) AS timestamp,
                CASE WHEN MAX(timestamp-previous_time > 2.5*MAX(interval_seconds,previous_interval)) THEN 1 ELSE 0 END AS gap,
                MIN(cpu_percent IS NOT NULL) AS cpu_complete, AVG(cpu_percent) AS cpu,
                MIN(memory_bytes IS NOT NULL) AS memory_complete,
                COUNT(DISTINCT memory_basis) AS bases,
                AVG(memory_bytes) AS memory, AVG(memory_percent) AS memory_percent,
                MIN(memory_percent IS NOT NULL) AS percent_complete,
                MAX(source) AS source, MAX(memory_basis) AS basis, MAX(process_count) AS processes, MAX(interval_seconds) AS interval_seconds
                FROM ordered GROUP BY CAST(timestamp / ? AS INTEGER) ORDER BY timestamp
            """, (*params, now-window, now, bucket, bucket)).fetchall()
        points = []
        for row in rows:
            cpu = row['cpu'] if row['cpu_complete'] and not row['gap'] else None
            memory = round(row['memory']) if row['memory_complete'] and row['bases'] == 1 and not row['gap'] else None
            memory_percent = row['memory_percent'] if row['percent_complete'] and row['bases'] == 1 and not row['gap'] else None
            points.append(ResourceSample(
                timestamp=datetime.fromtimestamp(row['timestamp'], timezone.utc), server_id=server_id,
                interval_seconds=max(bucket, row['interval_seconds']), source=row['source'],
                status='available' if cpu is not None and memory is not None else 'partial' if cpu is not None or memory is not None or memory_percent is not None else 'unavailable',
                cpu_percent=cpu, memory_bytes=memory,
                memory_percent=memory_percent,
                memory_basis=row['basis'] if memory is not None or memory_percent is not None else None, process_count=row['processes'],
            ))
        return ResourceHistory(points=points, window_seconds=window, bucket_seconds=bucket,
            sample_seconds=interval, retention_days=retention,
            first_recorded_at=datetime.fromtimestamp(first, timezone.utc) if first is not None else None, server_id=server_id)
