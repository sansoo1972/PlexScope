import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { fetchSnapshot } from './api';
import { usePolling } from './usePolling';
import PollingControl from './PollingControl';
import { millisecondsUntilPoll } from './polling';
import { useLiveResources } from './useLiveResources';
import type { Snapshot } from './api';
import Stat from './Stat';
import {
  HostContext,
  PlexResources,
  PlexResourceStats,
} from './ResourceMetrics';

const ResourceHistory = lazy(() => import('./ResourceHistory'));
const DemoChart = lazy(() => import('./DemoChart'));
const ViewingHistoryView = lazy(() => import('./ViewingHistory'));
const demoSessions = [
  {
    title: 'The quiet frontier',
    detail: 'Movie · 4K UHD · Living room',
    user: 'Alex',
    mode: 'Direct Play',
    progress: 64,
    style: 'frontier',
  },
  {
    title: 'Ocean after dark',
    detail: 'S01 E04 · 1080p · Apple TV',
    user: 'Sam',
    mode: 'Transcoding',
    progress: 38,
    style: 'ocean',
  },
];
const media = [
  {
    title: 'The quiet frontier',
    type: 'MOVIE',
    meta: '2026 · 4K',
    seasonNumber: null,
    style: 'frontier',
    word: 'FRONTIER',
  },
  {
    title: 'Ocean after dark',
    type: 'SERIES',
    meta: 'Season 1 · 1080p',
    seasonNumber: null,
    style: 'ocean',
    word: 'OCEAN',
  },
  {
    title: 'A place in the sun',
    type: 'MOVIE',
    meta: '2026 · 1080p',
    seasonNumber: null,
    style: 'sun',
    word: 'A PLACE\nIN THE SUN',
  },
  {
    title: 'Concrete stories',
    type: 'SERIES',
    meta: 'Season 2 · 4K',
    seasonNumber: null,
    style: 'city',
    word: 'CONCRETE\nSTORIES',
  },
];
type ArtworkTarget = {
  title: string;
  year: number | null;
  type: string;
  seasonNumber: number | null;
  externalIds: Record<string, string>;
};

function PlexPoster({ src, title }: { src: string; title: string }) {
  const [available, setAvailable] = useState(true);
  if (!available)
    return (
      <div className="poster artwork poster-unavailable">
        <span>PLEX ARTWORK</span>
        <strong>Artwork unavailable</strong>
      </div>
    );
  return (
    <div className="poster artwork plex-poster">
      <img
        src={src}
        alt={`${title} poster from Plex`}
        loading="lazy"
        onError={() => setAvailable(false)}
      />
      <span>PLEX ARTWORK</span>
    </div>
  );
}

