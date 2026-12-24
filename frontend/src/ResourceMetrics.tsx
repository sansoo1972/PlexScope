import type { Snapshot } from './api';
import Stat from './Stat';

type ProcessMetrics = Snapshot['plex_process'];

export function formatBytes(value: number | null | undefined): string {
  if (value == null) return '—';
  if (value < 1024) return `${value} B`;
  const units = ['KiB', 'MiB', 'GiB', 'TiB'];
  const index = Math.min(
    Math.floor(Math.log(value) / Math.log(1024)) - 1,
    units.length - 1,
  );
  return `${(value / 1024 ** (index + 1)).toFixed(1)} ${units[index]}`;
}

export function plexMemoryDetail(metrics: ProcessMetrics | undefined): string {
  if (metrics?.memory_bytes == null) return 'Plex process RAM unavailable';
  const basis =
    metrics.memory_basis === 'private_uss' ? 'private USS' : 'resident RSS';
  return `${metrics.memory_percent == null ? 'RAM share unavailable' : `${metrics.memory_percent.toFixed(1)}% of total RAM`} · ${basis}`;
}

export function PlexResourceStats({
  metrics,
}: {
  metrics: ProcessMetrics | undefined;
}) {
  return (
    <>
      <Stat
        title="Plex CPU"
        value={
          metrics?.cpu_percent == null
            ? '—'
            : `${metrics.cpu_percent.toFixed(1)}%`
        }
        detail={
          metrics?.cpu_percent == null
            ? 'Plex process CPU unavailable'
            : 'Plex + child processes · all cores'
        }
        icon="◉"
      />
      <Stat
        title="Plex RAM"
        value={formatBytes(metrics?.memory_bytes)}
        detail={plexMemoryDetail(metrics)}
        icon="▥"
      />
    </>
  );
}

function Resource({
  label,
  value,
  display,
}: {
  label: string;
  value: number | null | undefined;
  display?: string;
}) {
  return (
    <div className="resource">
      <div>
        <span>{label}</span>
        <strong>
          {display ?? (value == null ? 'Unavailable' : `${value.toFixed(1)}%`)}
        </strong>
      </div>
      <div className="meter">
        <span style={{ width: `${Math.min(100, Math.max(0, value ?? 0))}%` }} />
      </div>
    </div>
  );
}

export function PlexResources({
  metrics,
  compact = false,
}: {
  metrics: ProcessMetrics | undefined;
  compact?: boolean;
}) {
  return (
    <section
      className={`panel ${compact ? 'resources' : 'system-panel'}`}
      aria-label="Plex process resources"
    >
      <div className="section-heading">
        <h2>Plex process resources</h2>
        <span className="pill">{metrics?.status ?? 'Unavailable'}</span>
      </div>
      <p>{metrics?.message ?? 'Waiting for Plex process measurements.'}</p>
      <Resource
        label="Plex CPU · all-core capacity"
        value={metrics?.cpu_percent}
      />
      <Resource
        label="Plex RAM"
        value={metrics?.memory_percent}
        display={
          metrics?.memory_bytes == null
            ? 'Unavailable'
            : formatBytes(metrics.memory_bytes)
        }
      />
      <p className="resource-method">{plexMemoryDetail(metrics)}</p>
      <div className="resource-note">
        {metrics?.process_count != null
          ? `${metrics.process_count} observed Plex processes. `
          : ''}
        CPU: 100% means all logical cores fully busy with Plex.{' '}
        {metrics?.memory_basis === 'resident_rss'
          ? 'RAM is summed resident memory (RSS); shared pages may be counted more than once.'
          : metrics?.memory_basis === 'private_uss'
            ? 'RAM is private memory (USS), excluding shared pages.'
            : 'Unrelated applications are excluded.'}
      </div>
    </section>
  );
}

export function HostContext({
  host,
  expanded = false,
}: {
  host: Snapshot['host'] | undefined;
  expanded?: boolean;
}) {
  return (
    <aside className="host-context panel" aria-label="Whole-machine context">
      <div className="host-context-label">
        <strong>Whole machine</strong>
        <small>Context only · all applications</small>
      </div>
      <span>
        CPU{' '}
        <strong>
          {host?.cpu_percent == null
            ? 'Unavailable'
            : `${host.cpu_percent.toFixed(1)}%`}
        </strong>
      </span>
      <span>
        RAM{' '}
        <strong>
          {host?.memory_percent == null
            ? 'Unavailable'
            : `${host.memory_percent.toFixed(1)}%`}
        </strong>
      </span>
      <span className="host-context-state">
        {host?.status === 'available'
          ? 'PlexScope host · live'
          : host?.status === 'disabled'
            ? 'Enable PLEXSCOPE_COLLECT_HOST_METRICS for host context.'
            : 'Host context unavailable'}
      </span>
      {expanded && (
        <details>
          <summary>Whole-machine disk and network</summary>
          <p>
            Root disk used:{' '}
            {host?.disk_percent == null
              ? 'Unavailable'
              : `${host.disk_percent.toFixed(1)}%`}
            . Network counters since boot: sent{' '}
            {host?.network_sent_bytes?.toLocaleString() ?? '—'} bytes; received{' '}
            {host?.network_received_bytes?.toLocaleString() ?? '—'} bytes. These
            are machine-wide, not Plex-specific.
          </p>
        </details>
      )}
    </aside>
  );
}
