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
  artwork_available: z.boolean(),
  season_number: z.number().int().nullable(),
  external_ids: z.record(z.string(), z.string()),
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

export const resourceSampleSchema = z.object({
  source: z.enum(['plexscope', 'plex_statistics']).default('plexscope'),
  interval_seconds: z.number().min(1),
  timestamp: z.string().datetime(),
  server_id: z.string().nullable(),
  status: z.enum(['available', 'partial', 'disabled', 'unavailable']),
  cpu_percent: percent,
  memory_bytes: z.number().nonnegative().nullable(),
  memory_percent: z.number().nonnegative().nullable(),
  memory_basis: z
    .enum(['private_uss', 'resident_rss', 'plex_reported_percent'])
    .nullable(),
  process_count: z.number().int().positive().nullable(),
});
export const resourceStateSchema = z.object({
  history_revision: z.number().int().nonnegative().default(0),
  latest: resourceSampleSchema.nullable(),
  metrics: snapshotSchema.shape.plex_process,
  sample_seconds: z.number().min(1).max(300),
  storage_available: z.boolean(),
});
export const resourceHistorySchema = z.object({
  backfill_status: z.enum(['pending', 'available', 'unavailable']),
  backfill_message: z.string(),
  storage_available: z.boolean(),
  points: z.array(resourceSampleSchema),
  window_seconds: z.number().positive(),
  bucket_seconds: z.number().positive(),
  sample_seconds: z.number().positive(),
  retention_days: z.number().positive(),
  first_recorded_at: z.string().datetime().nullable(),
  server_id: z.string().nullable(),
});
export type ResourceSample = z.infer<typeof resourceSampleSchema>;
export type ResourceState = z.infer<typeof resourceStateSchema>;
export type ResourceHistory = z.infer<typeof resourceHistorySchema>;

const viewingPeriod = z.enum(['7d', '30d', '365d', 'all']);
const viewingMediaFilter = z.enum(['movies', 'tv', 'both']);
const viewingSort = z.enum(['watch_time', 'completed_plays', 'unique_titles']);
const playbackEvent = z.object({
  event_id: z.string(),
  item_id: z.string(),
  rating_key: z.string(),
  title: z.string(),
  year: z.number().int().nullable(),
  media_type: z.enum(['movie', 'tv']),
  episode_title: z.string().nullable(),
  viewed_at: z.string().datetime(),
  completion: z.enum(['completed', 'partial', 'unknown']),
  observed_seconds: z.number().nonnegative().nullable(),
  source: z.enum(['plex_history', 'plexscope', 'combined']),
});
const playbackTitle = z.object({
  item_id: z.string(),
  rating_key: z.string(),
  title: z.string(),
  year: z.number().int().nullable(),
  media_type: z.enum(['movie', 'tv']),
  completed_plays: z.number().int().nonnegative(),
  repeat_plays: z.number().int().nonnegative(),
  observed_watch_seconds: z.number().nonnegative(),
  first_watched_at: z.string().datetime(),
  last_watched_at: z.string().datetime(),
  watch_dates: z.array(z.string().datetime()),
});
const viewingStatus = z.object({
  status: z.enum(['pending', 'available', 'partial', 'unavailable', 'disabled']),
  message: z.string(),
  period: viewingPeriod,
  media_filter: viewingMediaFilter,
  coverage_start: z.string().datetime().nullable(),
  coverage_complete: z.boolean().nullable(),
  last_synced_at: z.string().datetime().nullable(),
});
export const viewingHistorySchema = viewingStatus.extend({
  sort_by: viewingSort,
  observed_interval_seconds: z.number().nonnegative(),
  users: z.array(z.object({
    user_id: z.string(),
    display_name: z.string(),
    observed_watch_seconds: z.number().nonnegative(),
    observed_event_count: z.number().int().nonnegative(),
    recorded_events: z.number().int().nonnegative(),
    completed_plays: z.number().int().nonnegative(),
    unique_titles: z.number().int().nonnegative(),
    last_activity: z.string().datetime().nullable(),
  })),
});
export const playbackUserProfileSchema = viewingStatus.extend({
  user_id: z.string(),
  display_name: z.string(),
  recent_events: z.array(playbackEvent),
  most_rewatched: z.array(playbackTitle),
});
export type ViewingHistory = z.infer<typeof viewingHistorySchema>;
export type PlaybackUserProfile = z.infer<typeof playbackUserProfileSchema>;

export async function fetchViewingHistory(
  period: string,
  media: string,
  sort: string,
  signal: AbortSignal,
): Promise<ViewingHistory> {
  const query = new URLSearchParams({ period, media_filter: media, sort_by: sort });
  const response = await fetch(`/api/viewing-history?${query}`, {
    signal,
    cache: 'no-store',
  });
  if (!response.ok) throw new Error('Viewing history unavailable');
  return viewingHistorySchema.parse(await response.json());
}

export async function fetchViewingProfile(
  userId: string,
  period: string,
  media: string,
  signal: AbortSignal,
): Promise<PlaybackUserProfile> {
  const query = new URLSearchParams({ period, media_filter: media });
  const response = await fetch(
    `/api/viewing-history/users/${encodeURIComponent(userId)}?${query}`,
    { signal, cache: 'no-store' },
  );
  if (!response.ok) throw new Error('Viewing history profile unavailable');
  return playbackUserProfileSchema.parse(await response.json());
}
