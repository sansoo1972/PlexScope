import { afterEach, describe, expect, it, vi } from 'vitest';
import { fetchSnapshot, snapshotSchema } from './api';

const sample = {
  collected_at: '2026-12-24T12:00:00Z',
  poll_seconds: 15,
  connection: {
    status: 'unconfigured',
    message: 'Set up Plex',
    name: null,
    version: null,
    identifier: null,
  },
  sessions: { status: 'unavailable', message: 'Not connected', items: [] },
  libraries: { status: 'unavailable', message: 'Not connected', items: [] },
  recent: { status: 'unavailable', message: 'Not connected', items: [] },
  plex_process: {
    status: 'unavailable',
    message: 'No local process',
    process_count: null,
    cpu_percent: null,
    memory_bytes: null,
    memory_percent: null,
    memory_basis: null,
  },
  host: {
    status: 'disabled',
    cpu_percent: null,
    memory_percent: null,
    disk_percent: null,
    network_sent_bytes: null,
    network_received_bytes: null,
  },
};
afterEach(() => vi.unstubAllGlobals());
describe('dashboard contract', () => {
  it('preserves missing measurements', () => {
    expect(snapshotSchema.parse(sample).host.cpu_percent).toBeNull();
  });
  it('rejects malformed external data', () => {
    expect(
      snapshotSchema.safeParse({
        ...sample,
        host: { ...sample.host, cpu_percent: 105 },
      }).success,
    ).toBe(false);
    expect(
      snapshotSchema.safeParse({ ...sample, connection: { status: 'healthy' } })
        .success,
    ).toBe(false);
  });
  it('checks HTTP status before accepting data', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false }));
    await expect(fetchSnapshot(new AbortController().signal)).rejects.toThrow(
      'Dashboard API unavailable',
    );
  });
  it('validates fetched snapshots', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({ ok: true, json: async () => sample }),
    );
    expect(await fetchSnapshot(new AbortController().signal)).toEqual(sample);
  });
});

describe('live Plex collections', () => {
  it('accepts a measured zero sessions and populated libraries', () => {
    const live = snapshotSchema.parse({
      ...sample,
      sessions: { status: 'available', message: 'Live sessions', items: [] },
      libraries: {
        status: 'available',
        message: 'Live counts',
        items: [{ id: '1', title: 'Movies', type: 'movie', count: 42 }],
      },
    });
    expect(live.sessions.status).toBe('available');
    expect(live.sessions.items).toHaveLength(0);
    expect(live.libraries.items[0].count).toBe(42);
  });
  it('rejects invalid playback progress', () => {
    const invalid = {
      ...sample,
      sessions: {
        status: 'available',
        message: 'Live',
        items: [
          {
            id: '1',
            title: 'Example',
            user: 'Alex',
            player: 'TV',
            state: 'playing',
            mode: 'Direct Play',
            progress: 101,
          },
        ],
      },
    };
    expect(snapshotSchema.safeParse(invalid).success).toBe(false);
  });
});
