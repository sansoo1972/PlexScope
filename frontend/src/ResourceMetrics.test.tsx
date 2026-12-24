import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import type { Snapshot } from './api';
import {
  formatBytes,
  HostContext,
  PlexResources,
  PlexResourceStats,
} from './ResourceMetrics';

const plex: Snapshot['plex_process'] = {
  status: 'available',
  message: 'Plex server and children',
  process_count: 2,
  cpu_percent: 4.5,
  memory_bytes: 104857600,
  memory_percent: 2,
  memory_basis: 'private_uss',
};
const host: Snapshot['host'] = {
  status: 'available',
  cpu_percent: 98,
  memory_percent: 50,
  disk_percent: 80,
  network_sent_bytes: 100,
  network_received_bytes: 200,
};

describe('Plex-specific resource presentation', () => {
  it('formats RAM bytes without turning missing data into zero', () => {
    expect(formatBytes(null)).toBe('—');
    expect(formatBytes(0)).toBe('0 B');
    expect(formatBytes(104857600)).toBe('100.0 MiB');
  });
  it('uses Plex CPU and RAM in the primary cards', () => {
    const html = renderToStaticMarkup(<PlexResourceStats metrics={plex} />);
    expect(html).toContain('Plex CPU');
    expect(html).toContain('4.5%');
    expect(html).toContain('Plex RAM');
    expect(html).toContain('100.0 MiB');
    expect(html).toContain('private USS');
    expect(html).not.toContain('98.0%');
    expect(html).not.toContain('50.0%');
  });
  it('labels whole-machine usage as separate context', () => {
    const html = renderToStaticMarkup(<HostContext host={host} />);
    expect(html).toContain('Whole machine');
    expect(html).toContain('Context only · all applications');
    expect(html).toContain('98.0%');
    expect(html).toContain('50.0%');
  });
  it('discloses shared-page accounting for resident RAM', () => {
    const html = renderToStaticMarkup(
      <PlexResources metrics={{ ...plex, memory_basis: 'resident_rss' }} />,
    );
    expect(html).toContain('resident RSS');
    expect(html).toContain('shared pages may be counted more than once');
  });
  it('shows unavailable Plex metrics without a host fallback', () => {
    const html = renderToStaticMarkup(
      <PlexResourceStats metrics={undefined} />,
    );
    expect(html).toContain('Plex process CPU unavailable');
    expect(html).toContain('Plex process RAM unavailable');
    expect(html).not.toContain('0.0%');
  });
});
