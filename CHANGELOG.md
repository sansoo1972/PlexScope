# Changelog

Changes are grouped by release. PlexScope uses semantic versioning; 0.1.0 is the initial read-only release.

## Unreleased

### Added

- Ranked per-user movie and TV viewing history with period/media filters, recent play profiles, expandable repeat-watch dates and Plex poster artwork (issue #3).
- Graphite-and-amber browser favicon served at `/favicon.ico` and included in the Vite build (issue #5).
- Local SQLite playback observation that records only advancing media positions, keeps unknown Plex history duration/completion unknown, deduplicates Plex events and reports history coverage and partial states.
- Bounded history/profile queries and regression tests for account identity, duplicate events, periods, media filters, playback gaps, pause, completion, server changes and ranking ties.

## 0.2.0 — 2026-12-24

### Added

- Current Plex artwork on recent movie/series/season cards through a bounded server-side proxy, displayed in portrait 2:3 frames without cropping; read-only, title/year/type-aware provider link-outs for MoviePosterDB and The Poster Database (issue #2).
- App-wide polling selector with a one-minute default aligned to `:00`, clock-aligned faster/slower choices, atomic local preference persistence and immediate schedule propagation between connected browsers. Settings changes preserve credentials and take effect on the next boundary.
- Automatic backfill from documented Plex resource statistics, source-labeled CPU/RAM percentages, deduplicated imports, and a non-destructive SQLite schema migration. Historical RAM percentages remain distinct from locally measured byte totals.
- Live Plex CPU/RAM line graphs on Overview and System with 5-minute, 15-minute, 1-hour and 24-hour ranges (issue #1).
- One browser-independent background resource sampler, a separate identity checker and same-origin WebSocket streaming with client reconnect/polling fallback.
- Versioned SQLite resource history, configurable cadence/retention, bounded live buffering and server-scoped downsampled history queries.
- Honest gaps for unreadable samples, downtime and memory-basis changes; timestamp/value tooltips, retained coverage and explicit in-memory/storage-failure states.
- Regression coverage for persistence/restarts, retention, downsampling, WebSocket origin/reconnect behavior, graph contracts and background sampling without a browser.

## 0.1.0 — 2026-12-24

### Added

- FastAPI backend with health, cached Plex connection/identity and dashboard snapshot endpoints.
- Read-only PlexAPI integration for server identity/version, active playback sessions, library summaries and recently added metadata.
- Playback state/progress and Direct Play, Direct Stream, Transcoding or Unknown indicators based on available Plex decisions.
- Independent collector availability and partial-failure handling; unavailable data stays distinct from a measured zero.
- Local Plex process-tree CPU/RAM collection, including observed transcoders and scanners. CPU is normalized to 0–100% across logical cores.
- Labeled private USS memory totals where readable, with a complete-tree resident RSS fallback and shared-page disclosure.
- Local-target checks, process identity/exit handling, permission-safe unavailable states and an optional Plex root PID selector.
- Optional whole-machine CPU/RAM context in a smaller strip, with machine-wide root disk and cumulative network details under System.
- Original responsive graphite/amber interface, dark/light themes, clean sidebar navigation and automatic configurable refresh.
- Opt-in fictional demo media/sessions and a lazily loaded Recharts example; original placeholder covers are labeled.
- Footer credit “Created by SanSooo1972” linking to the PlexScope repository.
- `local_app.py` launcher with frontend build, browser opening after successful startup, `.env` dashboard port, CLI port override, no-browser/skip-build options and a test entry point.
- Detailed installation/configuration instructions for macOS/Linux and Windows, measurement definitions, troubleshooting, architecture and release notes.
- Offline pytest and Vitest suites: 60 backend tests and 11 frontend tests, with TypeScript/build and formatting commands.

### Security

- Server-side token configuration; no Plex token in frontend API responses.
- Validated HTTP(S) Plex origins, bounded timeouts, disabled Plex redirects and fixed/redacted error messages.
- Loopback-only defaults, local Host-header validation, no-store API responses, no-referrer and content-type protections.
- Git exclusions for credentials, databases, virtual environments, generated builds, caches, logs and local editor workspaces.
- Process discovery does not read command lines or process environments. No application management actions or privilege elevation.

### Known limitations

- No authenticated artwork proxy; real metadata uses explicitly labeled placeholder covers.
- No multi-server support, application login, management actions or Docker packaging.
- Plex process metrics require a visible local server process tree. Detached/short-lived workers may not be attributed, and RSS shared pages can be counted more than once.
- Linux/Windows and the full Python/architecture matrix are not fully validated. Browser visual/mobile verification remains incomplete; screenshots are deferred.
- Upstream httpx deprecation and Zod annotation warnings remain non-failing.
