import { describe, expect, it } from 'vitest';
import type { ResourceSample } from './api';
import { chartSeries, mergeSamples } from './resourceSeries';
const point = (
  seconds: number,
  overrides: Partial<ResourceSample> = {},
): ResourceSample => ({
  interval_seconds: 2,
  timestamp: new Date(seconds * 1000).toISOString(),
  source: 'plexscope',
  server_id: 'server',
  status: 'available',
  cpu_percent: 25,
  memory_bytes: 104857600,
  memory_percent: 1,
  memory_basis: 'resident_rss',
  process_count: 2,
  ...overrides,
});
describe('resource graph contracts', () => {
  it('deduplicates reconnect samples, sorts and expires the old window', () => {
    const merged = mergeSamples(
      [point(1), point(2)],
      [point(3), point(2, { cpu_percent: 50 })],
      2000,
    );
    expect(merged.map((item) => item.cpu_percent)).toEqual([50, 25]);
  });
  it('preserves measured zero and unavailable gaps', () => {
    const series = chartSeries(
      [
        point(1, { cpu_percent: 0 }),
        point(3, { cpu_percent: null, memory_bytes: null }),
      ],
      2,
    );
    expect(series[0].cpu).toBe(0);
    expect(series[1].cpu).toBeNull();
    expect(series[1].ram).toBeNull();
  });
  it('breaks the line across application downtime', () => {
    const series = chartSeries([point(1), point(30)], 2);
    expect(series).toHaveLength(3);
    expect(series[1].cpu).toBeNull();
    expect(series[1].ram).toBeNull();
  });
  it('does not join RAM across different accounting bases or servers', () => {
    expect(
      chartSeries([point(1), point(3, { memory_basis: 'private_uss' })], 2)[1]
        .ram,
    ).toBeNull();
    expect(
      chartSeries([point(1), point(3, { server_id: 'other' })], 2)[1].cpu,
    ).toBeNull();
  });
  it('converts bytes to MiB without using whole-machine metrics', () => {
    expect(chartSeries([point(1)], 2)[0].ram).toBe(100);
  });
});

it('honors the recorded cadence when configuration changes', () => {
  const series = chartSeries(
    [point(1, { interval_seconds: 10 }), point(11, { interval_seconds: 10 })],
    2,
  );
  expect(series).toHaveLength(2);
});

it('shows imported RAM percentages without fabricated MiB and separates sources', () => {
  const series = chartSeries(
    [
      point(1),
      point(6, {
        source: 'plex_statistics',
        memory_basis: 'plex_reported_percent',
        memory_bytes: null,
        memory_percent: 0.7,
      }),
    ],
    5,
  );
  expect(series).toHaveLength(3);
  expect(series[1].cpu).toBeNull();
  expect(series[2].memoryPercent).toBe(0.7);
  expect(series[2].ram).toBeNull();
  expect(series[2].source).toBe('plex_statistics');
});
