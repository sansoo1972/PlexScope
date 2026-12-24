import { z } from 'zod';

const percent = z.number().min(0).max(100).nullable();
const collectionStatus = z.enum(['available', 'partial', 'unavailable']);
const playback = z.object({
  id: z.string(),
  title: z.string(),
  user: z.string(),
  player: z.string(),
  state: z.string(),
  mode: z.enum(['Direct Play', 'Direct Stream', 'Transcoding', 'Unknown']),
  progress: percent,
});
const library = z.object({
  id: z.string(),
  title: z.string(),
  type: z.string(),
  count: z.number().int().nonnegative().nullable(),
});
const recent = z.object({
  id: z.string(),
  title: z.string(),
  type: z.string(),
  year: z.number().int().nullable(),
  added_at: z.string().datetime().nullable(),
});
function collection<T extends z.ZodType>(item: T) {
  return z.object({
    status: collectionStatus,
    message: z.string(),
    items: z.array(item),
  });
}
export const snapshotSchema = z.object({
  collected_at: z.string().datetime(),
  poll_seconds: z.number().int().min(5).max(300),
  connection: z.object({
    status: z.enum([
      'unconfigured',
      'online',
      'offline',
      'unauthorized',
      'invalid_response',
    ]),
    message: z.string(),
    name: z.string().nullable(),
    version: z.string().nullable(),
    identifier: z.string().nullable(),
  }),
  sessions: collection(playback),
  libraries: collection(library),
  recent: collection(recent),
  plex_process: z.object({
    status: z.enum(['available', 'partial', 'disabled', 'unavailable']),
    message: z.string(),
    process_count: z.number().int().positive().nullable(),
    cpu_percent: percent,
    memory_bytes: z.number().int().nonnegative().nullable(),
    memory_percent: z.number().nonnegative().nullable(),
    memory_basis: z.enum(['private_uss', 'resident_rss']).nullable(),
  }),
  host: z.object({
    status: z.enum(['available', 'disabled', 'unavailable']),
    cpu_percent: percent,
    memory_percent: percent,
    disk_percent: percent,
    network_sent_bytes: z.number().nonnegative().nullable(),
    network_received_bytes: z.number().nonnegative().nullable(),
  }),
});
export type Snapshot = z.infer<typeof snapshotSchema>;

export async function fetchSnapshot(signal: AbortSignal): Promise<Snapshot> {
  const response = await fetch('/api/dashboard', { signal, cache: 'no-store' });
  if (!response.ok) throw new Error('Dashboard API unavailable');
  return snapshotSchema.parse(await response.json());
}
