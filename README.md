# PlexScope

**Version 0.2.0 · Resource history and clock-aligned polling**

PlexScope is a self-hosted monitoring dashboard for Plex Media Server. See server connectivity, active streams, your library collection and the resources **Plex itself** is using, from an original graphite-and-amber interface with dark and light themes.

Created by **[SanSooo1972](https://github.com/sansoo1972/PlexScope)**. Release details are in the [changelog](CHANGELOG.md) and [0.2.0 release notes](docs/releases/0.2.0.md).

## What is included

- Authenticated, read-only connection to one configured Plex Media Server.
- Server name, machine identity, version and explicit connectivity states.
- Active playback sessions: title, user, player, playback state and progress.
- Direct Play, Direct Stream and Transcoding indicators when Plex provides enough information; unknown decisions remain unknown.
- Library summaries and counts, plus recently added metadata from across your libraries.
- Current Plex poster artwork for recently added movies, series and seasons, displayed in portrait cards without cropping and delivered through a bounded same-origin proxy that keeps the Plex token server-side.
- Read-only artwork lookup links with title, year and media type context for manual searches on MoviePosterDB and The Poster Database.
- **Plex-only CPU and RAM:** the local Plex Media Server process and its observed child processes, including transcoders and scanners.
- Optional whole-machine CPU, RAM, root-disk usage and cumulative network counters, presented separately as smaller context.
- Configurable automatic refresh, graceful offline states and missing-data indicators.
- Live Plex CPU/RAM line graphs with WebSocket updates and retained SQLite resource history (issue #1).
- Ranked movie and TV viewing history by user, with recent plays, repeat watches, period/media filters and portrait Plex artwork (issue #3).
- Graphite-and-amber PlexScope favicon in the browser tab and built app (issue #5).
- Responsive desktop, tablet and mobile layouts; persistent dark/light theme selection.
- An opt-in demo preview with fictional media, sessions and a sample historical chart. Demonstration content is labeled.
- A single local launcher: `python3 local_app.py`.

**Still planned:** authenticated application login, multi-server support, storage analytics, management operations and Docker packaging. Resource history and resource WebSockets are included in 0.2.0; published 0.1.0 did not include them. The demo preview uses original placeholder covers; the historical chart is demo-only.

## Requirements

| Component | Requirement |
| --- | --- |
| Python | 3.11–3.14; Python 3.14 is recommended |
| Node.js | 22.12+, 24.x or 26+ as supported by the frontend toolchain; Node 24 is recommended |
| Package managers | Python `pip` in a virtual environment, and npm |
| Plex | A reachable Plex Media Server and a token authorized to read it |
| Operating system | Validated on macOS ARM64; Linux/Windows instructions are provided but have not been fully validated |
| Process monitoring | PlexScope must run on the Plex host and be able to read Plex process counters |

Native ARM64/x86-64 compatibility depends on dependency availability for the chosen Python and operating system. Python 3.15 is currently excluded from the supported range. Installation needs package-registry access; normal operation requires no mandatory cloud service.

## Quick start: macOS and Linux

Clone this repository and install the dependencies:

```sh
git clone https://github.com/sansoo1972/PlexScope.git
cd PlexScope
python3.14 -m venv .venv-dev
.venv-dev/bin/python -m pip install -e '.[dev]'
cp .env.example .env
cd frontend
npm ci
cd ..
```

If another supported Python is installed, substitute its executable for `python3.14`. No system-wide Python packages are required.

Edit the project-root `.env` file. For Plex running on this same machine:

```dotenv
# PlexScope's browser/dashboard port:
PLEXSCOPE_PORT=8000

# Plex Media Server's address and port:
PLEXSCOPE_PLEX_URL=http://127.0.0.1:32400
PLEXSCOPE_PLEX_TOKEN=replace_with_your_own_token
```

The token above is a placeholder. Keep your actual token in `.env`, which Git ignores. [Plex explains how to find your authentication token](https://support.plex.tv/articles/204059436-finding-an-authentication-token-x-plex-token/). Never put a token in frontend source, a browser URL or a `VITE_*` environment variable.

Start PlexScope:

```sh
python3 local_app.py
```

The launcher builds the frontend, starts the backend on **http://127.0.0.1:8000** by default, and opens your browser after the server starts. **Keep the terminal running.** Stop the app with **Ctrl+C**.

If your system Python is unsupported or lacks backend dependencies, the launcher uses the prepared project-local `.venv-dev`. You can select it explicitly:

```sh
.venv-dev/bin/python local_app.py
```

A Plex token is not required to launch the setup state or explore the opt-in demo preview. Leave **Preview demo** unchecked when viewing live data.

## Quick start: Windows PowerShell

From the project directory, with Python 3.14 and Node installed:

```powershell
py -3.14 -m venv .venv-dev
.\.venv-dev\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item .env.example .env
Set-Location frontend
npm ci
Set-Location ..
```

Edit `.env` as described above, then run:

```powershell
.\.venv-dev\Scripts\python.exe local_app.py
```

Using the explicit virtual-environment executable avoids requiring a PowerShell activation-policy change. Windows support is intended but not yet fully tested.

## Launcher options

```sh
python3 local_app.py --port 8080       # Override the dashboard port in .env
python3 local_app.py --skip-build      # Reuse the existing frontend/dist build
python3 local_app.py --no-browser      # Serve without opening a browser
python3 local_app.py --test            # Run pytest, Vitest and the production build; exit
python3 local_app.py --help
```

The normal launch rebuilds the frontend so source changes appear after restarting. `--skip-build` is faster, but requires an existing build and will not compile new frontend changes. The launcher does not install dependencies automatically.

**Two separate ports:** `PLEXSCOPE_PORT` is PlexScope's dashboard port. The port in `PLEXSCOPE_PLEX_URL` belongs to Plex Media Server, normally **32400**. Changing the Plex destination does not change the dashboard address.

## Configuration reference

Copy `.env.example` to `.env` in the project root. Configuration loads from that exact location, even when the launcher is invoked from another working directory. Environment variables take precedence over `.env` for startup configuration. The saved app-wide polling preference takes precedence over its startup default. Restart after changing other settings.

| Variable | Default | Meaning |
| --- | --- | --- |
| `PLEXSCOPE_PORT` | `8000` | Dashboard port used by `local_app.py`; 1–65535; `--port` overrides it |
| `PLEXSCOPE_PLEX_URL` | `http://127.0.0.1:32400` | Plex HTTP(S) origin; no embedded credentials, path, query or fragment |
| `PLEXSCOPE_PLEX_TOKEN` | empty | Server-side Plex secret; empty means unconfigured |
| `PLEXSCOPE_POLL_INTERVAL_SECONDS` | `60` | App-wide startup polling default; choose 5, 10, 15, 30, 60 or 300 seconds |
| `PLEXSCOPE_POLLING_CONFIG_FILE` | project-root `data/polling.json` | Non-secret, locally saved polling preference; overrides the startup default |
| `PLEXSCOPE_PLEX_TIMEOUT_SECONDS` | `5` | Individual Plex request timeout; 1–30 seconds |
| `PLEXSCOPE_COLLECT_PLEX_METRICS` | `true` | Enable local Plex process CPU/RAM collection |
| `PLEXSCOPE_PLEX_PROCESS_PID` | unset | Select the Plex server root PID when multiple local server processes exist |
| `PLEXSCOPE_COLLECT_HOST_METRICS` | `false` | Enable separate whole-machine CPU/RAM/disk/network context |
| `PLEXSCOPE_RESOURCE_HISTORY_ENABLED` | `true` | Run the shared resource sampler and history service while the app runs |
| `PLEXSCOPE_VIEWING_HISTORY_ENABLED` | `true` | Read Plex movie/TV play history and observe active playback for user rankings |
| `PLEXSCOPE_RESOURCE_RETENTION_DAYS` | `7` | Retain resource samples for 1–90 days |
| `PLEXSCOPE_RESOURCE_DATABASE` | project-root `data/resources.sqlite3` | Local SQLite history file; default runtime data is excluded from Git |

When Plex runs on another machine, set `PLEXSCOPE_PLEX_URL` to that server's reachable address. Sessions and library data can still be collected, but local process counters cannot describe the remote server. Prefer HTTPS when connecting across machines; HTTP does not encrypt tokens in transit.

## Understanding the measurements

### Plex CPU

The primary **Plex CPU** card includes only an identified local Plex Media Server root and its observed descendants. Unrelated applications, PlexScope and Plexamp are excluded.

CPU is normalized to **0–100% across all logical cores**. For example, on a machine with 12 logical cores, one fully busy core is approximately 8.3%; all twelve fully busy with Plex is 100%. This differs from process tools that allow a maximum of `core count × 100%`.

Each refresh uses a shared 0.2-second sample after priming the selected process counters. It is a short snapshot, not an average over the entire polling interval. It measures CPU time rather than frequency-weighted processing capacity; performance and efficiency cores are not weighted differently.

### Plex RAM

The primary **Plex RAM** card shows a byte total plus its percentage of total physical RAM. The basis is labeled:

- **Private USS:** used when every selected Plex process permits a private-memory measurement. Shared pages are excluded.
- **Resident RSS:** fallback used for the entire tree when complete USS measurements are unavailable. Shared pages may be counted more than once across processes. This is not macOS Activity Monitor's memory-footprint calculation; summed RSS can exceed physical RAM in extreme shared-memory cases.

USS and RSS are never mixed in one total. On some macOS installations, private-memory reads are restricted even though standard CPU/RSS counters are available. PlexScope uses the labeled RSS fallback without requesting elevated/root permissions.

If a required process disappears, a PID is reused, or counters cannot be read, the affected total is unavailable rather than a partial sum presented as complete. CPU and memory can have independent availability. New or very short-lived workers can fall between samples; detached workers outside the identified process tree are not attributed.

### Whole-machine context

The smaller **Whole machine** strip is separate from the Plex cards and includes all applications on the PlexScope host. Enable it with:

```dotenv
PLEXSCOPE_COLLECT_HOST_METRICS=true
```

Under **System**, expandable details show root-volume space usage and cumulative host network bytes since boot. These are machine-wide values, not Plex library storage, disk I/O, Plex bandwidth or network rates. Only Plex process resource history is persisted in 0.2.0; whole-machine context is not persisted.

### Local process attribution

Process metrics require a successful Plex connection and a recognized local server URL: localhost, loopback, a local interface IP or the machine hostname. For a custom hostname that cannot be recognized as local, use the local server address. Remote and container-hidden processes remain unavailable.

Discovery reads process names, executable paths and parent PIDs. It does not inspect process command lines or environments. Multiple server roots require `PLEXSCOPE_PLEX_PROCESS_PID`; an unrelated PID is rejected.

### Library and playback data

Library counts use each library's default top-level type: movies count as movies, shows as shows, music as artists. The combined count is not a count of every episode or track. Recently added items are limited to eight per library, merged by added time, then limited to eight overall.

Playback mode uses the transcode session's audio/video decisions. Audio transcoding also makes a session a transcode. Missing decisions remain unknown. Session usernames come from the playback response without an account/cloud lookup.

### Artwork lookup

Recently added movie, series and season cards show the artwork selected in Plex when Plex provides a valid poster path. Poster cards use a 2:3 portrait frame and fit the complete image inside it, preserving the full poster even when its proportions differ. Images are fetched by a same-origin endpoint that accepts only recently listed Plex rating keys, validates the Plex metadata thumb path, disables redirects, restricts image types and caps responses at 5 MiB. Plex tokens and Plex URLs are never returned to the browser. An unavailable poster leaves the title and metadata usable.

**Find artwork** opens manual links to MoviePosterDB and The Poster Database with the exact title, year and movie/series/season context displayed in PlexScope. The providers are optional. MoviePosterDB documents a separate Data API that requires an API key; this app does not call it. No public TPDb search API was verified, so PlexScope does not scrape either provider or claim to show search results. External artwork is not previewed, downloaded, cached or applied to Plex. Season link-outs are available when Plex exposes a recently added season item; provider season coverage can vary.

Collectors have separate available, partial or unavailable states. A connected server can still fail one collector. A measured **0 active streams** means the session query succeeded and returned no streams; a dash means the value was not available.

## Polling controls

Use **Polling** in the dashboard header to select **5, 10, 15, 30 or 60 seconds, or 5 minutes**. The default is **Every minute (:00)**. The app loads once at startup, then begins scheduled polling at the next clock boundary. For example, starting at 12:34:17 schedules the next minute poll for 12:35:00, followed by 12:36:00. A five-minute choice uses :00, :05, :10, etc.; faster choices use evenly aligned seconds.

The choice applies to the whole running app: resource collection, identity checks, dashboard auto-refresh and history reads. Multiple browsers share one sampling schedule, and other connected browsers receive cadence changes through the resource stream. Library work and process sampling still run independently. Changes reschedule the next boundary without forcing an immediate background collection. Manual refresh, initial loading, settings requests and stream reconnect attempts can occur between scheduled polls. A measurement starts at the boundary; its stored timestamp reflects when the read finishes, not a fabricated exact `:00` time.

The selector saves only the interval in ignored `data/polling.json`, using an atomic file replacement. It never edits `.env`, tokens or Plex settings. The value survives restart and takes precedence over `PLEXSCOPE_POLL_INTERVAL_SECONDS`. A failed save keeps the previous active interval and reports an error. Preference changes require a same-origin request, and the app remains loopback-only; this is not a Plex management operation or a replacement for future LAN authentication.

Older `.env` keys `PLEXSCOPE_POLL_SECONDS` and `PLEXSCOPE_RESOURCE_SAMPLE_SECONDS` are superseded by the unified polling preference at application startup. Use `PLEXSCOPE_POLL_INTERVAL_SECONDS=60` for the default, then choose the desired cadence in the UI. Reset through the selector or remove the saved preference while the app is stopped to return to the startup default.

## Live resource graphs and history

The Overview and System pages now show **Plex resource history** with separate CPU and RAM lines. Select **5 minutes, 15 minutes, 1 hour or 24 hours**. Hover for timestamps, CPU percentage, RAM in MiB, accounting basis, physical-RAM share and observed process count. Primary cards use the same live stream. Whole-machine usage stays in its separate smaller strip.

A single sampler runs for the application's lifetime, even with no dashboard open. After an initial load, it samples local Plex process counters every minute by default, starting at second `:00`. A separate identity checker uses the same clock-aligned interval. Library/session requests do not block resource sampling. Browsers subscribe to WebSocket updates; automatic reconnect and an HTTP current-value fallback handle an interrupted stream. Run **one Uvicorn worker and one application instance per history database**. This release does not implement distributed sampler coordination.

Samples are stored in SQLite with a versioned schema, UTC timestamps, target/server identity, availability, process count and memory accounting basis. Existing history is retained across restarts. No local sampling occurs after PlexScope stops. Existing measurements reported by Plex can be backfilled; missing pre-installation data is never reconstructed or invented. The graph shows the first retained coverage timestamp and breaks the line for missing readings, detected downtime, server changes, source changes and memory-basis transitions. A valid measured zero remains zero.

On startup after a successful connection, PlexScope calls the documented `PlexServer.resources()` method to import the resource statistics Plex already exposes. It rechecks approximately every five minutes, validates timestamps and process-specific percentage fields, ignores host-wide fields, and deduplicates imported records. Importing does not overwrite local measurements; local measurements take precedence in overlapping chart buckets. SQLite schema version 2 adds source attribution without deleting existing local history.

**Coverage is determined by Plex, not by the selected graph window.** A local check returned 28 five-second records covering about 2¼ minutes. Another server/version may expose a different interval or no records. Selecting one hour does not imply an hour of prior samples exists. The UI reports actual retained coverage and backfill availability. If Plex denies resource statistics, returns no usable readings, or history storage fails, local collection continues. No diagnostic log files are downloaded or parsed by the app.

## Viewing history

The **Viewing history** page ranks Plex users by watch time observed by PlexScope, locally confirmed completed plays, or unique titles. Choose a 7-day, 30-day, year or all-recorded period and filter movies or TV. User profiles show recent plays and titles with repeat events; expand a repeat entry to inspect its recorded play dates. The adapter reads Plex's documented server history and system account IDs; IDs are scoped to the configured Plex server. Sessions whose Plex account cannot be matched uniquely are skipped rather than assigned to another user. SQLite schema version 3 adds playback events and live-session observation while keeping existing resource samples.

Plex play-history entries do not provide reliable elapsed watch duration or a completion signal, so imported entries show those values as unknown. PlexScope estimates watched seconds only when a sampled session's media position advances within the sampling gap limit. Static paused positions, seeks and long gaps add no watch time. A locally observed event is marked completed only when its position crosses 90% of the reported duration; this threshold is a PlexScope rule. An event observed across multiple polls is recorded when that session closes. History import is capped at 10,000 events per Plex request; the page reports partial coverage when that cap is reached. SQLite stores the records locally, and the service runs independently of open browsers. Set `PLEXSCOPE_VIEWING_HISTORY_ENABLED=false` to turn it off.

Imported data is labeled **Plex-reported server statistics**; locally sampled data is labeled **PlexScope local process tree**. Plex's reported process scope and CPU accounting must not be assumed identical to our locally measured process-tree scope. CPU percentages from Plex are shown as reported, not renormalized using this machine's core count. The graph breaks at source changes instead of silently joining different definitions.

Plex supplies historical RAM as a percentage, without a historical byte total or USS/RSS basis. The RAM graph defaults to **% of physical RAM**, allowing imported readings to be shown. Select **MiB · local measurements only** for byte-based history. No old byte totals are estimated from current system RAM. Primary current-value RAM cards still use local USS/RSS measurements.

The default retention is seven days; the current chart exposes up to the most recent 24 hours. Expired records are deleted as new samples arrive; SQLite can reuse freed pages rather than immediately shrinking its file. A 600-point in-memory buffer supports the live tail. Long ranges use approximately 600 timestamp buckets: values are bucket averages, process counts are bucket maxima, and buckets containing unavailable values or mixed memory bases omit the affected total. Point-in-time spikes can be smoothed by long-range averaging; this view is not a peak-usage report.

If storage cannot be initialized, read or written, local monitoring remains available with an explicit storage warning. Only buffered/live readings are shown until persistence is restored; an in-memory fallback does not survive restart. Protect the database with local filesystem permissions. No tokens or process arguments are stored. Resource aggregates are private local runtime data and must not be committed to Git.

To disable this background/history service, set `PLEXSCOPE_RESOURCE_HISTORY_ENABLED=false` and restart. Snapshot-based Plex cards remain available at the dashboard polling cadence, but the history graphs and live resource endpoints are unavailable. To change collection frequency, use the Polling selector. Faster choices produce more detailed graphs; slower choices reduce collection work. Sampling includes a shared 0.2-second CPU observation window; that wait is not CPU load. One short six-second idle check at the previous two-second cadence consumed about 0.17 CPU-seconds for the whole app; this is a smoke check, not a cross-platform or transcoding-load benchmark.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| The command exits with missing-dependency instructions | Create a supported `.venv-dev`, install `.[dev]`, and run `npm ci` in `frontend` |
| Python 3.15 is selected | Use Python 3.11–3.14 to create `.venv-dev`; the launcher can then switch to it |
| npm is missing or frontend dependencies are missing | Install a supported Node release, then run `npm ci` in `frontend` |
| Dashboard uses the wrong port | Set `PLEXSCOPE_PORT`, not the port in `PLEXSCOPE_PLEX_URL`; check environment-variable and CLI overrides |
| Port is already in use | Stop the old app instance or choose another `PLEXSCOPE_PORT` / `--port` |
| Setup required | Confirm the project-root `.env` exists and `PLEXSCOPE_PLEX_TOKEN` is set; restart |
| Unauthorized | Plex rejected the configured token; check the token and its access to that server |
| Offline | Confirm Plex is running and its configured origin is reachable from the PlexScope host |
| API unavailable after updating | Restart the backend and reload the browser; do not pair an old API with a new frontend |
| UI changes do not appear | Restart without `--skip-build`, then reload the page |
| Plex CPU/RAM is unavailable | Check that Plex is local and connected, the local process is visible, and process collection is enabled |
| Multiple local Plex servers | Set `PLEXSCOPE_PLEX_PROCESS_PID` to the intended Plex Media Server root; update it after a PID-changing restart |
| Whole-machine values are unavailable | They are disabled by default; enable `PLEXSCOPE_COLLECT_HOST_METRICS` if wanted |
| Activity looks fictional | Turn off **Preview demo** |
| Poster art unavailable | Check the Plex connection and verify that the item still has artwork; poster requests are proxied from Plex |
| Saved resource history unavailable | Check local database directory permissions; buffered/live data may still update |
| No resource history after restarting | Use the same database path; check that history is enabled and storage is available |
| Refresh does not immediately change a value | Clients share the configured polling cache; Refresh status does not bypass its interval |

Do not paste tokens, complete `.env` files or raw Plex responses into issue reports. Useful diagnostics include the app version, operating system, connection/collector status and the launcher's non-secret error message.

## Local security boundaries

- Loopback-only startup and a local Host-header allowlist are the defaults. There is no application login yet, including for the read API.
- LAN exposure needs an authenticated reverse proxy, TLS and an explicit trusted-host configuration. Changing the bind address alone is insufficient. The Vite server is for local development only; direct public internet exposure is out of scope.
- All Plex operations are read-only. Management actions require authentication, authorization, CSRF protection and audit support before implementation.
- Tokens stay in server configuration and are never sent to the browser. Protect `.env` with appropriate local filesystem permissions.
- Git excludes credentials, virtual environments, databases, caches, logs and generated builds. `.env.example` contains placeholders only.
- Plex origins reject embedded credentials and query strings. Plex redirects are disabled to prevent forwarding credentials to a redirected destination.
- External responses are normalized into typed public contracts. The frontend performs runtime validation with Zod.
- Client errors and operational warnings do not include raw Plex exceptions, URLs or payloads. Do not enable verbose upstream HTTP/PlexAPI logging in deployment: those libraries can include token-bearing URLs.
- API responses use `Cache-Control: no-store`. Missing or stale data is labeled rather than replaced with invented measurements.

## Development and tests

Run all release checks from the root:

```sh
python3 local_app.py --test
npm --prefix frontend run format:check
```

Or run them individually:

```sh
.venv-dev/bin/python -m pytest
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run format:check
```

The production build includes TypeScript checking. Tests are offline and use mocked Plex responses. They cover connectivity, secret-safe errors, cache behavior, API validation, launcher options, process-tree selection, CPU normalization, memory accounting and separate host/Plex presentation.

For frontend hot reload, use two terminals:

```sh
# Terminal 1, project root:
.venv-dev/bin/python -m uvicorn plexscope.main:app --reload --host 127.0.0.1 --port 8000
```

```sh
# Terminal 2, project root:
npm --prefix frontend run dev
```

Open **http://127.0.0.1:5173**. Vite proxies `/api` to backend port 8000; this development proxy is fixed independently of the launcher's configurable port.

For a built UI without Vite:

```sh
npm --prefix frontend run build
.venv-dev/bin/python local_app.py --skip-build --no-browser
```

### Read-only HTTP API

| Route | Purpose |
| --- | --- |
| `GET /api/health` | Application liveness and version, independent of Plex availability |
| `GET /api/plex/connection` | Cached connection status and allowlisted server identity |
| `GET /api/dashboard` | Cached sessions, libraries, recent metadata, Plex process resources and optional host context |
| `GET /api/settings/polling` | Current app-wide interval, allowed choices and next clock boundary |
| `PUT /api/settings/polling` | Save the interval only; same-origin JSON request required |
| `GET /api/resources/current` | Latest shared resource sample, metrics, cadence and persistence availability |
| `GET /api/resources/history?window_seconds=300` | Retained/downsampled resource history; allowed windows: 300, 900, 3600, 86400 |
| `WS /api/resources/ws` | Same-origin, timestamped live resource updates; clients must tolerate reconnects and discard duplicate/older samples |

Example, substituting your dashboard port if necessary:

```sh
curl http://127.0.0.1:8000/api/health
```

A healthy app does not imply a healthy Plex connection. Inspect `connection.status` and each collection's availability separately. “Refresh status” refetches the shared snapshot; it does not bypass the cache.

## Architecture

```text
local_app.py                 local launcher and test entry point
backend/
  plexscope/
    config.py                validated server-side environment settings
    models.py                public typed response contracts
    plex.py                  read-only PlexAPI adapter and collectors
    process_metrics.py       local Plex process-tree CPU/RAM adapter
    metrics.py               separate optional whole-machine adapter
    history.py               versioned SQLite resource-history repository
    monitor.py               shared identity checker, sampler and bounded live buffer
    service.py               synchronized shared polling cache
    main.py                  FastAPI routes and built frontend serving
  tests/                     offline backend and launcher tests
frontend/
  src/
    api.ts                   runtime-validated API client
    App.tsx                  dashboard navigation and update lifecycle
    ViewingHistory.tsx       ranked users and bounded playback profiles
    ResourceHistory.tsx      live CPU/RAM charts and retained time windows
    useLiveResources.ts      WebSocket reconnect and polling fallback
    ResourceMetrics.tsx      Plex resource views and smaller host context
    Stat.tsx                 shared metric card
    DemoChart.tsx            lazily loaded demonstration chart
    styles.css               original responsive dark/light themes
    *.test.ts[x]             client contract and presentation tests
  package-lock.json          pinned frontend dependency graph
```

FastAPI routes delegate to a service and external adapters. PlexAPI is synchronous, so request work runs in FastAPI's worker thread pool. A lock and a shared cache coalesce browsers into one collection cycle per configured interval. Use one Uvicorn worker for this foundation; multiple workers would have independent caches. Library collection has a ten-second soft budget; an in-flight request can finish after it. This initial collector supports up to 100 libraries.

The stack uses Python/FastAPI/Pydantic/PlexAPI/psutil and React/TypeScript/Vite/Tailwind/Recharts, with Zod validating browser responses. Resource and playback history use the versioned local SQLite repository layer. An ORM, external database, task queue and Redis are unnecessary at this stage. Metadata uses bounded HTTP polling; resource updates use WebSockets with polling fallback. Python dependency ranges are bounded but not fully locked for deployment.

Integration follows the documented [PlexAPI server](https://python-plexapi.readthedocs.io/en/latest/modules/server.html) and [library](https://python-plexapi.readthedocs.io/en/latest/modules/library.html) methods. Process resource semantics follow [psutil](https://psutil.io/api/). No undocumented Plex HTTP endpoint is hard-coded.

## Release validation and limitations

The published 0.1.0 baseline had 60 backend tests and 11 frontend tests. Version 0.2.0 had **93 backend tests and 21 frontend tests**. This branch has **114 backend tests and 21 frontend tests**, plus TypeScript checking and a production build. Validation was performed on macOS ARM64 with Python 3.14 and Node 26. The source parses on Python 3.11; full Python/OS/architecture matrix testing is pending.

Read-only integration checks against a local Plex server verified identity, library counts, recently added metadata and separate process/whole-machine resource fields through the frontend schema. No active playback was available during the live check; playback classification is covered by mocked sessions. Automated browser visual/mobile verification remains incomplete. Screenshots are deferred for this release.

The current Python test stack emits an upstream httpx deprecation warning; the tests pass. The Vite build emits upstream Zod annotation warnings; the bundle builds successfully. Neither warning changes the supported feature list.

## Roadmap

| Phase | Planned work |
| --- | --- |
| Remaining Phase 1 | Authenticated artwork proxy, broader WebSocket snapshots, application authentication, reviewed LAN deployment and broader platform testing |
| Phase 2 | User consumption and peak-period analytics, transcoding statistics, format/storage trends and multiple servers |
| Phase 3 | Authenticated library scans, notifications, maintenance, alerts, exports and Docker packaging |

When contributing, follow [AGENTS.md](AGENTS.md), keep credentials out of fixtures and screenshots, preserve the distinction between Plex-only and whole-machine measurements, and run the checks above. Report only features implemented in the current version as available.