export default function App() {
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem('plexscope-theme') ?? 'dark';
    } catch {
      return 'dark';
    }
  });
  const polling = usePolling();
  const loaded = useRef(false);
  const previousRefresh = useRef(0);
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [error, setError] = useState(false);
  const [demo, setDemo] = useState(false);
  const [tab, setTab] = useState('Overview');
  const [refresh, setRefresh] = useState(0);
  const [artworkTarget, setArtworkTarget] = useState<ArtworkTarget | null>(
    null,
  );
  const lookupClose = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem('plexscope-theme', theme);
    } catch {
      /* Storage can be disabled. */
    }
  }, [theme]);
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let deadline: ReturnType<typeof setTimeout>;
    async function poll() {
      const request = new AbortController();
      const cancel = () => request.abort();
      controller.signal.addEventListener('abort', cancel);
      deadline = setTimeout(cancel, 35000);

      try {
        const next = await fetchSnapshot(request.signal);
        if (!controller.signal.aborted) {
          setSnapshot(next);
          setError(false);
          loaded.current = true;
        }
      } catch {
        if (!controller.signal.aborted) setError(true);
      } finally {
        clearTimeout(deadline);
        controller.signal.removeEventListener('abort', cancel);
        if (!controller.signal.aborted)
          timer = setTimeout(poll, millisecondsUntilPoll(polling.interval));
      }
    }
    const forced = previousRefresh.current !== refresh;
    previousRefresh.current = refresh;
    if (!loaded.current || forced) void poll();
    else timer = setTimeout(poll, millisecondsUntilPoll(polling.interval));
    return () => {
      controller.abort();
      clearTimeout(timer);
      clearTimeout(deadline);
    };
  }, [refresh, polling.interval]);
  useEffect(() => {
    if (!artworkTarget) return;
    lookupClose.current?.focus();
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setArtworkTarget(null);
    };
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [artworkTarget]);
  const resources = useLiveResources();
  useEffect(() => {
    const seconds = resources.state?.sample_seconds;
    if (seconds) polling.accept(seconds);
  }, [resources.state?.sample_seconds, polling.accept]);
  const connection = snapshot?.connection;
  const online = !error && connection?.status === 'online';
  const status = error
    ? 'API unavailable'
    : connection?.status === 'online'
      ? 'Connected'
      : connection?.status === 'unconfigured'
        ? 'Setup required'
        : (connection?.status ?? 'Connecting');
  const host = !error ? snapshot?.host : undefined;
  const plexResources = resources.state
    ? resources.stale
      ? undefined
      : resources.state.metrics
    : !error
      ? snapshot?.plex_process
      : undefined;
  const live = online ? snapshot : null;
  const sessionsAvailable = live?.sessions.status === 'available';
  const librariesComplete =
    live?.libraries.status === 'available' &&
    live.libraries.items.every((item) => item.count !== null);
  const libraryTotal = librariesComplete
    ? live!.libraries.items.reduce((sum, item) => sum + (item.count ?? 0), 0)
    : null;
  const sessionCards = demo
    ? demoSessions.map((item) => ({ ...item, state: 'Playing' }))
    : (live?.sessions.items ?? []).map((item) => ({
        title: item.title,
        detail: item.player,
        user: item.user,
        mode: item.mode,
        progress: item.progress,
        style: 'ocean',
        state: item.state,
      }));
  const mediaCards = demo
    ? media.map((item) => ({
        ...item,
        id: null,
        year: null,
        artworkUrl: null,
        externalIds: {},
      }))
    : (live?.recent.items ?? []).map((item) => ({
        id: item.id,
        title: item.title,
        type: item.type.toUpperCase(),
        year: item.year,
        seasonNumber: item.season_number,
        artworkUrl: item.artwork_available
          ? `/api/artwork/${encodeURIComponent(item.id)}`
          : null,
        externalIds: item.external_ids,
        meta: item.year?.toString() ?? 'Year unavailable',
        style: 'city',
        word: item.title,
      }));

  return (
    <div className="app-layout">
      <aside className="sidebar">
        <a
          href="#overview"
          className="brand"
          onClick={() => setTab('Overview')}
        >
          <span className="brand-mark">◈</span>PlexScope
          <span className="version">BETA</span>
        </a>
        <div className="workspace-label">YOUR WORKSPACE</div>
        <nav aria-label="Main navigation">
          {[
            ['Overview', '▦'],
            ['Activity', '◷'],
            ['Viewing history', '▣'],
            ['Libraries', '▤'],
            ['System', '◉'],
          ].map(([name, icon]) => (
            <button
              key={name}
              className={tab === name ? 'nav-item active' : 'nav-item'}
              onClick={() => setTab(name)}
            >
              <span aria-hidden="true">{icon}</span>
              {name}
              {name === 'Overview' && <i />}
            </button>
          ))}
        </nav>
        <div className="sidebar-note">
          <span className="eyebrow">BUILT FOR YOUR SERVER</span>
          <p>
            Your media.
            <br />A clearer picture.
          </p>
          <small>Private by design. Local by default.</small>
        </div>
        <div className="sidebar-bottom">
          <span className="local-icon">⌂</span>
          <div>
            <strong>Local workspace</strong>
            <small>Read-only · v0.2.0</small>
          </div>
        </div>
      </aside>
      <main id="overview">
        <header className="topbar">
          <div className="breadcrumb">
            Workspace <span>/</span> <strong>{tab}</strong>
          </div>
          <div className="header-actions">
            <PollingControl
              interval={polling.interval}
              save={polling.save}
              disabled={polling.loading || polling.saving}
            />
            <span className="local-tag">LOCAL INSTANCE</span>
            <button
              className="icon-button"
              onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
              aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`}
            >
              {theme === 'dark' ? '☀' : '☾'}
            </button>
          </div>
        </header>
        <div className="content">
          {polling.error && (
            <p role="status" className="polling-feedback">
              {polling.error}
            </p>
          )}
          <div className="page-heading">
            <div>
              <div className="eyebrow">SERVER INTELLIGENCE</div>
              <h1>{tab === 'Overview' ? 'Your server, at a glance.' : tab}</h1>
              <p>A little less guessing. A lot more clarity.</p>
            </div>
            <button
              className="secondary-button"
              onClick={() => setRefresh((r) => r + 1)}
            >
              ↻ <span>Refresh status</span>
            </button>
          </div>
          <div className="connection-strip" role="status">
            <div>
              <span className={`status-dot ${online ? 'online' : ''}`} />
              <strong>{connection?.name ?? 'Plex server'}</strong>
              <span className="status-label">{status}</span>
            </div>
            <span>
              {online
                ? `Plex ${connection?.version}`
                : error
                  ? 'Retrying automatically'
                  : (connection?.message ?? 'Checking your local backend…')}
            </span>
          </div>
          <div className="mode-bar">
            <span>
              {demo ? (
                <>
                  <strong>Demonstration mode</strong> · All media, activity and
                  chart values below are fictional.
                </>
              ) : (
                <>
                  {online
                    ? 'Live Plex data · Read-only connection'
                    : 'Live data requires a connected Plex server. Check the connection status above.'}
                </>
              )}
            </span>
            <label className="demo-control">
              <input
                type="checkbox"
                checked={demo}
                onChange={(e) => setDemo(e.target.checked)}
              />
              Preview demo
            </label>
          </div>
          {(tab === 'Overview' || tab === 'System') && (
            <Suspense fallback={<p>Loading resource history…</p>}>
              <ResourceHistory {...resources} />
            </Suspense>
          )}
          {tab === 'Viewing history' ? (
            <Suspense fallback={<p>Loading viewing history…</p>}>
              <ViewingHistoryView />
            </Suspense>
          ) : tab === 'System' ? (
            <>
              <PlexResources metrics={plexResources} />
              <HostContext host={host} expanded />
            </>
          ) : tab === 'Libraries' ? (
            <section className="panel system-panel">
              <div className="section-heading">
                <h2>Your libraries</h2>
                <span className="pill">
                  {live?.libraries.status ?? 'Unavailable'}
                </span>
              </div>
              <p>
                {live?.libraries.message ??
                  'Connect Plex to read your libraries.'}
              </p>
              <div className="stats-grid" style={{ marginTop: 20 }}>
                {live?.libraries.items.map((item) => (
                  <Stat
                    key={item.id}
                    title={item.title}
                    value={item.count?.toLocaleString() ?? '—'}
                    detail={`${item.type} · top-level items`}
                    icon="▤"
                  />
                ))}
              </div>
            </section>
          ) : (
            <>
              <div className="stats-grid">
                <Stat
                  title="Active streams"
                  value={
                    demo
                      ? '2'
                      : sessionsAvailable
                        ? String(live!.sessions.items.length)
                        : '—'
                  }
                  detail={
                    demo
                      ? '1 direct play · 1 transcode'
                      : sessionsAvailable
                        ? 'Live playback sessions'
                        : 'Sessions unavailable'
                  }
                  icon="▷"
                />
                <Stat
                  title="Library items"
                  value={
                    demo ? '2,846' : (libraryTotal?.toLocaleString() ?? '—')
                  }
                  detail={
                    demo
                      ? 'Across 4 demonstration libraries'
                      : live
                        ? `Across ${live.libraries.items.length} libraries · top-level items`
                        : 'Libraries unavailable'
                  }
                  icon="▤"
                />
                <PlexResourceStats metrics={plexResources} />
              </div>
              <HostContext host={host} />
              <div className="middle-grid">
                <section className="panel activity-chart">
                  <div className="section-heading">
                    <div>
                      <h2>Streaming rhythm</h2>
                      <p>
                        {demo
                          ? 'An illustrative day on your server'
                          : 'Understand when your server comes alive'}
                      </p>
                    </div>
                    <span className="pill">
                      {demo ? 'DEMO · 24 HOURS' : 'PHASE 2'}
                    </span>
                  </div>
                  {demo ? (
                    <Suspense
                      fallback={
                        <div className="chart-empty">Loading demo chart…</div>
                      }
                    >
                      <DemoChart />
                    </Suspense>
                  ) : (
                    <div className="chart-empty">
                      <span>⌁</span>
                      <h3>Every server has a rhythm.</h3>
                      <p>
                        Historical streaming charts arrive in Phase 2.
                        <br />
                        Turn on the demo preview to explore the design.
                      </p>
                    </div>
                  )}
                </section>
                <PlexResources metrics={plexResources} compact />
              </div>
              <section className="panel sessions">
                <div className="section-heading">
                  <div>
                    <h2>
                      Now playing{' '}
                      <span className="count">
                        {demo
                          ? '02'
                          : sessionsAvailable
                            ? live!.sessions.items.length
                            : '—'}
                      </span>
                    </h2>
                    <p>
                      {demo
                        ? 'Fictional sessions · demonstration only'
                        : (live?.sessions.message ??
                          'Connect Plex to read playback sessions.')}
                    </p>
                  </div>
                  <span className="pill">
                    {demo ? 'DEMO' : sessionsAvailable ? 'LIVE' : 'UNAVAILABLE'}
                  </span>
                </div>
                {sessionCards.length > 0 ? (
                  <div className="session-grid">
                    {sessionCards.map((s, index) => (
                      <article className="session" key={`${s.title}-${index}`}>
                        <div
                          className={`session-art artwork ${s.style}`}
                          aria-hidden="true"
                        >
                          ▷
                        </div>
                        <div className="session-info">
                          <div className="session-title">
                            <h3>{s.title}</h3>
                            <span
                              className={
                                s.mode === 'Transcoding'
                                  ? 'play-mode amber'
                                  : 'play-mode'
                              }
                            >
                              {s.mode}
                            </span>
                          </div>
                          <p>{s.detail}</p>
                          <div className="playback-line">
                            <span>
                              {s.user} <i>• {s.state}</i>
                            </span>
                            <span>
                              {s.progress === null
                                ? '—'
                                : `${Math.round(s.progress)}%`}
                            </span>
                          </div>
                          <div className="meter">
                            <span
                              style={{
                                width: `${s.progress ?? 0}%`,
                              }}
                            />
                          </div>
                        </div>
                      </article>
                    ))}
                  </div>
                ) : (
                  <div className="inline-empty">
                    {sessionsAvailable
                      ? 'No active playback sessions on this server.'
                      : (live?.sessions.message ??
                        'Connect Plex to read playback sessions.')}
                  </div>
                )}
              </section>
              {tab === 'Overview' && (
                <section className="recent">
                  <div className="section-heading">
                    <div>
                      <h2>Fresh on the shelf</h2>
                      <p>
                        {demo
                          ? 'Original placeholder covers · fictional titles'
                          : (live?.recent.message ??
                            'Connect Plex to read recently added metadata.')}
                      </p>
                    </div>
                    <span className="muted-label">
                      {demo
                        ? 'DEMONSTRATION COLLECTION'
                        : 'LIVE METADATA · PLEX ARTWORK WHEN AVAILABLE'}
                    </span>
                  </div>
                  {mediaCards.length > 0 && (
                    <div className="media-grid">
                      {mediaCards.map((m, index) => (
                        <article key={`${m.title}-${index}`}>
                          {m.artworkUrl ? (
                            <PlexPoster src={m.artworkUrl} title={m.title} />
                          ) : demo ? (
                            <div className={`poster artwork ${m.style}`}>
                              <span>{m.type}</span>
                              <strong>{m.word}</strong>
                              <small>PLEXSCOPE DEMO</small>
                            </div>
                          ) : (
                            <div className="poster artwork poster-unavailable">
                              <span>{m.type}</span>
                              <strong>Artwork unavailable</strong>
                            </div>
                          )}
                          <h3>{m.title}</h3>
                          <p>{m.meta}</p>
                          {!demo &&
                            online &&
                            (m.type === 'MOVIE' ||
                              m.type === 'SHOW' ||
                              m.type === 'SEASON') && (
                              <button
                                className="artwork-link-button"
                                onClick={() =>
                                  setArtworkTarget({
                                    title: m.title,
                                    year: m.year,
                                    type: m.type.toLowerCase(),
                                    seasonNumber: m.seasonNumber ?? null,
                                    externalIds: m.externalIds,
                                  })
                                }
                              >
                                Find artwork
                              </button>
                            )}
                        </article>
                      ))}
                    </div>
                  )}
                </section>
              )}
            </>
          )}
          <footer>
            <span>
              <span className="status-dot online" /> Local by default. Yours by
              design.
            </span>
            <span className="footer-credit">
              Created by{' '}
              <a
                href="https://github.com/sansoo1972/PlexScope"
                target="_blank"
                rel="noopener noreferrer"
              >
                SanSooo1972
              </a>
            </span>
            <span>
              {snapshot
                ? `Last check ${new Date(snapshot.collected_at).toLocaleTimeString()}${error ? ' · stale' : ''}`
                : 'Waiting for first check'}{' '}
              · PlexScope 0.2.0
            </span>
          </footer>
        </div>
      </main>
      {artworkTarget && (
        <div
          className="artwork-dialog-backdrop"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setArtworkTarget(null);
          }}
        >
          <section
            className="artwork-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="artwork-dialog-title"
          >
            <button
              ref={lookupClose}
              className="artwork-dialog-close"
              aria-label="Close artwork lookup"
              onClick={() => setArtworkTarget(null)}
            >
              ×
            </button>
            <div className="eyebrow">READ-ONLY ARTWORK LOOKUP</div>
            <h2 id="artwork-dialog-title">Find artwork</h2>
            <p className="artwork-target-title">{artworkTarget.title}</p>
            <p className="artwork-target-meta">
              {artworkTarget.type === 'season' &&
              artworkTarget.seasonNumber !== null
                ? `TV season ${artworkTarget.seasonNumber}`
                : artworkTarget.type === 'show'
                  ? 'TV series'
                  : 'Movie'}
              {artworkTarget.year
                ? ` · ${artworkTarget.year}`
                : ' · Year unavailable'}
            </p>
            {Object.keys(artworkTarget.externalIds).length > 0 && (
              <p className="artwork-target-ids">
                Plex IDs:{' '}
                {Object.entries(artworkTarget.externalIds)
                  .map(([provider, id]) => `${provider.toUpperCase()} ${id}`)
                  .join(' · ')}
              </p>
            )}
            <p className="artwork-dialog-help">
              Use the title, year and media type above to confirm the right
              remake or series. Provider pages open separately; PlexScope does
              not download or apply artwork.
            </p>
            <div className="artwork-provider-links">
              <a
                href="https://movieposterdb.com/search"
                target="_blank"
                rel="noopener noreferrer"
              >
                MoviePosterDB <span aria-hidden="true">↗</span>
              </a>
              <a
                href="https://theposterdb.com/"
                target="_blank"
                rel="noopener noreferrer"
              >
                The Poster Database <span aria-hidden="true">↗</span>
              </a>
            </div>
            <p className="artwork-attribution">
              Current poster, when shown, is served privately from your Plex
              server. Provider sites are optional and may not offer season
              artwork for every title.
            </p>
          </section>
        </div>
      )}
    </div>
  );
}
