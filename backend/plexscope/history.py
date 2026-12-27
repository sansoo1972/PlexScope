"""SQLite repository for aggregate resource history; no credentials or process arguments."""
from datetime import datetime, timezone
from contextlib import contextmanager
from collections.abc import Iterator
from hashlib import sha256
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
            if version not in (0, 1, 2, 3):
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
            db.execute("""CREATE TABLE IF NOT EXISTS playback_events (
                target TEXT NOT NULL, server_id TEXT NOT NULL, event_id TEXT NOT NULL,
                plex_history_key TEXT, user_id TEXT NOT NULL, display_name TEXT NOT NULL,
                item_id TEXT NOT NULL, rating_key TEXT NOT NULL, title TEXT NOT NULL,
                year INTEGER, media_type TEXT NOT NULL, episode_title TEXT,
                viewed_at REAL NOT NULL, completion TEXT NOT NULL,
                observed_seconds REAL, source TEXT NOT NULL,
                PRIMARY KEY(target,server_id,event_id)
            )""")
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS playback_history_key ON playback_events(target,server_id,plex_history_key) WHERE plex_history_key IS NOT NULL")
            db.execute("CREATE INDEX IF NOT EXISTS playback_user_time ON playback_events(target,server_id,user_id,viewed_at DESC)")
            db.execute("CREATE INDEX IF NOT EXISTS playback_user_item ON playback_events(target,server_id,user_id,item_id,viewed_at DESC)")
            db.execute("""CREATE TABLE IF NOT EXISTS playback_open_sessions (
                target TEXT NOT NULL, server_id TEXT NOT NULL, session_key TEXT NOT NULL,
                user_id TEXT NOT NULL, display_name TEXT NOT NULL, item_id TEXT NOT NULL,
                rating_key TEXT NOT NULL, title TEXT NOT NULL, year INTEGER,
                media_type TEXT NOT NULL, episode_title TEXT,
                started_at REAL NOT NULL, last_seen_at REAL NOT NULL,
                started_offset_ms INTEGER, last_offset_ms INTEGER, max_offset_ms INTEGER,
                duration_ms INTEGER, last_state TEXT NOT NULL, observed_seconds REAL NOT NULL DEFAULT 0,
                PRIMARY KEY(target,server_id,session_key)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS playback_sync (
                target TEXT NOT NULL, server_id TEXT NOT NULL, status TEXT NOT NULL,
                message TEXT NOT NULL, coverage_complete INTEGER,
                last_synced_at REAL, PRIMARY KEY(target,server_id)
            )""")
            db.execute("PRAGMA user_version=3")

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

    def playback_cursor(self, target: str, server_id: str) -> float | None:
        with self.connect() as db:
            row = db.execute("SELECT last_synced_at FROM playback_sync WHERE target=? AND server_id=?", (target, server_id)).fetchone()
        return row[0] if row else None

    def playback_server_id(self, target: str) -> str | None:
        with self.connect() as db:
            row = db.execute("SELECT server_id FROM playback_sync WHERE target=? ORDER BY last_synced_at DESC LIMIT 1", (target,)).fetchone()
        return row[0] if row else None

    def playback_rating_key_allowed(self, target: str, server_id: str, rating_key: str) -> bool:
        with self.connect() as db:
            return db.execute("SELECT 1 FROM playback_events WHERE target=? AND server_id=? AND rating_key=? LIMIT 1",
                              (target,server_id,rating_key)).fetchone() is not None

    def save_playback_sync(self, target: str, server_id: str, status: str, message: str,
                           synced_at: float | None = None, coverage_complete: bool | None = None) -> None:
        with self.connect() as db:
            db.execute("""INSERT INTO playback_sync(target,server_id,status,message,coverage_complete,last_synced_at)
                VALUES(?,?,?,?,?,?) ON CONFLICT(target,server_id) DO UPDATE SET
                status=excluded.status,message=excluded.message,
                coverage_complete=CASE WHEN playback_sync.coverage_complete=0 OR excluded.coverage_complete=0 THEN 0
                    ELSE COALESCE(excluded.coverage_complete,playback_sync.coverage_complete) END,
                last_synced_at=COALESCE(excluded.last_synced_at,playback_sync.last_synced_at)""",
                (target, server_id, status, message,
                 int(coverage_complete) if coverage_complete is not None else None, synced_at))

    @staticmethod
    def _event_id(prefix: str, key: str) -> str:
        return f"{prefix}:{sha256(key.encode('utf-8')).hexdigest()}"

    def import_playback_events(self, target: str, server_id: str, events: list[dict[str, object]]) -> int:
        added = 0
        with self.connect() as db:
            for event in events:
                history_key = event.get('history_key')
                event_id = self._event_id('plex', str(history_key or '|'.join(str(event.get(name, '')) for name in ('user_id', 'item_id', 'viewed_at'))))
                existing = db.execute("SELECT event_id FROM playback_events WHERE target=? AND server_id=? AND event_id=?", (target, server_id, event_id)).fetchone()
                if existing:
                    continue
                observed = None
                observed_row = None
                if history_key:
                    event_time = float(event['viewed_at'])
                    observed_row = db.execute("""SELECT event_id,observed_seconds,completion FROM playback_events
                        WHERE target=? AND server_id=? AND user_id=? AND item_id=?
                          AND source='plexscope' AND plex_history_key IS NULL
                          AND viewed_at BETWEEN ? AND ? ORDER BY ABS(viewed_at-?) LIMIT 1""",
                        (target, server_id, event['user_id'], event['item_id'], event_time-300, event_time+300, event_time)).fetchone()
                    if observed_row:
                        observed = observed_row['observed_seconds']
                values = (target, server_id, event_id, str(history_key) if history_key else None,
                          event['user_id'], event['display_name'], event['item_id'], event['rating_key'],
                          event['title'], event.get('year'), event['media_type'], event.get('episode_title'),
                          event['viewed_at'], observed_row['completion'] if observed_row else 'unknown', observed,
                          'combined' if observed_row else 'plex_history')
                if observed_row:
                    db.execute("DELETE FROM playback_events WHERE target=? AND server_id=? AND event_id=?", (target, server_id, observed_row['event_id']))
                db.execute("""INSERT OR IGNORE INTO playback_events
                    (target,server_id,event_id,plex_history_key,user_id,display_name,item_id,rating_key,title,year,
                     media_type,episode_title,viewed_at,completion,observed_seconds,source)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", values)
                added += db.execute("SELECT changes()").fetchone()[0]
        return added

    def observe_playback_sessions(self, target: str, server_id: str, sessions: list[dict[str, object]],
                                  now: float, max_gap_seconds: float) -> int:
        closed = 0
        current = {str(session['session_key']): session for session in sessions}
        with self.connect() as db:
            previous_rows = db.execute("SELECT * FROM playback_open_sessions WHERE target=? AND server_id=?", (target, server_id)).fetchall()
            previous = {row['session_key']: row for row in previous_rows}
            for session_key, session in current.items():
                old = previous.get(session_key)
                offset = session.get('view_offset_ms')
                duration = session.get('duration_ms')
                if old is None:
                    db.execute("""INSERT INTO playback_open_sessions
                        (target,server_id,session_key,user_id,display_name,item_id,rating_key,title,year,media_type,
                         episode_title,started_at,last_seen_at,started_offset_ms,last_offset_ms,max_offset_ms,duration_ms,last_state)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (target,server_id,session_key,session['user_id'],session['display_name'],session['item_id'],
                         session['rating_key'],session['title'],session.get('year'),session['media_type'],
                         session.get('episode_title'),now,now,offset,offset,offset,duration,session['state']))
                    continue
                elapsed = max(0.0, now-old['last_seen_at'])
                delta = (offset-old['last_offset_ms']) if offset is not None and old['last_offset_ms'] is not None else None
                watched = 0.0
                # Advancing media position is the evidence that the interval contained playback.
                # Large jumps are treated as seeks; no paused or unobserved time is filled in.
                if (0 < elapsed <= max_gap_seconds and delta is not None and delta > 0
                        and delta <= elapsed*1750+3000):
                    watched = min(elapsed, delta / 1000)
                max_offset = max(x for x in (old['max_offset_ms'], offset) if x is not None) if old['max_offset_ms'] is not None or offset is not None else None
                db.execute("""UPDATE playback_open_sessions SET
                    user_id=?,display_name=?,item_id=?,rating_key=?,title=?,year=?,media_type=?,episode_title=?,
                    last_seen_at=?,last_offset_ms=?,max_offset_ms=?,duration_ms=?,last_state=?,observed_seconds=observed_seconds+?
                    WHERE target=? AND server_id=? AND session_key=?""",
                    (session['user_id'],session['display_name'],session['item_id'],session['rating_key'],session['title'],
                     session.get('year'),session['media_type'],session.get('episode_title'),now,offset,max_offset,
                     duration,session['state'],watched,target,server_id,session_key))

            for session_key, old in previous.items():
                if session_key in current:
                    continue
                observed = float(old['observed_seconds'])
                if observed > 0:
                    complete = False
                    if old['duration_ms'] and old['started_offset_ms'] is not None and old['max_offset_ms'] is not None:
                        threshold = old['duration_ms'] * 0.9
                        complete = old['started_offset_ms'] < threshold <= old['max_offset_ms']
                    completion = 'completed' if complete else 'partial'
                    event_id = self._event_id('session', f"{session_key}|{old['started_at']}")
                    viewed_at = now
                    history = db.execute("""SELECT event_id FROM playback_events WHERE target=? AND server_id=?
                        AND user_id=? AND item_id=? AND source='plex_history' AND viewed_at BETWEEN ? AND ?
                        ORDER BY ABS(viewed_at-?) LIMIT 1""",
                        (target,server_id,old['user_id'],old['item_id'],now-300,now+300,now)).fetchone()
                    if history:
                        db.execute("UPDATE playback_events SET completion=?,observed_seconds=?,source='combined' WHERE target=? AND server_id=? AND event_id=?",
                                   (completion,observed,target,server_id,history['event_id']))
                    else:
                        db.execute("""INSERT OR IGNORE INTO playback_events
                            (target,server_id,event_id,user_id,display_name,item_id,rating_key,title,year,media_type,
                             episode_title,viewed_at,completion,observed_seconds,source)
                            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (target,server_id,event_id,old['user_id'],old['display_name'],old['item_id'],old['rating_key'],
                             old['title'],old['year'],old['media_type'],old['episode_title'],viewed_at,completion,observed,'plexscope'))
                    closed += 1
                db.execute("DELETE FROM playback_open_sessions WHERE target=? AND server_id=? AND session_key=?", (target,server_id,session_key))
        return closed

    def playback_status(self, target: str, server_id: str) -> dict[str, object]:
        with self.connect() as db:
            sync = db.execute("SELECT status,message,coverage_complete,last_synced_at FROM playback_sync WHERE target=? AND server_id=?", (target,server_id)).fetchone()
            coverage = db.execute("SELECT MIN(viewed_at) FROM playback_events WHERE target=? AND server_id=?", (target,server_id)).fetchone()[0]
        return {
            'status': sync['status'] if sync else 'pending',
            'message': sync['message'] if sync else 'Waiting for Plex viewing history.',
            'coverage_complete': bool(sync['coverage_complete']) if sync and sync['coverage_complete'] is not None else None,
            'last_synced_at': datetime.fromtimestamp(sync['last_synced_at'], timezone.utc) if sync and sync['last_synced_at'] else None,
            'coverage_start': datetime.fromtimestamp(coverage, timezone.utc) if coverage is not None else None,
        }

    def viewing_leaderboard(self, target: str, server_id: str | None, period: str, media_filter: str,
                            sort_by: str, now: float, limit: int = 100) -> dict[str, object]:
        status = self.playback_status(target, server_id) if server_id else {
            'status':'pending','message':'Waiting for an identified Plex server.','coverage_complete':None,
            'last_synced_at':None,'coverage_start':None}
        since = {'7d': now-7*86400, '30d': now-30*86400, '365d': now-365*86400, 'all': 0}[period]
        media_sql = '' if media_filter == 'both' else ' AND media_type=?'
        params: list[object] = [target, server_id, since, now]
        if media_filter != 'both':
            params.append('movie' if media_filter == 'movies' else 'tv')
        order = {'watch_time':'observed_watch_seconds DESC, completed_plays DESC, user_id ASC',
                 'completed_plays':'completed_plays DESC, observed_watch_seconds DESC, user_id ASC',
                 'unique_titles':'unique_titles DESC, completed_plays DESC, user_id ASC'}[sort_by]
        with self.connect() as db:
            rows = db.execute(f"""SELECT e.user_id,
                (SELECT x.display_name FROM playback_events x WHERE x.target=e.target AND x.server_id=e.server_id AND x.user_id=e.user_id ORDER BY x.viewed_at DESC LIMIT 1) AS display_name,
                COALESCE(SUM(e.observed_seconds),0) AS observed_watch_seconds,
                SUM(e.observed_seconds IS NOT NULL) AS observed_event_count,
                COUNT(*) AS recorded_events,
                SUM(e.completion='completed') AS completed_plays,
                COUNT(DISTINCT e.item_id) AS unique_titles,MAX(e.viewed_at) AS last_activity
                FROM playback_events e WHERE e.target=? AND e.server_id=? AND e.viewed_at>=? AND e.viewed_at<=?{media_sql}
                GROUP BY e.user_id ORDER BY {order} LIMIT ?""", (*params, limit)).fetchall()
        users = [{
            'user_id':row['user_id'],'display_name':row['display_name'] or 'Plex user',
            'observed_watch_seconds':row['observed_watch_seconds'] or 0,
            'observed_event_count':row['observed_event_count'] or 0,
            'recorded_events':row['recorded_events'] or 0,
            'completed_plays':row['completed_plays'] or 0,'unique_titles':row['unique_titles'] or 0,
            'last_activity':datetime.fromtimestamp(row['last_activity'],timezone.utc) if row['last_activity'] else None,
        } for row in rows]
        return {**status,'period':period,'media_filter':media_filter,'sort_by':sort_by,'observed_interval_seconds':0,'users':users}

    def playback_profile(self, target: str, server_id: str | None, user_id: str, period: str,
                         media_filter: str, now: float, limit: int = 50) -> dict[str, object]:
        status = self.playback_status(target,server_id) if server_id else {
            'status':'pending','message':'Waiting for an identified Plex server.','coverage_complete':None,
            'last_synced_at':None,'coverage_start':None}
        since = {'7d':now-7*86400,'30d':now-30*86400,'365d':now-365*86400,'all':0}[period]
        media_sql = '' if media_filter=='both' else ' AND media_type=?'
        params: list[object]=[target,server_id,user_id,since,now]
        if media_filter!='both': params.append('movie' if media_filter=='movies' else 'tv')
        with self.connect() as db:
            display = db.execute("SELECT display_name FROM playback_events WHERE target=? AND server_id=? AND user_id=? ORDER BY viewed_at DESC LIMIT 1",(target,server_id,user_id)).fetchone()
            recent_rows=db.execute(f"""SELECT event_id,item_id,rating_key,title,year,media_type,episode_title,viewed_at,completion,observed_seconds,source
                FROM playback_events WHERE target=? AND server_id=? AND user_id=? AND viewed_at>=? AND viewed_at<=?{media_sql}
                ORDER BY viewed_at DESC,event_id ASC LIMIT ?""",(*params,limit)).fetchall()
            repeat_rows=db.execute(f"""SELECT item_id,MAX(rating_key) rating_key,MAX(title) title,MAX(year) year,media_type,
                SUM(completion='completed') completed_plays,COUNT(*) recorded_plays,
                COALESCE(SUM(observed_seconds),0) observed_watch_seconds,
                MIN(viewed_at) first_watched_at,MAX(viewed_at) last_watched_at
                FROM playback_events WHERE target=? AND server_id=? AND user_id=? AND viewed_at>=? AND viewed_at<=?{media_sql}
                GROUP BY item_id,media_type HAVING COUNT(*)>1
                ORDER BY recorded_plays DESC,completed_plays DESC,observed_watch_seconds DESC,item_id ASC LIMIT ?""",(*params,limit)).fetchall()
            rewatched=[]
            for row in repeat_rows:
                dates=db.execute("""SELECT viewed_at FROM playback_events WHERE target=? AND server_id=? AND user_id=? AND item_id=?
                    AND media_type=? AND viewed_at>=? AND viewed_at<=? ORDER BY viewed_at DESC LIMIT 50""",
                    (target,server_id,user_id,row['item_id'],row['media_type'],since,now)).fetchall()
                rewatched.append({'item_id':row['item_id'],'rating_key':row['rating_key'],'title':row['title'],'year':row['year'],
                    'media_type':row['media_type'],'completed_plays':row['completed_plays'],'repeat_plays':max(0,row['recorded_plays']-1),
                    'observed_watch_seconds':row['observed_watch_seconds'] or 0,
                    'first_watched_at':datetime.fromtimestamp(row['first_watched_at'],timezone.utc),
                    'last_watched_at':datetime.fromtimestamp(row['last_watched_at'],timezone.utc),
                    'watch_dates':[datetime.fromtimestamp(x['viewed_at'],timezone.utc) for x in dates]})
        events=[{'event_id':r['event_id'],'item_id':r['item_id'],'rating_key':r['rating_key'],'title':r['title'],'year':r['year'],
            'media_type':r['media_type'],'episode_title':r['episode_title'],'viewed_at':datetime.fromtimestamp(r['viewed_at'],timezone.utc),
            'completion':r['completion'],'observed_seconds':r['observed_seconds'],'source':r['source']} for r in recent_rows]
        return {**status,'user_id':user_id,'display_name':display['display_name'] if display else 'Plex user',
            'period':period,'media_filter':media_filter,'recent_events':events,'most_rewatched':rewatched}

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
