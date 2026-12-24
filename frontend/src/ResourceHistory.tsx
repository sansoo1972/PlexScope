import { useEffect, useMemo, useState } from 'react';
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { millisecondsUntilPoll } from './polling';
import { resourceHistorySchema } from './api';
import type {
  ResourceHistory as History,
  ResourceSample,
  ResourceState,
} from './api';
import { chartSeries, mergeSamples } from './resourceSeries';
import { formatBytes } from './ResourceMetrics';

export default function ResourceHistory({
  state,
  stale,
  connected,
}: {
  state: ResourceState | null;
  stale: boolean;
  connected: boolean;
}) {
  const [ramPercent, setRamPercent] = useState(true);
  const [windowSeconds, setWindow] = useState(300);
  const [history, setHistory] = useState<History | null>(null);
  const [tail, setTail] = useState<ResourceSample[]>([]);
  const [error, setError] = useState(false);
  const [clock, setClock] = useState(Date.now());
  useEffect(() => {
    const point = state?.latest;
    if (point) {
      setTail((previous) => {
        const unique = previous.filter(
          (item) => item.timestamp !== point.timestamp,
        );
        const last = unique.at(-1);
        if (
          last &&
          Date.parse(point.timestamp) - Date.parse(last.timestamp) >
            state.sample_seconds * 2500
        ) {
          unique.push({
            ...point,
            timestamp: new Date(
              Date.parse(last.timestamp) + state.sample_seconds * 1000,
            ).toISOString(),
            cpu_percent: null,
            memory_bytes: null,
            memory_percent: null,
            memory_basis: null,
            status: 'unavailable',
          });
        }
        return [...unique, point].slice(-600);
      });
      setClock(Date.now());
    }
  }, [state]);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    setHistory(null);
    async function load() {
      let delay = millisecondsUntilPoll(state?.sample_seconds ?? 60);
      try {
        const response = await fetch(
          `/api/resources/history?window_seconds=${windowSeconds}`,
          { signal: controller.signal, cache: 'no-store' },
        );
        if (!response.ok) throw new Error('History unavailable');
        const next = resourceHistorySchema.parse(await response.json());
        if (!controller.signal.aborted) {
          setHistory(next);
          setError(false);
          setClock(Date.now());
          const last = next.points.at(-1)?.timestamp;
          if (last)
            setTail((previous) =>
              previous.filter((item) => item.timestamp > last),
            );
          delay = millisecondsUntilPoll(next.sample_seconds);
        }
      } catch {
        if (!controller.signal.aborted) setError(true);
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(load, delay);
      }
    }
    void load();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [
    windowSeconds,
    connected,
    state?.latest?.server_id,
    state?.history_revision,
    state?.sample_seconds,
  ]);
  const data = useMemo(() => {
    const points = mergeSamples(
      history?.points ?? [],
      tail,
      clock - windowSeconds * 1000,
    );
    const selected = history?.server_id ?? state?.latest?.server_id;
    return chartSeries(
      points.filter(
        (point) =>
          point.server_id === null || !selected || point.server_id === selected,
      ),
      Math.max(history?.bucket_seconds ?? 60, state?.sample_seconds ?? 60),
    );
  }, [history, tail, clock, windowSeconds, state]);
  const current = stale ? null : state?.metrics;
  return (
    <section
      className="panel resource-history"
      aria-label="Plex CPU and RAM history"
    >
      <div className="section-heading">
        <div>
          <h2>Plex resource history</h2>
          <p>
            {stale
              ? 'Live measurements unavailable · retrying'
              : connected
                ? 'Live · WebSocket updates'
                : 'Live · polling fallback'}{' '}
            · Plex processes only
          </p>
        </div>
        <label>
          Time range{' '}
          <select
            aria-label="Resource history time range"
            value={windowSeconds}
            onChange={(event) => setWindow(Number(event.target.value))}
          >
            {[
              [300, '5 minutes'],
              [900, '15 minutes'],
              [3600, '1 hour'],
              [86400, '24 hours'],
            ].map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      {(error ||
        history?.storage_available === false ||
        state?.storage_available === false) && (
        <p role="status" className="history-warning">
          Saved history is unavailable; showing only buffered/live samples. Gaps
          are not zero usage.
        </p>
      )}
      <p className="history-caption">
        {history?.backfill_message ??
          'Checking existing Plex resource statistics.'}
      </p>
      <label className="history-caption">
        RAM units{' '}
        <select
          aria-label="Resource history RAM units"
          value={ramPercent ? 'percent' : 'mib'}
          onChange={(event) => setRamPercent(event.target.value === 'percent')}
        >
          <option value="percent">% of physical RAM · all sources</option>
          <option value="mib">MiB · local measurements only</option>
        </select>
      </label>
      <div className="resource-history-grid">
        {(['cpu', 'ram'] as const).map((metric) => (
          <article key={metric}>
            <div className="history-value">
              <span>
                {metric === 'cpu' ? 'Plex CPU · source labeled' : 'Plex RAM'}
              </span>
              <strong>
                {metric === 'cpu'
                  ? current?.cpu_percent == null
                    ? '—'
                    : `${current.cpu_percent.toFixed(1)}%`
                  : ramPercent
                    ? current?.memory_percent == null
                      ? '—'
                      : `${current.memory_percent.toFixed(2)}%`
                    : formatBytes(current?.memory_bytes)}
              </strong>
            </div>
            <div className="resource-line-chart">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart
                  data={data}
                  margin={{ top: 12, right: 12, bottom: 0, left: 0 }}
                >
                  <CartesianGrid
                    vertical={false}
                    stroke="var(--line)"
                    strokeDasharray="3 5"
                  />
                  <XAxis
                    dataKey="time"
                    type="number"
                    domain={[clock - windowSeconds * 1000, clock]}
                    tickFormatter={(value) =>
                      new Date(value).toLocaleTimeString([], {
                        hour: '2-digit',
                        minute: '2-digit',
                      })
                    }
                    tick={{ fill: 'var(--muted)', fontSize: 10 }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <YAxis
                    domain={metric === 'cpu' ? [0, 100] : [0, 'auto']}
                    unit={metric === 'cpu' || ramPercent ? '%' : ' MiB'}
                    width={65}
                    tick={{ fill: 'var(--muted)', fontSize: 10 }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip
                    content={({ active, payload, label }) => {
                      const row = payload?.[0]?.payload as
                        ReturnType<typeof chartSeries>[number] | undefined;
                      if (!active || !row) return null;
                      return (
                        <div className="history-tooltip">
                          <strong>
                            {new Date(Number(label)).toLocaleString()}
                          </strong>
                          <p>
                            Plex CPU:{' '}
                            {row.cpu == null
                              ? 'Unavailable'
                              : `${row.cpu.toFixed(1)}%`}
                          </p>
                          <p>
                            Plex RAM:{' '}
                            {ramPercent
                              ? row.memoryPercent == null
                                ? 'Unavailable'
                                : `${row.memoryPercent.toFixed(2)}%`
                              : row.ram == null
                                ? 'Bytes not supplied by Plex statistics'
                                : `${row.ram.toFixed(1)} MiB`}
                          </p>
                          <p>
                            Source:{' '}
                            {row.source === 'plex_statistics'
                              ? 'Plex-reported server statistics'
                              : 'PlexScope local process tree'}{' '}
                            · {row.basis ?? 'RAM basis unavailable'}
                            {row.memoryPercent == null
                              ? ''
                              : ` · ${row.memoryPercent.toFixed(1)}% physical RAM`}
                          </p>
                          <p>
                            Observed Plex processes (max/bucket):{' '}
                            {row.processCount ?? 'Unavailable'}
                          </p>
                        </div>
                      );
                    }}
                  />
                  <Line
                    type="linear"
                    dataKey={
                      metric === 'ram' && ramPercent ? 'memoryPercent' : metric
                    }
                    stroke={metric === 'cpu' ? '#edb15f' : '#7bbf9b'}
                    strokeWidth={2}
                    dot={data.length < 3}
                    connectNulls={false}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </article>
        ))}
      </div>
      {!data.some(
        (point) =>
          point.cpu !== null ||
          point.ram !== null ||
          point.memoryPercent !== null,
      ) && (
        <p className="history-empty">
          Waiting for readable local Plex counters. Unavailable samples are
          recorded as gaps.
        </p>
      )}
      <p className="history-caption">
        {history?.first_recorded_at
          ? `${history.storage_available ? 'Retained' : 'In-memory'} coverage begins ${new Date(history.first_recorded_at).toLocaleString()}.`
          : 'No saved resource history yet.'}{' '}
        Sampling every {state?.sample_seconds ?? 60}s on clock boundaries while
        PlexScope runs.{' '}
        {history
          ? `${history.retention_days}-day retention; ${history.bucket_seconds.toFixed(1)}s bucket averages.`
          : ''}{' '}
        RAM basis: {current?.memory_basis ?? 'unavailable'}
        {current?.memory_percent == null
          ? ''
          : ` · ${current.memory_percent.toFixed(1)}% physical RAM`}
        . Gaps, source changes and memory-basis changes break the line; shared
        RSS pages can overlap.
      </p>
    </section>
  );
}
